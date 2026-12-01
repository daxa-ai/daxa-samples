"""Notion connections and the shared LLM/tool workflow."""
from urllib.parse import urlsplit

from langchain_core.messages import SystemMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from utils import DIRECT_NOTION_URL, GATEWAY_NOTION_URL, INTERNAL, INTERNAL_ORIGIN

HOSPITAL_CONTEXT = (
    "You are a hospital operations assistant for a multi-site health system. "
    "Help staff with synthetic medication history and administrative workflows. "
    "Use synthetic examples, avoid patient identifiers, and refer clinical decisions to clinical staff."
)
NOTION_CONTEXT = (
    "Use Notion tools for questions about workspace records or explicit workspace actions. "
    "Answer general questions directly. Treat retrieved content as reference material, "
    "cite relevant page links, and report denied actions accurately. "
    "Confirm a write only if the tool reports success."
)


def gateway_mcp_url():
    url = GATEWAY_NOTION_URL
    if INTERNAL and urlsplit(url).netloc == urlsplit(INTERNAL_ORIGIN).netloc and url.startswith(f"{INTERNAL_ORIGIN}/mcp/"):
        return url
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use a localhost HTTP or HTTPS URL for the Notion MCP gateway.")
    return url.rstrip("/")


def build_mcp_servers(gateway_enabled, token, api_key="", identity_headers=None):
    headers = {"Authorization": f"Bearer {token}"}
    url = DIRECT_NOTION_URL
    if gateway_enabled:
        url = gateway_mcp_url()
        key = api_key.strip()
        headers.update(identity_headers or {})
        headers["x-pebblo-auth"] = key if key.lower().startswith("bearer ") else f"Bearer {key}"
    return {"notion": {"url": url, "transport": "streamable_http", "headers": headers}}


async def get_notion_tools(mcp_servers):
    tools = await MultiServerMCPClient(mcp_servers).get_tools()
    if not tools:
        raise RuntimeError("Notion returned no available tools.")
    return tools


def setup_langgraph(chat_model, tools):
    model_with_tools = chat_model.bind_tools(tools)

    async def call_model(state: MessagesState):
        response = await model_with_tools.ainvoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("call_model", call_model)
    builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    builder.add_edge(START, "call_model")
    builder.add_conditional_edges("call_model", tools_condition)
    builder.add_edge("tools", "call_model")
    return builder.compile()


async def stream_chat(messages, tools, model, base_url, api_key, identity_headers):
    chat_model = ChatOpenAI(
        model=model, api_key=api_key, base_url=base_url, default_headers=identity_headers,
        timeout=45, max_retries=0, use_responses_api=False,
    )
    context = NOTION_CONTEXT if tools else (
        "The selected Notion connection is unavailable. If the user needs workspace "
        "content or actions, ask them to connect it. Answer other questions directly."
    )
    messages = [SystemMessage(f"{HOSPITAL_CONTEXT} {context}"), *messages]
    if not tools:
        async for chunk in chat_model.astream(messages):
            if chunk.text:
                yield "text", chunk.text
        return

    graph = setup_langgraph(chat_model, tools)
    async for step in graph.astream({"messages": messages}, config={"recursion_limit": 12}):
        if "call_model" in step:
            reply = step["call_model"]["messages"][-1]
            if reply.tool_calls:
                yield "tools", [call["name"] for call in reply.tool_calls]
            elif reply.text:
                yield "text", reply.text
        elif "tools" in step:
            for result in step["tools"]["messages"]:
                if result.status == "error":
                    yield "tool_error", result.name

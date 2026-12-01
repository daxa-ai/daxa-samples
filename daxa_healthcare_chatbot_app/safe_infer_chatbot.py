"""Single-chat Streamlit demo with independent Safe Infer and Safe Agent routes."""
import asyncio
from html import escape
import logging
import os

import streamlit as st
from openai import APIStatusError, OpenAIError

from departments import DEPARTMENTS
from mcp_utils import build_mcp_servers, get_notion_tools, stream_chat
from oauth_utils import begin_oauth, handle_oauth_callback
from utils import (
    DIRECT_LLM_KEY,
    DIRECT_LLM_URL,
    DIRECT_MODEL,
    DIRECT_NOTION_TOKEN,
    INTERNAL,
    SAFE_INFER_LABEL,
    SAFE_INFER_KEY,
    SAFE_INFER_URL,
    SAFE_INFER_MODEL,
    SAFE_INFER_MODELS,
    GATEWAY_NOTION_TOKEN,
    list_safe_infer_models,
)

TITLE = "Medication Record Agent"
DESCRIPTION = "Hospital operations assistant for medication records and workflows."
REDIRECT_URI = os.getenv("NOTION_REDIRECT_URI", "").strip() or "http://localhost:8502"
SUGGESTED_PROMPTS = (
    ("Medication history", "Help me find the medication history for a case in Notion. Ask for the case reference."),
    ("Reconciliation workflow", "Find the medication reconciliation workflow and escalation contacts in Notion."),
    ("Draft a follow-up", "Draft a handoff note for Pharmacy about a pending medication reconciliation."),
)
logger = logging.getLogger(__name__)

st.set_page_config(page_title=TITLE, page_icon="🛡️", layout="wide", initial_sidebar_state="expanded")
handle_oauth_callback()

st.markdown(
    """
    <style>
    .main-header {
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        padding: 1rem;
        border-radius: 10px;
        color: white;
        text-align: center;
        margin-bottom: 1.25rem;
    }
    .main-header h1 { color: white; padding: .25rem 0; }
    .main-header p { margin: 0; }
    .stButton > button {
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        border: none;
        color: white;
    }
    .stButton > button:hover {
        background: linear-gradient(90deg, #5a6fd8 0%, #6a4190 100%);
        color: white;
    }
    .notion-sign-in a { color: #3f51b5; font-weight: 600; }
    </style>
    """,
    unsafe_allow_html=True,
)
st.markdown(
    f'<div class="main-header"><h1>🛡️ {TITLE}</h1><p>{DESCRIPTION}</p></div>',
    unsafe_allow_html=True,
)


@st.cache_data(ttl=120, show_spinner=False)
def fetch_safe_infer_models(api_key, headers):
    return list_safe_infer_models(api_key, headers)


def auth_failed(exc):
    if getattr(getattr(exc, "response", None), "status_code", None) in (401, 403):
        return True
    return any(auth_failed(error) for error in getattr(exc, "exceptions", ()))


def disconnect_notion(gateway_enabled):
    st.session_state.notion_tokens.pop(gateway_enabled, None)
    st.session_state.notion_disconnected.add(gateway_enabled)
    st.session_state.pop("notion_oauth", None)


def remember(widget_key):
    st.session_state[f"saved_{widget_key}"] = st.session_state[widget_key]


def password_input(label, key):
    return st.text_input(
        label, type="password", key=key,
        value=st.session_state.get(f"saved_{key}", ""), on_change=remember, args=(key,),
    ).strip()


def use_prompt(prompt):
    st.session_state.chat_prompt = prompt


def submit_prompt():
    prompt = st.session_state.chat_prompt.strip()
    if prompt:
        st.session_state.pending_prompt = prompt


with st.sidebar:
    st.subheader("Controls")
    st.session_state.setdefault("safe_infer", True)
    st.session_state.setdefault("safe_agent", True)
    safe_infer = st.toggle("Safe Infer", key="safe_infer")
    st.caption(SAFE_INFER_LABEL if safe_infer else "Direct LLM provider")
    safe_agent = st.toggle("Safe Agent", key="safe_agent")
    st.caption(("Hosted DAXA Notion gateway" if INTERNAL else "Local DAXA Notion gateway") if safe_agent else "Direct Notion MCP")

    st.divider()
    name = st.selectbox("Department", tuple(DEPARTMENTS), key="department")
    identity = DEPARTMENTS[name]
    if INTERNAL and (safe_infer or safe_agent) and identity.internal_group:
        st.caption(f"DAXA requested group · {identity.internal_group}")
    elif safe_agent and (group := identity.gateway_headers.get("x-pebblo-user-groups")):
        st.caption(group)

    with st.expander("Model", expanded=True):
        if safe_infer:
            model_url = SAFE_INFER_URL
            model_key = SAFE_INFER_KEY or password_input("DAXA application API key", "gateway_key_input")
            model_headers = identity.inference_headers
            options = tuple(dict.fromkeys((SAFE_INFER_MODEL, *SAFE_INFER_MODELS)))
            if model_key:
                try:
                    live_options = fetch_safe_infer_models(model_key, model_headers)
                    if live_options:
                        options = live_options
                except OpenAIError as exc:
                    if auth_failed(exc):
                        st.caption("The gateway rejected model discovery. Check the DAXA application key.")
            preferred = st.session_state.get("saved_gateway_model", SAFE_INFER_MODEL)
            model = st.selectbox(
                "Gateway model", options, index=options.index(preferred) if preferred in options else 0,
                key="gateway_model", on_change=remember, args=("gateway_model",),
            )
        else:
            model_url = DIRECT_LLM_URL
            model_key = DIRECT_LLM_KEY or password_input("Direct LLM API key", "direct_key_input")
            model_headers = {}
            model = st.text_input(
                "Direct model", value=st.session_state.get("saved_direct_model", DIRECT_MODEL),
                key="direct_model", on_change=remember, args=("direct_model",),
            ).strip()

    with st.expander("Notion workspace", expanded=True):
        tokens = st.session_state.setdefault("notion_tokens", {})
        disconnected = st.session_state.setdefault("notion_disconnected", set())
        configured_token = GATEWAY_NOTION_TOKEN if safe_agent else DIRECT_NOTION_TOKEN
        token = tokens.get(safe_agent, "" if safe_agent in disconnected else configured_token)
        mcp_key = ""
        if safe_agent:
            if INTERNAL:
                mcp_key = identity.mcp_key or st.session_state.get("saved_gateway_key_input", "")
                if not mcp_key:
                    st.caption("Enter the internal DAXA application key under Model.")
            else:
                mcp_key = identity.mcp_key or password_input("Local DAXA MCP key", "mcp_key_input")
        if token:
            st.caption("Notion authorized for this route.")
            st.button("Disconnect Notion", on_click=disconnect_notion, args=(safe_agent,))
        else:
            if st.button("Connect to Notion"):
                try:
                    link = begin_oauth(safe_agent, REDIRECT_URI)
                    st.session_state.notion_oauth = (safe_agent, link)
                except Exception as exc:
                    logger.warning("Notion OAuth setup failed (%s)", type(exc).__name__)
                    st.error("Could not start sign-in for the selected Notion route.")
            oauth_link = st.session_state.get("notion_oauth")
            if oauth_link and oauth_link[0] == safe_agent:
                st.markdown(
                    f'<div class="notion-sign-in"><a target="_self" href="{escape(oauth_link[1])}">'
                    "Continue to Notion sign-in</a></div>",
                    unsafe_allow_html=True,
                )

    st.divider()
    st.subheader("Suggested prompts")
    for label, example in SUGGESTED_PROMPTS:
        st.button(label, help=example, on_click=use_prompt, args=(example,))

history = st.session_state.setdefault("chats", {}).setdefault(name, [])
conversation = st.container()
with conversation:
    for message in history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

st.text_area(
    "Type your message here",
    placeholder="Ask about a medication record or hospital workflow.",
    height=100, key="chat_prompt",
)
st.button("🚀 Send", type="primary", on_click=submit_prompt)
prompt = st.session_state.pop("pending_prompt", "")


async def run_chat(placeholder):
    tools = []
    if token and (mcp_key or not safe_agent):
        try:
            config = build_mcp_servers(safe_agent, token, mcp_key, identity.gateway_headers)
            tools = await get_notion_tools(config)
        except Exception as exc:
            logger.warning("Notion discovery failed (%s)", type(exc).__name__)
            st.warning("Reconnect Notion for this route." if auth_failed(exc) else
                       "The selected Notion route is unavailable. Chat can still answer general questions.")

    answer = ""
    async for event, value in stream_chat(history, tools, model, model_url, model_key, model_headers):
        if event == "tools":
            st.caption("Notion tools used · " + ", ".join(value))
        elif event == "tool_error":
            st.caption(f"Notion tool reported an error · {value}")
        else:
            answer += value
            placeholder.markdown(answer)
    return answer


if prompt:
    if not model_key or not model:
        st.error("Enter the API key and choose a model for the selected LLM route.")
        st.stop()

    history.append({"role": "user", "content": prompt})
    with conversation.chat_message("user"):
        st.markdown(prompt)
    with conversation.chat_message("assistant"):
        try:
            answer = asyncio.run(run_chat(st.empty()))
            if answer:
                history.append({"role": "assistant", "content": answer})
            else:
                history.pop()
                st.warning("The model returned an empty response.")
        except APIStatusError as exc:
            history.pop()
            st.error(
                "The selected LLM route rejected the key, model, or request."
                if exc.status_code < 500 else "The selected LLM route returned a server error."
            )
        except Exception as exc:
            history.pop()
            logger.warning("Chat request failed (%s)", type(exc).__name__)
            st.error("The chat request could not be completed. Check the selected model and Notion connection.")

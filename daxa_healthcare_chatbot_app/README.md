# Medication Record Agent

A Streamlit healthcare chatbot adapted from `daxa_chatbot_app`. The two
sidebar switches control how the next message is routed.

| Switch | On | Off |
| --- | --- | --- |
| Safe Infer | DAXA inference gateway | Direct OpenAI-compatible provider |
| Safe Agent | DAXA MCP gateway for Notion | Notion's hosted MCP |

Select a department and ask a question. The model can call Notion tools
from the chat when the selected route is authorized.

## Run locally

```sh
cd daxa_healthcare_chatbot_app
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python -m streamlit run safe_infer_chatbot.py
```

Open [http://localhost:8502](http://localhost:8502). Configure the gateway URLs
and application keys in the ignored `.env` file. For a shared DAXA deployment,
set `HEALTHCARE_DEPLOYMENT=internal`, `INTERNAL_PEBBLO_ORIGIN`, and
`INTERNAL_DEMO_API_KEY`. Set `INTERNAL_NOTION_MCP_PATH` if the registered MCP
route differs from `/mcp/org/notion`. Direct inference uses
`DIRECT_LLM_API_KEY`.

Select **Connect to Notion** and authorize the workspace you want to use.
The gateway and direct routes have separate OAuth sessions.

## Department routing

Set the department users and groups in `.env` to match your deployment.
The shared deployment profile sends the selected group to both DAXA gateways.
It also sends the configured department user on Safe Agent requests. DAXA
resolves the effective identity and applies the policies configured for that
identity. Synced group memberships can take precedence over request headers.

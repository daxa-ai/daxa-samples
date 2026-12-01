"""LLM route configuration for the healthcare demo."""
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).with_name(".env"))

INTERNAL = os.getenv("HEALTHCARE_DEPLOYMENT", "").strip().lower() == "internal"
INTERNAL_ORIGIN = (os.getenv("INTERNAL_PEBBLO_ORIGIN") or "http://localhost").rstrip("/")
INTERNAL_API_KEY = os.getenv("INTERNAL_DEMO_API_KEY", "").strip()
SAFE_INFER_URL = (
    f"{INTERNAL_ORIGIN}/safe_infer/llm/v1/" if INTERNAL
    else (os.getenv("SAFE_INFER_BASE_URL") or "http://localhost/safe_infer/llm/v1").rstrip("/") + "/"
)
SAFE_INFER_LABEL = "DAXA Safe Infer"
SAFE_INFER_KEY = INTERNAL_API_KEY if INTERNAL else os.getenv("SAFE_INFER_API_KEY", "").strip()
SAFE_INFER_MODELS = ("gpt-5", "gpt-4o-mini")
SAFE_INFER_MODEL = os.getenv(
    "INTERNAL_SAFE_INFER_MODEL" if INTERNAL else "SAFE_INFER_MODEL", ""
).strip() or ("gpt-5" if INTERNAL else "gpt-4o-mini")

API_KEY = os.getenv("PEBBLO_API_KEY", "").strip()
NOTION_API_KEY = os.getenv("NOTION_MCP_API_KEY", "").strip() or API_KEY
DIRECT_LLM_URL = (os.getenv("DIRECT_LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/") + "/"
DIRECT_LLM_KEY = (os.getenv("DIRECT_LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
DIRECT_MODEL = os.getenv("DIRECT_MODEL", "").strip() or ("gpt-5" if INTERNAL else "gpt-4o-mini")

GATEWAY_NOTION_URL = (
    INTERNAL_ORIGIN + (os.getenv("INTERNAL_NOTION_MCP_PATH") or "/mcp/org/notion") if INTERNAL
    else os.getenv("NOTION_MCP_URL", "").strip() or "http://localhost/mcp/org/notion"
).rstrip("/")
DIRECT_NOTION_URL = "https://mcp.notion.com/mcp"
GATEWAY_NOTION_TOKEN = os.getenv("INTERNAL_NOTION_MCP_ACCESS_TOKEN" if INTERNAL else "NOTION_MCP_ACCESS_TOKEN", "").strip()
DIRECT_NOTION_TOKEN = os.getenv("DIRECT_NOTION_MCP_ACCESS_TOKEN", "").strip()


def list_safe_infer_models(api_key, identity_headers):
    with OpenAI(
        base_url=SAFE_INFER_URL, api_key=api_key, default_headers=identity_headers,
        timeout=8, max_retries=0,
    ) as client:
        response = client.models.list()
        return tuple(dict.fromkeys(model.id for model in response.data if model.id))

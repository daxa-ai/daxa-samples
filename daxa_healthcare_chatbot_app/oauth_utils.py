"""Browser OAuth with PKCE for the local gateway and direct Notion routes."""
import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
import streamlit as st

from mcp_utils import gateway_mcp_url
from utils import DIRECT_NOTION_URL

# OAuth returns in a new Streamlit session. Restore the existing conversation
# and route preferences once the one-time state has been redeemed.
_pending = {}
RESUMABLE_KEYS = (
    "chats", "department", "safe_infer", "safe_agent", "notion_tokens",
    "notion_disconnected", "chat_prompt", "saved_gateway_model", "saved_direct_model",
    "saved_gateway_key_input", "saved_direct_key_input", "saved_mcp_key_input",
)


def begin_oauth(gateway_enabled, redirect_uri):
    url = gateway_mcp_url() if gateway_enabled else DIRECT_NOTION_URL
    origin = urlsplit(url)
    metadata_url = (
        f"{url}/.well-known/oauth-authorization-server" if gateway_enabled
        else "https://mcp.notion.com/.well-known/oauth-authorization-server"
    )
    with httpx.Client(timeout=15) as client:
        response = client.get(metadata_url)
        response.raise_for_status()
        metadata = response.json()
        endpoints = {}
        for name in ("authorization_endpoint", "registration_endpoint", "token_endpoint"):
            endpoint = metadata[name]
            parsed = urlsplit(endpoint)
            if (parsed.scheme, parsed.netloc) != (origin.scheme, origin.netloc):
                raise ValueError("OAuth metadata points outside the selected Notion route.")
            endpoints[name] = endpoint

        registration = client.post(
            endpoints["registration_endpoint"],
            json={
                "client_name": "Medication Record Agent",
                "redirect_uris": [redirect_uri],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code"],
                "response_types": ["code"],
            },
        )
        registration.raise_for_status()
        client_id = registration.json()["client_id"]

    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    state = secrets.token_urlsafe(32)
    now = time.monotonic()
    for old_state, (expires, *_) in tuple(_pending.items()):
        if expires <= now:
            _pending.pop(old_state, None)
    snapshot = {key: st.session_state[key] for key in RESUMABLE_KEYS if key in st.session_state}
    _pending[state] = (
        now + 600, gateway_enabled, endpoints["token_endpoint"],
        client_id, verifier, redirect_uri, snapshot,
    )

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge.decode(),
        "code_challenge_method": "S256",
    }
    if not gateway_enabled:
        params.update(scope="default", resource=DIRECT_NOTION_URL)
    elif metadata.get("scopes_supported"):
        params["scope"] = " ".join(metadata["scopes_supported"])
    return f"{endpoints['authorization_endpoint']}?{urlencode(params)}"


def handle_oauth_callback():
    code = st.query_params.get("code")
    error = st.query_params.get("error")
    if not (code or error):
        return
    state = st.query_params.get("state")
    st.query_params.clear()
    pending = _pending.pop(state, None)
    if not pending or pending[0] <= time.monotonic():
        st.error("The Notion sign-in request expired. Start the connection again.")
        return

    _, gateway_enabled, token_endpoint, client_id, verifier, redirect_uri, snapshot = pending
    for key, value in snapshot.items():
        st.session_state[key] = value
    if error:
        st.error("Notion sign-in was declined or interrupted. Start the connection again.")
        return

    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": verifier,
    }
    if not gateway_enabled:
        data["resource"] = DIRECT_NOTION_URL
    try:
        response = httpx.post(token_endpoint, data=data, timeout=15)
        response.raise_for_status()
        tokens = st.session_state.setdefault("notion_tokens", {})
        tokens[gateway_enabled] = response.json()["access_token"]
        st.session_state.safe_agent = gateway_enabled
    except (httpx.HTTPError, KeyError, ValueError):
        st.error("The selected route could not complete Notion sign-in. Try connecting again.")

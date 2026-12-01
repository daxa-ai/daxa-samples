"""Department identities for the two DAXA environments."""
import os
from dataclasses import dataclass

from utils import INTERNAL, INTERNAL_API_KEY, NOTION_API_KEY


@dataclass(frozen=True)
class Department:
    local_email: str
    local_group: str
    mcp_key: str
    inference_email: str
    inference_group: str
    internal_email: str
    internal_group: str

    @property
    def gateway_headers(self):
        if INTERNAL:
            return identity_headers(self.internal_email, self.internal_group)
        return identity_headers(self.local_email, self.local_group)

    @property
    def inference_headers(self):
        if INTERNAL:
            return identity_headers(self.internal_email, self.internal_group)
        return identity_headers(self.inference_email, self.inference_group)


def identity_headers(email, group):
    headers = {}
    if email:
        headers["x-pebblo-user"] = email
    if group:
        headers["x-pebblo-user-groups"] = group
    return headers


def department(name):
    prefix = f"HEALTHCARE_{name.upper()}"
    return Department(
        local_email=os.getenv(f"{prefix}_USER", "").strip(),
        local_group=os.getenv(f"{prefix}_GROUP", "").strip(),
        mcp_key=INTERNAL_API_KEY if INTERNAL else os.getenv(f"{prefix}_MCP_API_KEY") or NOTION_API_KEY,
        inference_email=os.getenv(f"{prefix}_SAFE_INFER_USER", "").strip(),
        inference_group=os.getenv(f"{prefix}_SAFE_INFER_GROUP", "").strip(),
        internal_email=os.getenv(f"{prefix}_INTERNAL_USER", "").strip(),
        internal_group=os.getenv(f"{prefix}_INTERNAL_GROUP", "").strip(),
    )


DEPARTMENTS = {name: department(name) for name in ("Pharmacy", "Nursing", "Research")}

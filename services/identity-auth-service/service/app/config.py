"""Configuration and registered confidential OAuth client store for identity-auth-service."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

SERVICE_NAME = "identity-auth-service"
SERVICE_TITLE = "SRT Identity & Auth Service"
SERVICE_VERSION = "1.2.0"

APP_ENV = os.getenv("APP_ENV", "local").lower()
ISSUER = os.getenv("OIDC_ISSUER", "http://identity-auth-service:8101")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "srt-platform")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_identity:dev_identity_pw@postgres-identity:5432/identity_db"
)
KEY_ID = os.getenv("OIDC_KEY_ID", "srt-dev-key-1")
DEFAULT_TENANT_ID = os.getenv("DEFAULT_TENANT_ID", "00000000-0000-4000-9000-000000000001")
ACCESS_TOKEN_TTL_SECONDS = 300
MAX_SERVICE_TOKEN_TTL_SECONDS = 300
AUTH_CODE_TTL_SECONDS = 120
REFRESH_TOKEN_TTL_SECONDS = 28800


def _sha256_hex(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _load_registered_clients() -> dict[str, dict[str, Any]]:
    raw = os.getenv("OIDC_CLIENTS_JSON", "").strip()
    if raw:
        parsed = json.loads(raw)
        clients: dict[str, dict[str, Any]] = {}
        for cid, cfg in parsed.items():
            secret_hash = cfg.get("secret_sha256") or _sha256_hex(str(cfg["secret"]))
            allowed = list(cfg.get("allowed_tenant_ids") or [])
            if "*" in allowed:
                raise RuntimeError(f"Wildcard tenant '*' is forbidden for OAuth client {cid}")
            clients[cid] = {
                "secret_sha256": secret_hash,
                "grant_types": set(cfg.get("grant_types") or []),
                "redirect_uris": set(cfg.get("redirect_uris") or []),
                "allowed_tenant_ids": allowed,
            }
        return clients

    if APP_ENV != "local":
        raise RuntimeError("OIDC_CLIENTS_JSON must be configured when APP_ENV != 'local'")

    bff_secret = os.getenv("OIDC_BFF_CLIENT_SECRET", "dev_bff_secret_change_in_prod")
    ent_admin_secret = os.getenv("OIDC_ENTITLEMENT_ADMIN_CLIENT_SECRET", "dev_ent_admin_secret_change_in_prod")
    doc_admin_secret = os.getenv("OIDC_DOCUMENT_ADMIN_CLIENT_SECRET", "dev_doc_admin_secret_change_in_prod")
    wf_secret = os.getenv("OIDC_WORKFLOW_CLIENT_SECRET", "dev_workflow_svc_secret")
    int_secret = os.getenv("OIDC_INTEGRATION_CLIENT_SECRET", "dev_integration_secret")
    return {
        "bff-web": {
            "secret_sha256": _sha256_hex(bff_secret),
            "grant_types": {
                "authorization_code",
                "refresh_token",
                "urn:ietf:params:oauth:grant-type:token-exchange",
            },
            "redirect_uris": {
                "http://localhost:8088/callback",
                "http://127.0.0.1:8088/callback",
            },
            "allowed_tenant_ids": [DEFAULT_TENANT_ID],
        },
        "org-entitlement-admin": {
            "secret_sha256": _sha256_hex(ent_admin_secret),
            "grant_types": {"authorization_code", "refresh_token"},
            "redirect_uris": {
                "http://localhost:8088/entitlement-admin/callback",
                "http://127.0.0.1:8092/callback",
            },
            "allowed_tenant_ids": [DEFAULT_TENANT_ID],
        },
        "document-admin": {
            "secret_sha256": _sha256_hex(doc_admin_secret),
            "grant_types": {"authorization_code", "refresh_token"},
            "redirect_uris": {
                "http://localhost:8088/document-admin/callback",
                "http://127.0.0.1:8094/callback",
            },
            "allowed_tenant_ids": [DEFAULT_TENANT_ID],
        },
        "workflow-task-service": {
            "secret_sha256": _sha256_hex(wf_secret),
            "grant_types": {"client_credentials"},
            "redirect_uris": set(),
            "allowed_tenant_ids": [DEFAULT_TENANT_ID],
        },
        "integration-test": {
            "secret_sha256": _sha256_hex(int_secret),
            "grant_types": {"client_credentials"},
            "redirect_uris": set(),
            "allowed_tenant_ids": [
                DEFAULT_TENANT_ID,
                "00000000-0000-4000-9000-000000000099",
            ],
        },
    }


REGISTERED_CLIENTS = _load_registered_clients()

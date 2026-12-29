"""Configuration for identity-auth-service."""

from __future__ import annotations

import os

SERVICE_NAME = "identity-auth-service"
SERVICE_TITLE = "SRT Identity & Auth Service"
SERVICE_VERSION = "1.1.0"

APP_ENV = os.getenv("APP_ENV", "local")
ISSUER = os.getenv("OIDC_ISSUER", "http://identity-auth-service:8101")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "srt-platform")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_identity:dev_identity_pw@postgres:5432/identity_db"
)
KEY_ID = os.getenv("OIDC_KEY_ID", "srt-dev-key-1")
DEFAULT_TENANT_ID = os.getenv("DEFAULT_TENANT_ID", "00000000-0000-4000-9000-000000000001")
ACCESS_TOKEN_TTL_SECONDS = 300
AUTH_CODE_TTL_SECONDS = 120
REFRESH_TOKEN_TTL_SECONDS = 28800

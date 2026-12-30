"""Configuration for org-entitlement-service."""

from __future__ import annotations

import os

SERVICE_NAME = "org-entitlement-service"
SERVICE_TITLE = "SRT Org & Entitlement Service (PDP)"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://svc_entitlement:dev_entitlement_pw@postgres-entitlement:5432/entitlement_db",
)
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
PDP_CACHE_TTL_SEC = int(os.getenv("PDP_CACHE_TTL_SEC", "300"))
PDP_CACHE_PREFIX = "srt:ent:"
ENABLE_BARRIERS = os.getenv("ENABLE_INFORMATION_BARRIERS", "false").lower() == "true"
RMQ_INVALIDATION_QUEUE = "q.entitlement.invalidation.v1"
RMQ_INVALIDATION_BINDINGS = ["entitlement.policy.#", "entitlement.membership.#", "entitlement.barrier.#"]

SENSITIVITY_TIERS = (
    {"code": "PUBLIC_INTERNAL", "label": "Public / Internal", "rank": 1},
    {"code": "CONFIDENTIAL", "label": "Confidential", "rank": 2},
    {"code": "PII_SENSITIVE", "label": "PII Sensitive", "rank": 3},
    {"code": "RESTRICTED_MNPI", "label": "Restricted / MNPI", "rank": 4},
)
SENSITIVITY_RANK = {t["code"]: t["rank"] for t in SENSITIVITY_TIERS}

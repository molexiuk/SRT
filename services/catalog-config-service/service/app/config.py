"""Configuration and domain validation constants for catalog-config-service."""

from __future__ import annotations

import os
import pathlib
import re

SERVICE_NAME = "catalog-config-service"
SERVICE_TITLE = "SRT Catalog & Dynamic Config Service"
SERVICE_VERSION = "1.1.0"

APP_ENV = os.getenv("APP_ENV", "local").lower()
ENABLE_SINGLE_USER_CATALOG_PUBLISH = os.getenv("ENABLE_SINGLE_USER_CATALOG_PUBLISH", "false").lower() == "true"


def allow_single_user_catalog_publish() -> bool:
    """Only allow single-user draft+publish or starter bootstrap in explicit local dev mode."""
    return APP_ENV == "local" and ENABLE_SINGLE_USER_CATALOG_PUBLISH

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_catalog:dev_catalog_pw@postgres-catalog:5432/catalog_db"
)
EXAMPLES_DIR = pathlib.Path(os.getenv("CONTRACTS_EXAMPLES_DIR", "/contracts/schemas/examples"))
CUSTOMER_URL = os.getenv("CUSTOMER_URL", "http://customer-service:8109").rstrip("/")
PRODUCT_URL = os.getenv("PRODUCT_URL", "http://product-service:8110").rstrip("/")
DOCUMENT_URL = os.getenv("DOCUMENT_URL", "http://document-service:8106").rstrip("/")
PDP_URL = os.getenv("PDP_URL", "http://org-entitlement-service:8102").rstrip("/")
REQUEST_URL = os.getenv("REQUEST_URL", "http://request-service:8104").rstrip("/")
RULES_ENGINE_URL = os.getenv("RULES_ENGINE_URL", "http://rules-engine-service:8112").rstrip("/")

VALID_AST_OPS = frozenset({"eq", "neq", "in", "notIn", "gt", "gte", "lt", "lte", "isEmpty", "notEmpty", "matches"})
VALID_DATA_TYPES = frozenset({
    "string", "integer", "decimal", "currency_amount", "date", "datetime", "boolean",
    "enum", "multi_enum", "entity_lookup", "user_lookup", "repeatable_grid",
})
VALID_COMPONENT_TYPES = frozenset({
    "text", "textarea", "number", "currency_amount", "security_id", "bic_swift", "date",
    "settlement_date", "datetime", "select", "multi_select", "checkbox", "radio",
    "entity_lookup", "account_lookup", "user_lookup", "repeatable_grid", "info_callout",
})
VALID_RULE_ACTIONS = frozenset({
    "show", "hide", "require", "unrequire", "enable", "disable",
    "clearValue", "showWarningBanner", "addBarrierTag",
})
VALID_TASK_TYPES = frozenset({
    "ACTION", "CLIENT_DOC_COLLECTION", "DOC_VERIFICATION", "FOUR_EYES_APPROVAL",
    "EXTERNAL_SYSTEM_UPDATE", "RECONCILIATION", "NOTIFICATION_STEP",
})
VALID_QUEUE_MODES = frozenset({"INHERIT_REQUEST_QUEUE", "FIXED_QUEUE_CODE", "ROUTING_RULE_KEY"})
VALID_SENSITIVITIES = frozenset({"PUBLIC_INTERNAL", "CONFIDENTIAL", "RESTRICTED_MNPI", "PII_SENSITIVE"})
VALID_ACCEPTANCE_MODES = frozenset({"DIRECT", "ACCEPT_REQUIRED"})
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")

REQUEST_TYPE_RE = re.compile(r"^[A-Z0-9_]+\.[A-Z0-9_]+$")
FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
TASK_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

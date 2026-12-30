"""Configuration for customer-service."""

from __future__ import annotations

import os

SERVICE_NAME = "customer-service"
SERVICE_TITLE = "SRT Customer Index Service"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_customer:dev_customer_pw@postgres-customer:5432/customer_db"
)
LE_UK = "10000000-0000-4000-8000-000000000101"
LE_US = "10000000-0000-4000-8000-000000000102"

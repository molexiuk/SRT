"""Configuration for product-service."""

from __future__ import annotations

import os

SERVICE_NAME = "product-service"
SERVICE_TITLE = "SRT Product Service"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_product:dev_product_pw@postgres-product:5432/product_db"
)

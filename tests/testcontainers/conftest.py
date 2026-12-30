"""Session-scoped Testcontainers fixtures for isolated SRT integration testing.

Starts ephemeral postgres:16-alpine (bootstrapped with infra/postgres/init/01-init-dbs.sql),
redis:7-alpine, and rabbitmq:3.13-management-alpine containers so tests NEVER touch live
srt-platform data or collide with local host ports.
"""

from __future__ import annotations

import os
import pathlib
import sys
import time
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from testcontainers.core.container import DockerContainer
from testcontainers.core.waiting_utils import wait_for_logs
from testcontainers.postgres import PostgresContainer
from testcontainers.rabbitmq import RabbitMqContainer
from testcontainers.redis import RedisContainer

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SERVICES_DIR = REPO_ROOT / "services"
COMMON_DIR = SERVICES_DIR / "_common"
INIT_SQL = REPO_ROOT / "infra" / "postgres" / "init" / "01-init-dbs.sql"

if str(COMMON_DIR) not in sys.path:
    sys.path.insert(0, str(COMMON_DIR))

TENANT_A = "00000000-0000-4000-9000-000000000001"
TENANT_B = "00000000-0000-4000-9000-000000000099"

SERVICE_DBS: dict[str, dict[str, Any]] = {
    "identity-auth-service": {
        "db": "identity_db",
        "user": "svc_identity",
        "pw": "dev_identity_pw",
        "head": "0003_oauth_persistence",
        "revisions": ["0003_oauth_persistence", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [],
        "non_rls_tables": ["dev_personas"],
    },
    "org-entitlement-service": {
        "db": "entitlement_db",
        "user": "svc_entitlement",
        "pw": "dev_entitlement_pw",
        "head": "0007_composite_tenant_fks",
        "revisions": ["0007_composite_tenant_fks", "0006_queue_rls_and_signals", "0005_scope_user_identity", "0004_enable_rls", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [
            "tenant_memberships", "org_units", "org_unit_closure", "teams", "work_queues",
            "team_memberships", "queue_access_grants", "roles", "role_assignments",
            "user_barrier_clearances", "delegations", "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
    },
    "catalog-config-service": {
        "db": "catalog_db",
        "user": "svc_catalog",
        "pw": "dev_catalog_pw",
        "head": "0005_queue_rls_and_signals",
        "revisions": ["0005_queue_rls_and_signals", "0004_enable_rls", "0003_tenant_composite_keys", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [
            "request_types", "form_schema_versions", "workflow_template_versions",
            "sla_policies", "routing_rules", "business_calendars", "business_calendar_holidays",
            "outbox_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
    },
    "request-service": {
        "db": "request_db",
        "user": "svc_request",
        "pw": "dev_request_pw",
        "head": "0005_queue_rls_and_signals",
        "revisions": ["0005_queue_rls_and_signals", "0004_enable_rls", "0003_tenant_composite_keys", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [
            "service_requests", "request_assignment_history", "request_comments",
            "request_links", "reassignment_reason_codes", "idempotency_keys",
            "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
    },
    "workflow-task-service": {
        "db": "workflow_db",
        "user": "svc_workflow",
        "pw": "dev_workflow_pw",
        "head": "0006_queue_rls_and_signals",
        "revisions": ["0006_queue_rls_and_signals", "0005_workflow_security_fields", "0004_enable_rls", "0003_tenant_composite_keys", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [
            "workflow_instances", "task_instances", "task_dependencies", "task_approvals", "verified_doc_refs",
            "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
    },
    "document-service": {
        "db": "document_db",
        "user": "svc_document",
        "pw": "dev_document_pw",
        "head": "0008_object_cleanup_queue",
        "revisions": ["0008_object_cleanup_queue", "0007_queue_rls_and_signals", "0006_resource_scope_proj", "0005_doc_security_checks", "0004_enable_rls", "0003_tenant_composite_keys", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [
            "documents", "allowed_file_formats", "document_types", "client_upload_links",
            "resource_scope_projections", "object_cleanup_queue", "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals", "object_cleanup_signals"],
    },
    "notification-service": {
        "db": "notification_db",
        "user": "svc_notification",
        "pw": "dev_notification_pw",
        "head": "0006_queue_rls_and_signals",
        "revisions": ["0006_queue_rls_and_signals", "0005_notif_security_fields", "0004_enable_rls", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": ["notifications", "inbox_processed_events"],
        "non_rls_tables": [],
    },
    "audit-service": {
        "db": "audit_db",
        "user": "svc_audit",
        "pw": "dev_audit_pw",
        "head": "0005_queue_rls_and_signals",
        "revisions": ["0005_queue_rls_and_signals", "0004_enable_rls", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": ["audit_events", "inbox_processed_events"],
        "non_rls_tables": [],
    },
    "customer-service": {
        "db": "customer_db",
        "user": "svc_customer",
        "pw": "dev_customer_pw",
        "head": "0006_composite_tenant_fks",
        "revisions": ["0006_composite_tenant_fks", "0005_queue_rls_and_signals", "0004_enable_rls", "0003_tenant_composite_keys", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": [
            "customers", "customer_accounts", "customer_contacts", "customer_external_refs",
            "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
    },
    "product-service": {
        "db": "product_db",
        "user": "svc_product",
        "pw": "dev_product_pw",
        "head": "0005_queue_rls_and_signals",
        "revisions": ["0005_queue_rls_and_signals", "0004_enable_rls", "0003_tenant_composite_keys", "0002_add_multi_tenancy", "0001_initial_schema"],
        "rls_tables": ["asset_classes", "products", "outbox_events", "inbox_processed_events"],
        "non_rls_tables": ["outbox_tenant_signals"],
    },
}


def run_alembic(service_name: str, sa_url: str, action: str = "upgrade", target: str = "head") -> None:
    alembic_dir = SERVICES_DIR / service_name / "db"
    cfg = Config(str(alembic_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(alembic_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", sa_url.replace("%", "%%"))
    cfg.attributes["skip_logging_config"] = True
    if action == "upgrade":
        command.upgrade(cfg, target)
    elif action == "downgrade":
        command.downgrade(cfg, target)
    else:
        raise ValueError(f"Unsupported Alembic action: {action}")


def make_sa_url(pg_info: dict[str, Any], *, user: str, pw: str, db: str) -> str:
    return f"postgresql+asyncpg://{user}:{pw}@{pg_info['host']}:{pg_info['port']}/{db}"


async def open_pg(pg_info: dict[str, Any], *, user: str, pw: str, db: str) -> asyncpg.Connection:
    return await asyncpg.connect(host=pg_info["host"], port=pg_info["port"], user=user, password=pw, database=db)


@pytest.fixture(scope="session")
def pg_info() -> Any:
    container = PostgresContainer(
        image="postgres:16-alpine",
        username="postgres",
        password="test_postgres_password",
        dbname="postgres",
    )
    container.with_volume_mapping(str(INIT_SQL), "/docker-entrypoint-initdb.d/01-init-dbs.sql", mode="ro")
    with container as pg:
        host = pg.get_container_host_ip()
        port = int(pg.get_exposed_port(5432))
        info = {"host": host, "port": port, "admin_user": "postgres", "admin_pw": "test_postgres_password"}
        # Run all 10 service Alembic upgrades to head once per test session
        for svc_name, meta in SERVICE_DBS.items():
            url = make_sa_url(info, user=meta["user"], pw=meta["pw"], db=meta["db"])
            run_alembic(svc_name, url, action="upgrade", target="head")
        yield info


@pytest.fixture(scope="session")
def redis_url() -> Any:
    with RedisContainer(image="redis:7-alpine") as rc:
        host = rc.get_container_host_ip()
        port = int(rc.get_exposed_port(6379))
        yield f"redis://{host}:{port}/0"


@pytest.fixture(scope="session")
def rmq_url() -> Any:
    os.environ.setdefault("RABBITMQ_DEFAULT_USER", "srt")
    os.environ.setdefault("RABBITMQ_DEFAULT_PASS", "dev_rmq_password")
    container = (
        RabbitMqContainer(image="rabbitmq:3.13-management-alpine")
        .with_env("RABBITMQ_DEFAULT_USER", "srt")
        .with_env("RABBITMQ_DEFAULT_PASS", "dev_rmq_password")
    )
    with container as mq:
        host = mq.get_container_host_ip()
        port = int(mq.get_exposed_port(5672))
        yield f"amqp://srt:dev_rmq_password@{host}:{port}/"

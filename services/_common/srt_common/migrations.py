"""Shared async-safe Alembic migration helpers for SRT microservices.

Each service owns its own ``alembic.ini`` and ``migrations/`` directory so
services stay standalone while sharing only the small runner utility.
"""

from __future__ import annotations

import asyncio
import logging
import os
import pathlib
from typing import Any

from alembic import command
from alembic.config import Config

logger = logging.getLogger(__name__)


def exec_script(op_conn: Any, sql: str) -> None:
    """Execute a multi-statement PostgreSQL DDL script via asyncpg simple query protocol."""
    if not sql or not sql.strip():
        return
    if op_conn.dialect.driver == "asyncpg":
        from sqlalchemy.util.concurrency import await_only

        raw = op_conn.connection.driver_connection
        await_only(raw.execute(sql))
    else:
        op_conn.exec_driver_sql(sql)


def _upgrade_sync(service_root: pathlib.Path, database_url: str, target: str) -> None:
    ini_path = service_root / "alembic.ini"
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(service_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    cfg.attributes["skip_logging_config"] = True
    command.upgrade(cfg, target)


async def run_migrations(
    service_root: str | pathlib.Path,
    database_url: str,
    target: str = "head",
) -> None:
    """Run ``alembic upgrade`` in a worker thread when AUTO_RUN_MIGRATIONS is enabled."""
    if os.getenv("AUTO_RUN_MIGRATIONS", "true").lower() != "true":
        logger.info("AUTO_RUN_MIGRATIONS=false; skipping startup Alembic upgrade")
        return
    root = pathlib.Path(service_root).resolve()
    logger.info("Running Alembic upgrade -> %s (%s)", target, root)
    await asyncio.to_thread(_upgrade_sync, root, database_url, target)

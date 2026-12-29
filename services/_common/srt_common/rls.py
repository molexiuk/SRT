"""PostgreSQL Row-Level Security (RLS) transaction-scoped tenant context helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

TENANT_GUC = "app.current_tenant_id"


async def set_tenant_context(session: AsyncSession, tenant_id: str) -> None:
    """Set transaction-local app.current_tenant_id for PostgreSQL RLS."""
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, true)"),
        {"tid": str(tenant_id)},
    )


async def set_scoped_guc(session: AsyncSession, name: str, value: str) -> None:
    """Set a narrowly scoped transaction-local GUC (used for token/workflow lookup policies)."""
    await session.execute(
        text("SELECT set_config(:guc_name, :val, true)"),
        {"guc_name": name, "val": str(value)},
    )


@asynccontextmanager
async def tenant_session(
    session_factory: async_sessionmaker[AsyncSession],
    tenant_id: str,
) -> AsyncIterator[AsyncSession]:
    """Open an AsyncSession pinned to one tenant_id across any commits/rollbacks inside the block."""
    tid = str(tenant_id)
    async with session_factory() as session:
        def _apply_tenant(_sess, _transaction, connection) -> None:
            connection.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, true)"),
                {"tid": tid},
            )

        event.listen(session.sync_session, "after_begin", _apply_tenant)
        try:
            await set_tenant_context(session, tid)
            yield session
        finally:
            event.remove(session.sync_session, "after_begin", _apply_tenant)

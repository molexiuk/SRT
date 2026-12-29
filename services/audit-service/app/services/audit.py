"""Append-only audit chain persistence, query, and integrity verification."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import DEFAULT_TENANT_ID

from app.config import GENESIS_HASH, SYSTEM_ACTOR_ID
from app.hashing import build_canonical_entry, compute_entry_hash
from app.serializers import serialize_audit_event


async def append_entry(
    session: AsyncSession,
    *,
    tenant_id: str = DEFAULT_TENANT_ID,
    event_id: str,
    event_type: str,
    source_service: str,
    actor_user_id: str,
    on_behalf_of: str | None,
    resource_type: str,
    resource_id: str | None,
    outcome: str,
    sensitivity: str,
    barriers: list[str],
    diff_summary: dict[str, Any],
    correlation_id: str,
    occurred_at: str,
) -> None:
    pmonth = occurred_at[:7]
    # Serialize chain tip per (tenant_id, partition_month)
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": f"{tenant_id}:{pmonth}"},
    )
    tip = (
        await session.execute(
            text(
                "SELECT sequence_no, entry_hash FROM audit_events "
                "WHERE tenant_id = CAST(:tid AS UUID) AND partition_month = :pm "
                "ORDER BY sequence_no DESC LIMIT 1"
            ),
            {"tid": tenant_id, "pm": pmonth},
        )
    ).first()
    seq_no = (int(tip[0]) + 1) if tip else 1
    prev_hash = str(tip[1]) if tip else GENESIS_HASH
    canonical = build_canonical_entry(
        partition_month=pmonth,
        sequence_no=seq_no,
        event_id=event_id,
        event_type=event_type,
        source_service=source_service,
        actor_user_id=actor_user_id,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        correlation_id=correlation_id,
        occurred_at=occurred_at,
    )
    entry_hash = compute_entry_hash(prev_hash, canonical)
    await session.execute(
        text(
            """
            INSERT INTO audit_events (
                id, tenant_id, partition_month, sequence_no, event_id, event_type, source_service,
                actor_user_id, on_behalf_of_user_id, resource_type, resource_id, outcome,
                sensitivity_tier, barrier_tags, diff_summary, correlation_id, occurred_at,
                prev_entry_hash, entry_hash
            ) VALUES (
                :id, CAST(:tid AS UUID), :pm, :seq, :eid, :et, :src, :actor, :obo, :rt, :rid, :out,
                :sens, :bt, CAST(:diff AS JSONB), :cid, :occ, :ph, :eh
            )
            """
        ),
        {
            "id": str(uuid.uuid4()),
            "tid": tenant_id,
            "pm": pmonth,
            "seq": seq_no,
            "eid": event_id,
            "et": event_type,
            "src": source_service,
            "actor": actor_user_id,
            "obo": on_behalf_of,
            "rt": resource_type,
            "rid": resource_id,
            "out": outcome,
            "sens": sensitivity,
            "bt": barriers,
            "diff": json.dumps(diff_summary),
            "cid": correlation_id,
            "occ": datetime.fromisoformat(occurred_at.replace("Z", "+00:00")),
            "ph": prev_hash,
            "eh": entry_hash,
        },
    )


async def handle_incoming_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    etype = envelope.get("type", "")
    subj = envelope.get("subject", "")
    rtype, _, rid = subj.partition("/")
    outcome = "DENY" if "denied" in etype else "SUCCESS"
    await append_entry(
        session,
        tenant_id=envelope.get("srttenantid") or DEFAULT_TENANT_ID,
        event_id=envelope["id"],
        event_type=etype,
        source_service=envelope.get("source", "urn:srt:unknown").replace("urn:srt:", ""),
        actor_user_id=envelope.get("srtactorid") or SYSTEM_ACTOR_ID,
        on_behalf_of=envelope.get("srtonbehalfof"),
        resource_type=rtype.upper() or "REQUEST",
        resource_id=rid or None,
        outcome=outcome,
        sensitivity=envelope.get("srtsensitivity", "PUBLIC_INTERNAL"),
        barriers=list(envelope.get("srtbarriertags") or []),
        diff_summary=envelope.get("data", {}),
        correlation_id=envelope.get("srtcorrelationid") or str(uuid.uuid4()),
        occurred_at=envelope.get("time") or datetime.now(timezone.utc).isoformat(),
    )


async def query_audit_events(
    session: AsyncSession,
    *,
    tenant_id: str = DEFAULT_TENANT_ID,
    request_id: str | None = None,
    event_type: str | None = None,
    outcome: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    clauses = ["tenant_id = CAST(:tid AS UUID)"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if request_id:
        clauses.append("resource_id = :rid")
        params["rid"] = request_id
    if event_type:
        clauses.append("event_type ILIKE '%' || :et || '%'")
        params["et"] = event_type
    if outcome:
        clauses.append("outcome = :out")
        params["out"] = outcome
    rows = (
        await session.execute(
            text(
                f"SELECT * FROM audit_events WHERE {' AND '.join(clauses)} "
                "ORDER BY occurred_at DESC, sequence_no DESC LIMIT :limit"
            ),
            params,
        )
    ).mappings().all()
    return {"items": [serialize_audit_event(r) for r in rows]}


async def verify_chain_integrity(
    session: AsyncSession, partition_month: str, *, tenant_id: str = DEFAULT_TENANT_ID
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM audit_events "
                "WHERE tenant_id = CAST(:tid AS UUID) AND partition_month = :pm "
                "ORDER BY sequence_no ASC"
            ),
            {"tid": tenant_id, "pm": partition_month},
        )
    ).mappings().all()
    expected_prev = GENESIS_HASH
    for r in rows:
        canonical = build_canonical_entry(
            partition_month=r["partition_month"],
            sequence_no=int(r["sequence_no"]),
            event_id=str(r["event_id"]),
            event_type=r["event_type"],
            source_service=r["source_service"],
            actor_user_id=str(r["actor_user_id"]),
            resource_type=r["resource_type"],
            resource_id=r["resource_id"],
            outcome=r["outcome"],
            correlation_id=str(r["correlation_id"]),
            occurred_at=r["occurred_at"].isoformat(),
        )
        recomputed = compute_entry_hash(expected_prev, canonical)
        if r["prev_entry_hash"] != expected_prev or r["entry_hash"] != recomputed:
            return {
                "partitionMonth": partition_month,
                "valid": False,
                "checkedEntries": int(r["sequence_no"]),
                "firstBrokenEntryId": str(r["id"]),
            }
        expected_prev = r["entry_hash"]
    return {
        "tenantId": tenant_id,
        "partitionMonth": partition_month,
        "valid": True,
        "checkedEntries": len(rows),
        "firstBrokenEntryId": None,
    }

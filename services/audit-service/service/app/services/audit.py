"""Append-only audit chain persistence, query, and integrity verification."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import GENESIS_HASH, SYSTEM_ACTOR_ID
from app.hashing import build_canonical_entry, compute_entry_hash, normalize_utc_iso
from app.serializers import serialize_audit_event


def _require_tenant_uuid(raw: str | None) -> str:
    if not raw or not str(raw).strip():
        raise ValueError("audit-service requires a valid tenant_id / srttenantid")
    return str(uuid.UUID(str(raw).strip()))


def _classify_outcome(event_type: str) -> str:
    et = event_type.lower()
    if "denied" in et:
        return "DENY"
    if "rejected" in et:
        return "REJECTED"
    if "revoked" in et:
        return "REVOKED"
    if "quarantined" in et or "invalid_type" in et or "failed" in et:
        return "FAILED"
    return "SUCCESS"


def _escape_ilike(raw: str) -> str:
    return raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def append_entry(
    session: AsyncSession,
    *,
    tenant_id: str,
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
    tid = _require_tenant_uuid(tenant_id)
    occ_iso = normalize_utc_iso(occurred_at)
    occ_dt = datetime.fromisoformat(occ_iso.replace("Z", "+00:00"))
    pmonth = occ_iso[:7]
    sorted_barriers = sorted(str(b) for b in (barriers or []))
    sens = sensitivity or "PUBLIC_INTERNAL"
    # Serialize chain tip per (tenant_id, partition_month) using 64-bit advisory lock.
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
        {"lock_key": f"{tid}:{pmonth}"},
    )
    tip = (
        await session.execute(
            text(
                "SELECT sequence_no, entry_hash FROM audit_events "
                "WHERE tenant_id = CAST(:tid AS UUID) AND partition_month = :pm "
                "ORDER BY sequence_no DESC LIMIT 1"
            ),
            {"tid": tid, "pm": pmonth},
        )
    ).first()
    seq_no = (int(tip[0]) + 1) if tip else 1
    prev_hash = str(tip[1]) if tip else GENESIS_HASH
    canonical = build_canonical_entry(
        tenant_id=tid,
        partition_month=pmonth,
        sequence_no=seq_no,
        event_id=event_id,
        event_type=event_type,
        source_service=source_service,
        actor_user_id=actor_user_id,
        on_behalf_of_user_id=on_behalf_of,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        sensitivity_tier=sens,
        barrier_tags=sorted_barriers,
        diff_summary=diff_summary,
        correlation_id=correlation_id,
        occurred_at=occ_iso,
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
            "tid": tid,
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
            "sens": sens,
            "bt": sorted_barriers,
            "diff": json.dumps(diff_summary, sort_keys=True),
            "cid": correlation_id,
            "occ": occ_dt,
            "ph": prev_hash,
            "eh": entry_hash,
        },
    )


async def handle_incoming_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    tid = _require_tenant_uuid(envelope.get("srttenantid"))
    etype = envelope.get("type", "")
    subj = envelope.get("subject", "")
    rtype, _, rid = subj.partition("/")
    outcome = _classify_outcome(etype)
    await append_entry(
        session,
        tenant_id=tid,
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
    tenant_id: str,
    request_id: str | None = None,
    event_type: str | None = None,
    outcome: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    tid = _require_tenant_uuid(tenant_id)
    clauses = ["tenant_id = CAST(:tid AS UUID)"]
    params: dict[str, Any] = {"tid": tid, "limit": limit}
    if request_id:
        clauses.append("resource_id = :rid")
        params["rid"] = request_id
    if event_type:
        clauses.append("event_type ILIKE '%' || :et || '%' ESCAPE '\\'")
        params["et"] = _escape_ilike(event_type[:128])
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
    session: AsyncSession, partition_month: str, *, tenant_id: str
) -> dict[str, Any]:
    tid = _require_tenant_uuid(tenant_id)
    expected_prev = GENESIS_HASH
    expected_seq = 1
    checked = 0
    stream = await session.stream(
        text(
            "SELECT * FROM audit_events "
            "WHERE tenant_id = CAST(:tid AS UUID) AND partition_month = :pm "
            "ORDER BY sequence_no ASC"
        ),
        {"tid": tid, "pm": partition_month},
    )
    async for r in stream.mappings():
        checked += 1
        actual_seq = int(r["sequence_no"])
        if actual_seq != expected_seq:
            return {
                "tenantId": tid,
                "partitionMonth": partition_month,
                "valid": False,
                "checkedEntries": checked,
                "firstBrokenEntryId": str(r["id"]),
                "tipHash": expected_prev,
            }
        canonical = build_canonical_entry(
            tenant_id=str(r["tenant_id"]),
            partition_month=r["partition_month"],
            sequence_no=actual_seq,
            event_id=str(r["event_id"]),
            event_type=r["event_type"],
            source_service=r["source_service"],
            actor_user_id=str(r["actor_user_id"]),
            on_behalf_of_user_id=str(r["on_behalf_of_user_id"]) if r["on_behalf_of_user_id"] else None,
            resource_type=r["resource_type"],
            resource_id=r["resource_id"],
            outcome=r["outcome"],
            sensitivity_tier=r["sensitivity_tier"] or "PUBLIC_INTERNAL",
            barrier_tags=list(r["barrier_tags"] or []),
            diff_summary=r["diff_summary"],
            correlation_id=str(r["correlation_id"]),
            occurred_at=r["occurred_at"],
        )
        recomputed = compute_entry_hash(expected_prev, canonical)
        if r["prev_entry_hash"] != expected_prev or r["entry_hash"] != recomputed:
            return {
                "tenantId": tid,
                "partitionMonth": partition_month,
                "valid": False,
                "checkedEntries": checked,
                "firstBrokenEntryId": str(r["id"]),
                "tipHash": expected_prev,
            }
        expected_prev = r["entry_hash"]
        expected_seq += 1
    return {
        "tenantId": tid,
        "partitionMonth": partition_month,
        "valid": True,
        "checkedEntries": checked,
        "firstBrokenEntryId": None,
        "tipHash": expected_prev,
    }

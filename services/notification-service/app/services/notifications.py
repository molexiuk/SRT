"""Notification summarization, persistence, SSE broadcast, and inbox queries (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import DEFAULT_TENANT_ID

from app.config import SSE_CHANNEL, SYSTEM_ACTOR_ID
from app.db import get_redis
from app.serializers import serialize_notification


def summarize_event(envelope: dict[str, Any]) -> tuple[str, str, str]:
    etype = envelope.get("type", "")
    data = envelope.get("data", {})
    if etype == "request.case.created.v1":
        return "INFO", f"New Request {data.get('requestNumber', '')}", f"{data.get('requestTypeCode')} submitted and routed to queue."
    if etype == "request.case.reassigned.v1":
        return "WARNING", "Request Reassigned", f"Moved to new queue ({data.get('reasonCode')}) — reassignment #{data.get('reassignmentCount')}."
    if etype == "request.case.ping_pong_alert.v1":
        return "CRITICAL", f"Ping-Pong Alert: {data.get('requestNumber', '')}", f"Request bounced {data.get('reassignmentCount')} times — escalated for Ops Lead review."
    if etype == "document.file.verified.v1":
        return "INFO", "Document Verified", f"{data.get('documentType')} passed verification checklist."
    if etype == "document.file.rejected.v1":
        return "WARNING", "Document Rejected", f"{data.get('documentType')} rejected — rework task reopened."
    if etype == "document.file.invalid_type.v1":
        return "WARNING", "Invalid File Type", data.get("detail") or "Uploaded document does not match its declared file format."
    if etype == "document.file.quarantined.v1":
        return "CRITICAL", "Security Alert: File Quarantined", "Uploaded document failed malware check and is locked."
    if etype == "document.file.upload_completed.v1":
        return "INFO", "Client Document Uploaded", f"{data.get('documentType')} received via {data.get('sourceChannel', 'upload')}."
    if etype == "workflow.task.completed.v1" and data.get("workflowCompleted"):
        return "INFO", "Workflow Completed", "All mandatory tasks finished; request resolved."
    if etype == "workflow.sla.warning.v1":
        pct = data.get("thresholdPct", 75)
        rnum = data.get("requestNumber", "")
        cal = data.get("businessCalendarCode", "GLOBAL")
        return "WARNING", f"SLA Warning ({pct}%): {rnum}", f"Reached {pct}% of SLA target ({cal} calendar)."
    if etype == "workflow.sla.breached.v1":
        rnum = data.get("requestNumber", "")
        cal = data.get("businessCalendarCode", "GLOBAL")
        return "CRITICAL", f"SLA Breached: {rnum}", f"SLA deadline exceeded ({cal} calendar) — request escalated."
    return "INFO", f"Event: {etype}", "Operational state updated."


async def handle_incoming_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    etype = envelope.get("type", "")
    data = envelope.get("data", {})
    tenant_id = envelope.get("srttenantid") or DEFAULT_TENANT_ID
    severity, title, body = summarize_event(envelope)
    recipient = data.get("toAssigneeUserId") or envelope.get("srtactorid")
    nid = str(uuid.uuid4())
    await session.execute(
        text(
            """
            INSERT INTO notifications (
                tenant_id, id, recipient_user_id, event_id, event_type, severity, title, body, resource_type, resource_id
            ) VALUES (CAST(:tid AS UUID), :id, :rec, :eid, :et, :sev, :t, :b, 'REQUEST', :rid)
            """
        ),
        {
            "tid": tenant_id,
            "id": nid,
            "rec": recipient if recipient and recipient != SYSTEM_ACTOR_ID else None,
            "eid": envelope["id"],
            "et": etype,
            "sev": severity,
            "t": title,
            "b": body,
            "rid": data.get("requestId"),
        },
    )
    redis_client = get_redis()
    if redis_client:
        try:
            await redis_client.publish(
                SSE_CHANNEL,
                json.dumps(
                    {
                        "id": nid,
                        "tenantId": tenant_id,
                        "eventType": etype,
                        "severity": severity,
                        "title": title,
                        "body": body,
                        "requestId": data.get("requestId"),
                        "time": envelope.get("time"),
                    }
                ),
            )
        except Exception:
            pass


async def list_notifications(
    session: AsyncSession, *, tenant_id: str, unread_only: bool = False, limit: int = 30
) -> dict[str, Any]:
    where = "WHERE tenant_id = CAST(:tid AS UUID)"
    if unread_only:
        where += " AND is_read = FALSE"
    rows = (
        await session.execute(
            text(f"SELECT * FROM notifications {where} ORDER BY created_at DESC LIMIT :lim"),
            {"tid": tenant_id, "lim": limit},
        )
    ).mappings().all()
    unread = (
        await session.execute(
            text("SELECT COUNT(*) FROM notifications WHERE tenant_id = CAST(:tid AS UUID) AND is_read = FALSE"),
            {"tid": tenant_id},
        )
    ).scalar() or 0
    return {"unreadCount": int(unread), "items": [serialize_notification(r) for r in rows]}


async def mark_notification_read(session: AsyncSession, notification_id: str, *, tenant_id: str) -> None:
    await session.execute(
        text("UPDATE notifications SET is_read = TRUE WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
        {"id": notification_id, "tid": tenant_id},
    )
    await session.commit()


async def mark_all_notifications_read(session: AsyncSession, *, tenant_id: str) -> None:
    await session.execute(
        text("UPDATE notifications SET is_read = TRUE WHERE tenant_id = CAST(:tid AS UUID) AND is_read = FALSE"),
        {"tid": tenant_id},
    )
    await session.commit()

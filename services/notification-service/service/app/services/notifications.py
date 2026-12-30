"""Notification summarization, persistence, post-commit SSE broadcast, and scoped inbox queries."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.errors import ProblemError

from app.config import SYSTEM_ACTOR_ID
from app.db import get_redis
from app.serializers import serialize_notification

logger = logging.getLogger(__name__)
_TITLE_MAX = 240
_BODY_MAX = 1000


def _parse_uuid_or_400(raw: str, label: str = "id") -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError) as exc:
        raise ProblemError(400, "ERR_INVALID_ID", f"Invalid {label}", f"{label} must be a valid UUID.") from exc


def summarize_event(envelope: dict[str, Any]) -> tuple[str, str, str]:
    etype = str(envelope.get("type", ""))[:128]
    data = envelope.get("data", {})
    if etype == "request.case.created.v1":
        sev, title, body = (
            "INFO",
            f"New Request {data.get('requestNumber', '')}",
            f"{data.get('requestTypeCode')} submitted and routed to queue.",
        )
    elif etype == "request.case.reassigned.v1":
        sev, title, body = (
            "WARNING",
            "Request Reassigned",
            f"Moved to new queue ({data.get('reasonCode')}) — reassignment #{data.get('reassignmentCount')}.",
        )
    elif etype == "request.case.ping_pong_alert.v1":
        sev, title, body = (
            "CRITICAL",
            f"Ping-Pong Alert: {data.get('requestNumber', '')}",
            f"Request bounced {data.get('reassignmentCount')} times — escalated for Ops Lead review.",
        )
    elif etype == "document.file.verified.v1":
        sev, title, body = "INFO", "Document Verified", f"{data.get('documentType')} passed verification checklist."
    elif etype == "document.file.rejected.v1":
        sev, title, body = "WARNING", "Document Rejected", f"{data.get('documentType')} rejected — rework task reopened."
    elif etype == "document.file.invalid_type.v1":
        sev, title, body = "WARNING", "Invalid File Type", "Uploaded document failed format validation."
    elif etype == "document.file.quarantined.v1":
        sev, title, body = "CRITICAL", "Security Alert: File Quarantined", "Uploaded document failed malware check and is locked."
    elif etype == "document.file.upload_completed.v1":
        sev, title, body = (
            "INFO",
            "Client Document Uploaded",
            f"{data.get('documentType')} received via {data.get('sourceChannel', 'upload')}.",
        )
    elif etype == "workflow.task.completed.v1" and data.get("workflowCompleted"):
        sev, title, body = "INFO", "Workflow Completed", "All mandatory tasks finished; request resolved."
    elif etype == "workflow.sla.warning.v1":
        pct = data.get("thresholdPct", 75)
        rnum = data.get("requestNumber", "")
        cal = data.get("businessCalendarCode", "GLOBAL")
        sev, title, body = "WARNING", f"SLA Warning ({pct}%): {rnum}", f"Reached {pct}% of SLA target ({cal} calendar)."
    elif etype == "workflow.sla.breached.v1":
        rnum = data.get("requestNumber", "")
        cal = data.get("businessCalendarCode", "GLOBAL")
        sev, title, body = "CRITICAL", f"SLA Breached: {rnum}", f"SLA deadline exceeded ({cal} calendar) — request escalated."
    else:
        sev, title, body = "INFO", f"Event: {etype}", "Operational state updated."
    return sev, title[:_TITLE_MAX], body[:_BODY_MAX]


async def _publish_sse(channel: str, payload: str) -> None:
    redis_client = get_redis()
    if not redis_client:
        return
    try:
        await redis_client.publish(channel, payload)
    except Exception:
        logger.warning("Failed publishing SSE event to %s", channel, exc_info=True)


def _flush_pending_sse(sync_sess: Any) -> None:
    pending = sync_sess.info.pop("_pending_sse", None)
    if not pending:
        return
    loop = sync_sess.info.pop("_pending_sse_loop", None)
    if loop is None:
        return
    for channel, payload in pending:
        loop.create_task(_publish_sse(channel, payload))


def _clear_pending_sse(sync_sess: Any) -> None:
    sync_sess.info.pop("_pending_sse", None)
    sync_sess.info.pop("_pending_sse_loop", None)


def _schedule_post_commit_sse(session: AsyncSession, channel: str, payload: str) -> None:
    sync_sess = session.sync_session
    sync_sess.info.setdefault("_pending_sse", []).append((channel, payload))
    sync_sess.info["_pending_sse_loop"] = asyncio.get_running_loop()
    if not sync_sess.info.get("_pending_sse_hooked"):
        sync_sess.info["_pending_sse_hooked"] = True
        event.listen(sync_sess, "after_commit", _flush_pending_sse)
        event.listen(sync_sess, "after_rollback", _clear_pending_sse)


async def handle_incoming_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    etype = str(envelope.get("type", ""))[:128]
    data = envelope.get("data", {})
    tenant_id = envelope.get("srttenantid")
    if not tenant_id:
        raise ValueError("Incoming notification event missing required srttenantid")
    uuid.UUID(str(tenant_id))

    severity, title, body = summarize_event(envelope)
    raw_recipient = data.get("toAssigneeUserId") or data.get("recipientUserId") or data.get("requesterUserId") or envelope.get("srtactorid")
    recipient: str | None = None
    if raw_recipient and str(raw_recipient) != SYSTEM_ACTOR_ID:
        try:
            recipient = str(uuid.UUID(str(raw_recipient)))
        except ValueError:
            recipient = None

    sensitivity = str(envelope.get("srtsensitivity") or "PUBLIC_INTERNAL")
    barriers = list(envelope.get("srtbarriertags") or [])
    nid = str(uuid.uuid4())
    await session.execute(
        text(
            """
            INSERT INTO notifications (
                tenant_id, id, recipient_user_id, event_id, event_type, severity, title, body,
                resource_type, resource_id, sensitivity_tier, barrier_tags
            ) VALUES (
                CAST(:tid AS UUID), :id, CAST(:rec AS UUID), :eid, :et, :sev, :t, :b,
                'REQUEST', :rid, :sens, CAST(:barriers AS TEXT[])
            )
            """
        ),
        {
            "tid": str(tenant_id),
            "id": nid,
            "rec": recipient,
            "eid": envelope["id"],
            "et": etype,
            "sev": severity,
            "t": title,
            "b": body,
            "rid": data.get("requestId"),
            "sens": sensitivity,
            "barriers": barriers,
        },
    )

    # Publish strictly after DB commit onto tenant/user-isolated channel
    if recipient:
        channel = f"srt:sse:{tenant_id}:u:{recipient}"
    elif sensitivity == "PUBLIC_INTERNAL" and not barriers:
        channel = f"srt:sse:{tenant_id}:all"
    else:
        # Never broadcast classified/barriered events without a targeted recipient
        return

    payload = json.dumps(
        {
            "id": nid,
            "tenantId": str(tenant_id),
            "recipientUserId": recipient,
            "eventType": etype,
            "severity": severity,
            "title": title,
            "body": body,
            "requestId": data.get("requestId"),
            "sensitivityTier": sensitivity,
            "barrierTags": barriers,
            "time": envelope.get("time"),
        }
    )
    _schedule_post_commit_sse(session, channel, payload)


async def list_notifications(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    unread_only: bool = False,
    limit: int = 30,
) -> dict[str, Any]:
    vis_clause = (
        "tenant_id = CAST(:tid AS UUID) AND ("
        "recipient_user_id = CAST(:uid AS UUID) "
        "OR (recipient_user_id IS NULL AND sensitivity_tier = 'PUBLIC_INTERNAL' AND cardinality(barrier_tags) = 0)"
        ")"
    )
    where = f"WHERE {vis_clause}" + (" AND is_read = FALSE" if unread_only else "")
    rows = (
        await session.execute(
            text(f"SELECT * FROM notifications {where} ORDER BY created_at DESC LIMIT :lim"),
            {"tid": tenant_id, "uid": user_id, "lim": limit},
        )
    ).mappings().all()
    unread = (
        await session.execute(
            text(f"SELECT COUNT(*) FROM notifications WHERE {vis_clause} AND is_read = FALSE"),
            {"tid": tenant_id, "uid": user_id},
        )
    ).scalar() or 0
    return {"unreadCount": int(unread), "items": [serialize_notification(r) for r in rows]}


async def mark_notification_read(
    session: AsyncSession, notification_id: str, *, tenant_id: str, user_id: str
) -> None:
    nid = _parse_uuid_or_400(notification_id, "notificationId")
    updated = (
        await session.execute(
            text(
                "UPDATE notifications SET is_read = TRUE "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) "
                "AND recipient_user_id = CAST(:uid AS UUID) "
                "RETURNING id"
            ),
            {"id": nid, "tid": tenant_id, "uid": user_id},
        )
    ).scalar()
    if not updated:
        raise ProblemError(404, "ERR_NOTIFICATION_NOT_FOUND", "Notification not found")
    await session.commit()


async def mark_all_notifications_read(
    session: AsyncSession, *, tenant_id: str, user_id: str
) -> None:
    await session.execute(
        text(
            "UPDATE notifications SET is_read = TRUE "
            "WHERE tenant_id = CAST(:tid AS UUID) "
            "AND recipient_user_id = CAST(:uid AS UUID) "
            "AND is_read = FALSE"
        ),
        {"tid": tenant_id, "uid": user_id},
    )
    await session.commit()

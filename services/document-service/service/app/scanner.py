"""Content inspection, magic-byte validation, integrity checks, and async AV scanning."""

from __future__ import annotations

import asyncio
import codecs
import io
import logging
import zipfile
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from srt_common.errors import ProblemError
from srt_common.rls import tenant_session

from app.config import AV_SCAN_DELAY_SECONDS, MAX_UPLOAD_BYTES, MINIO_BUCKET
from app.db import SessionLocal
from app.events import emit_document_event
from app.services.cleanup import enqueue_object_cleanup, mark_cleanup_done
from app.storage import delete_object_safe, is_object_not_found, s3_internal, stream_object_info

_MAX_ZIP_ENTRIES = 1000
_MAX_ZIP_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_MAX_ZIP_RATIO = 100.0


def _inspect_zip_sync(object_key: str) -> ScanResult | None:
    obj = s3_internal.get_object(Bucket=MINIO_BUCKET, Key=object_key)
    body = obj["Body"]
    try:
        raw = body.read(MAX_UPLOAD_BYTES + 1)
    finally:
        try:
            body.close()
        except Exception:
            pass
    if len(raw) > MAX_UPLOAD_BYTES:
        return ScanResult("SCAN_FAILED", "SIZE_EXCEEDED", "Archive exceeds maximum upload size.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            infos = zf.infolist()
            if len(infos) > _MAX_ZIP_ENTRIES:
                return ScanResult("QUARANTINED", "ZIP_BOMB_DETECTED", "Archive contains too many entries.")
            total_uncomp = 0
            total_comp = 0
            for info in infos:
                name_l = info.filename.lower()
                if name_l.endswith("vbaproject.bin") or name_l.endswith(".vba"):
                    return ScanResult("QUARANTINED", "MACRO_BLOCKED", "Office macros (VBA) are not permitted.")
                total_uncomp += int(info.file_size or 0)
                total_comp += max(1, int(info.compress_size or 1))
                if total_uncomp > _MAX_ZIP_UNCOMPRESSED_BYTES:
                    return ScanResult("QUARANTINED", "ZIP_BOMB_DETECTED", "Archive uncompressed size exceeds limit.")
            if total_comp > 0 and (total_uncomp / total_comp) > _MAX_ZIP_RATIO:
                return ScanResult("QUARANTINED", "ZIP_BOMB_DETECTED", "Archive compression ratio exceeds safe limit.")
    except zipfile.BadZipFile:
        return ScanResult("INVALID_FILE_TYPE", "INVALID_FILE_TYPE", "Corrupted or invalid ZIP/OOXML archive.")
    return None

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScanResult:
    status: str  # CLEAN | INVALID_FILE_TYPE | QUARANTINED | SCAN_FAILED
    reason_code: str | None = None
    detail: str | None = None


def matches_magic_bytes(validator_kind: str, sample: bytes) -> bool:
    """Validate uploaded object header bytes using the DB-configured validator_kind."""
    if not sample:
        return False
    vk = validator_kind.upper()
    if vk == "PDF":
        return sample.startswith(b"%PDF-")
    if vk == "PNG":
        return sample.startswith(b"\x89PNG\r\n\x1a\n")
    if vk == "JPEG":
        return sample.startswith(b"\xff\xd8\xff")
    if vk == "ZIP":
        return sample.startswith(b"PK\x03\x04") or sample.startswith(b"PK\x05\x06")
    if vk == "OLE2":
        return sample.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    if vk == "RTF":
        return sample.startswith(b"{\\rtf")
    if vk == "TEXT":
        if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
            return True
        if b"\x00" in sample:
            return False
        try:
            codecs.getincrementaldecoder("utf-8")().decode(sample, final=False)
            return True
        except UnicodeDecodeError:
            return False
    return False


def assert_document_clean(row: Any, *, action: str = "access") -> None:
    """Raise an accurate HTTP error if a document is invalid, quarantined, or not yet clean."""
    scan_status = row["scan_status"]
    qreason = row.get("quarantine_reason")
    if scan_status == "INVALID_FILE_TYPE" or qreason == "MIME_MISMATCH":
        raise ProblemError(
            415,
            "ERR_INVALID_FILE_TYPE",
            "Invalid file type",
            row.get("rejection_reason")
            or f"Invalid file type: '{row['file_name']}' does not match the declared format ({row['content_type']}).",
        )
    if scan_status == "QUARANTINED":
        if qreason == "MALWARE_SIGNATURE":
            detail = f"Cannot {action} file quarantined due to malware detection."
        else:
            detail = f"Cannot {action} file while quarantined pending security review."
        raise ProblemError(423, "ERR_FILE_NOT_CLEAN", "File quarantined", detail)
    if scan_status != "CLEAN":
        raise ProblemError(
            423,
            "ERR_FILE_NOT_CLEAN",
            "File unavailable",
            f"Cannot {action} file while scan status is {scan_status}.",
        )


async def inspect_uploaded_object(
    object_key: str,
    content_type: str,
    file_name: str,
    *,
    tenant_id: str,
    expected_size_bytes: int | None = None,
    expected_sha256: str | None = None,
) -> ScanResult:
    """Stream the uploaded object once to verify malware signature, integrity, and magic bytes."""
    async with tenant_session(SessionLocal, tenant_id) as ps:
        fmt_row = (
            await ps.execute(
                text(
                    "SELECT label, validator_kind FROM allowed_file_formats "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND mime_type = :mt"
                ),
                {"tid": tenant_id, "mt": content_type},
            )
        ).mappings().first()

    max_allowed = min(int(expected_size_bytes), MAX_UPLOAD_BYTES) if expected_size_bytes is not None else MAX_UPLOAD_BYTES
    info = await stream_object_info(object_key, max_bytes=max_allowed)
    if info.size_exceeded:
        return ScanResult(
            status="SCAN_FAILED",
            reason_code="SIZE_EXCEEDED",
            detail=f"Uploaded object exceeds allowed size ({max_allowed} bytes) for '{file_name}'.",
        )
    if info.contains_eicar:
        return ScanResult(
            status="QUARANTINED",
            reason_code="MALWARE_SIGNATURE",
            detail="Uploaded document failed malware check and is locked.",
        )
    if expected_size_bytes is not None and info.size_bytes != expected_size_bytes:
        return ScanResult(
            status="SCAN_FAILED",
            reason_code="SIZE_MISMATCH",
            detail=(
                f"Uploaded size ({info.size_bytes} bytes) does not match declared size "
                f"({expected_size_bytes} bytes) for '{file_name}'."
            ),
        )
    if expected_sha256 is not None and info.sha256_hex.lower() != expected_sha256.strip().lower():
        return ScanResult(
            status="SCAN_FAILED",
            reason_code="CHECKSUM_MISMATCH",
            detail=f"Uploaded SHA-256 digest does not match declared checksum for '{file_name}'.",
        )
    if not fmt_row:
        return ScanResult(
            status="INVALID_FILE_TYPE",
            reason_code="INVALID_FILE_TYPE",
            detail=f"Invalid file type: '{file_name}' uses an unsupported or disabled format ({content_type}).",
        )
    if not matches_magic_bytes(str(fmt_row["validator_kind"]), info.header_sample):
        return ScanResult(
            status="INVALID_FILE_TYPE",
            reason_code="INVALID_FILE_TYPE",
            detail=f"Invalid file type: '{file_name}' does not match the declared {fmt_row['label']} ({content_type}) format.",
        )
    if str(fmt_row["validator_kind"]).upper() == "ZIP":
        zip_issue = await asyncio.to_thread(_inspect_zip_sync, object_key)
        if zip_issue is not None:
            return zip_issue
    return ScanResult(status="CLEAN")


async def run_prescan_or_raise(
    doc: Any,
    *,
    actor_user_id: str | None,
    correlation_id: str,
    source_channel: str,
    tenant_id: str,
) -> None:
    """Synchronously verify object presence, integrity, and magic bytes before async AV scanning.

    Leaves malware (QUARANTINED) for the async quarantine-first pipeline so /complete returns 200.
    """
    try:
        result = await inspect_uploaded_object(
            doc["object_key"],
            doc["content_type"],
            doc["file_name"],
            tenant_id=tenant_id,
            expected_size_bytes=int(doc["size_bytes"]),
            expected_sha256=str(doc["sha256_hex"]),
        )
    except Exception as exc:
        if is_object_not_found(exc):
            raise ProblemError(
                409,
                "ERR_OBJECT_NOT_UPLOADED",
                "Object not uploaded",
                f"File '{doc['file_name']}' was not found in storage; upload via the presigned URL before completing.",
            ) from exc
        logger.exception("Pre-scan inspection failed for document %s; failing closed", doc["id"])
        raise ProblemError(
            503,
            "ERR_PRESCAN_UNAVAILABLE",
            "Upload verification unavailable",
            "Unable to inspect the uploaded file right now; please retry.",
        ) from exc

    if result.status in ("INVALID_FILE_TYPE", "SCAN_FAILED"):
        deleted_now = await delete_object_safe(doc["object_key"])
        event_type = (
            "document.file.invalid_type.v1"
            if result.status == "INVALID_FILE_TYPE"
            else "document.file.scan_completed.v1"
        )
        data: dict[str, Any] = {
            "documentId": str(doc["id"]),
            "requestId": str(doc["request_id"]),
            "scanStatus": result.status,
            "reason": result.reason_code,
            "detail": result.detail,
            "sourceChannel": source_channel,
        }
        async with tenant_session(SessionLocal, tenant_id) as session:
            if not deleted_now:
                await enqueue_object_cleanup(
                    session, tenant_id=tenant_id, object_key=doc["object_key"], reason=result.status
                )
            await session.execute(
                text(
                    """
                    UPDATE documents
                    SET scan_status = :st, quarantine_reason = :qr, rejection_reason = :rr
                    WHERE id = :id AND tenant_id = CAST(:tid AS UUID)
                    """
                ),
                {"id": doc["id"], "tid": tenant_id, "st": result.status, "qr": result.reason_code, "rr": result.detail},
            )
            await emit_document_event(
                session,
                event_type=event_type,
                aggregate_type="document",
                aggregate_id=str(doc["id"]),
                subject=f"request/{doc['request_id']}",
                actor_user_id=actor_user_id,
                correlation_id=correlation_id,
                tenant_id=tenant_id,
                aggregate_version=int(doc["version_number"]),
                data=data,
            )
            await session.commit()

        if result.status == "INVALID_FILE_TYPE":
            raise ProblemError(415, "ERR_INVALID_FILE_TYPE", "Invalid file type", result.detail or "Invalid file type.")
        code = (
            "ERR_SIZE_MISMATCH"
            if result.reason_code in ("SIZE_MISMATCH", "SIZE_EXCEEDED")
            else "ERR_CHECKSUM_MISMATCH"
        )
        raise ProblemError(422, code, "Upload integrity check failed", result.detail or "Integrity check failed.")


async def run_av_scan_async(
    document_id: str,
    object_key: str,
    content_type: str,
    file_name: str,
    request_id: str,
    corr_id: str,
    actor_id: str | None,
    version_number: int = 1,
    expected_size_bytes: int | None = None,
    expected_sha256: str | None = None,
    *,
    tenant_id: str,
) -> None:
    """Async quarantine-first AV, integrity, and magic-byte scanner driven by allowed_file_formats."""
    await asyncio.sleep(AV_SCAN_DELAY_SECONDS)
    try:
        result = await inspect_uploaded_object(
            object_key,
            content_type,
            file_name,
            tenant_id=tenant_id,
            expected_size_bytes=expected_size_bytes,
            expected_sha256=expected_sha256,
        )
        if result.status == "INVALID_FILE_TYPE":
            logger.warning("Invalid file type for document %s (%s): %s", document_id, object_key, result.detail)
    except Exception:
        logger.exception("AV scan failed for document %s (%s); marking SCAN_FAILED", document_id, object_key)
        result = ScanResult(status="SCAN_FAILED")

    async with tenant_session(SessionLocal, tenant_id) as session:
        await session.execute(
            text(
                """
                UPDATE documents
                SET scan_status = :st,
                    quarantine_reason = :qr,
                    rejection_reason = COALESCE(CAST(:rr AS TEXT), rejection_reason)
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID)
                """
            ),
            {"id": document_id, "tid": tenant_id, "st": result.status, "qr": result.reason_code, "rr": result.detail},
        )
        if result.status == "QUARANTINED":
            evt_type = "document.file.quarantined.v1"
        elif result.status == "INVALID_FILE_TYPE":
            evt_type = "document.file.invalid_type.v1"
        else:
            evt_type = "document.file.scan_completed.v1"
        evt_data: dict[str, Any] = {
            "documentId": document_id,
            "requestId": request_id,
            "scanStatus": result.status,
        }
        if result.reason_code:
            evt_data["reason"] = result.reason_code
        if result.detail:
            evt_data["detail"] = result.detail
        await emit_document_event(
            session,
            event_type=evt_type,
            aggregate_type="document",
            aggregate_id=document_id,
            subject=f"request/{request_id}",
            actor_user_id=actor_id,
            correlation_id=corr_id,
            tenant_id=tenant_id,
            aggregate_version=version_number,
            data=evt_data,
        )
        await session.commit()

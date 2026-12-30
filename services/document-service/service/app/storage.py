"""Object storage (S3/MinIO) adapter for document-service."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from dataclasses import dataclass

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import (
    DOWNLOAD_URL_TTL_SECONDS,
    EICAR_MARKER,
    MAGIC_HEADER_SAMPLE_BYTES,
    MAX_UPLOAD_BYTES,
    MINIO_ACCESS_KEY,
    MINIO_BUCKET,
    MINIO_ENDPOINT,
    MINIO_PUBLIC_ENDPOINT,
    MINIO_SECRET_KEY,
    STREAM_CHUNK_BYTES,
    UPLOAD_INTENT_TTL_SECONDS,
)

logger = logging.getLogger(__name__)

_INTERNAL_URL = f"http://{MINIO_ENDPOINT}" if not MINIO_ENDPOINT.startswith("http") else MINIO_ENDPOINT

s3_internal = boto3.client(
    "s3",
    endpoint_url=_INTERNAL_URL,
    aws_access_key_id=MINIO_ACCESS_KEY,
    aws_secret_access_key=MINIO_SECRET_KEY,
    region_name="us-east-1",
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
)
s3_public = boto3.client(
    "s3",
    endpoint_url=MINIO_PUBLIC_ENDPOINT,
    aws_access_key_id=MINIO_ACCESS_KEY,
    aws_secret_access_key=MINIO_SECRET_KEY,
    region_name="us-east-1",
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
)

_UNSAFE_FILENAME_RE = re.compile(r'[\x00-\x1f\x7f/\\"]+')


@dataclass(frozen=True)
class StreamedObjectInfo:
    size_bytes: int
    sha256_hex: str
    header_sample: bytes
    contains_eicar: bool
    size_exceeded: bool = False


def sanitize_file_name(raw_name: str, max_length: int = 255) -> str:
    """Strip path separators, control characters, quotes, and cap length."""
    cleaned = _UNSAFE_FILENAME_RE.sub("_", (raw_name or "").strip()).lstrip(".")
    if not cleaned:
        cleaned = "document"
    return cleaned[:max_length]


def build_object_key(
    owner_id: str,
    document_id: str,
    file_name: str,
    channel: str = "INTERNAL_UI",
    *,
    tenant_id: str = "00000000-0000-4000-9000-000000000001",
    version_number: int = 1,
) -> str:
    return f"{tenant_id}/{document_id}/v{version_number}/{file_name}"


async def ensure_bucket_exists() -> None:
    """Create the configured bucket if missing so document-service can run standalone."""
    try:
        await asyncio.to_thread(s3_internal.head_bucket, Bucket=MINIO_BUCKET)
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in ("404", "NoSuchBucket", "NotFound"):
            await asyncio.to_thread(s3_internal.create_bucket, Bucket=MINIO_BUCKET)
            logger.info("Created object storage bucket %s", MINIO_BUCKET)
        else:
            logger.warning("Bucket check for %s returned %s; continuing", MINIO_BUCKET, code)
    except Exception:
        logger.warning("Unable to verify bucket %s on startup; continuing", MINIO_BUCKET, exc_info=True)


def presign_post_upload(
    object_key: str,
    content_type: str,
    max_size_bytes: int = MAX_UPLOAD_BYTES,
    expires_in: int = UPLOAD_INTENT_TTL_SECONDS,
) -> dict[str, Any]:
    capped = max(1, min(int(max_size_bytes), MAX_UPLOAD_BYTES))
    return s3_public.generate_presigned_post(
        Bucket=MINIO_BUCKET,
        Key=object_key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, capped],
        ],
        ExpiresIn=expires_in,
    )


def presign_put_url(object_key: str, content_type: str, expires_in: int = UPLOAD_INTENT_TTL_SECONDS) -> str:
    return s3_public.generate_presigned_url(
        "put_object",
        Params={"Bucket": MINIO_BUCKET, "Key": object_key, "ContentType": content_type},
        ExpiresIn=expires_in,
    )


def presign_get_url(object_key: str, file_name: str, expires_in: int = DOWNLOAD_URL_TTL_SECONDS) -> str:
    safe_disp_name = sanitize_file_name(file_name)
    return s3_public.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": MINIO_BUCKET,
            "Key": object_key,
            "ResponseContentDisposition": f'attachment; filename="{safe_disp_name}"',
            "ResponseContentType": "application/octet-stream",
        },
        ExpiresIn=expires_in,
    )


def _stream_object_sync(object_key: str, max_bytes: int = MAX_UPLOAD_BYTES) -> StreamedObjectInfo:
    obj = s3_internal.get_object(Bucket=MINIO_BUCKET, Key=object_key)
    content_len = int(obj.get("ContentLength") or 0)
    body = obj["Body"]
    if content_len > max_bytes:
        try:
            body.close()
        except Exception:
            pass
        return StreamedObjectInfo(
            size_bytes=content_len,
            sha256_hex="",
            header_sample=b"",
            contains_eicar=False,
            size_exceeded=True,
        )

    digest = hashlib.sha256()
    header = bytearray()
    total = 0
    overlap = b""
    found_eicar = False
    marker_len = len(EICAR_MARKER)

    try:
        while True:
            chunk = body.read(STREAM_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                return StreamedObjectInfo(
                    size_bytes=total,
                    sha256_hex="",
                    header_sample=bytes(header),
                    contains_eicar=found_eicar,
                    size_exceeded=True,
                )
            digest.update(chunk)
            if len(header) < MAGIC_HEADER_SAMPLE_BYTES:
                need = MAGIC_HEADER_SAMPLE_BYTES - len(header)
                header.extend(chunk[:need])
            if not found_eicar:
                window = overlap + chunk
                if EICAR_MARKER in window:
                    found_eicar = True
                overlap = window[-marker_len:] if len(window) >= marker_len else window
    finally:
        try:
            body.close()
        except Exception:
            pass

    return StreamedObjectInfo(
        size_bytes=total,
        sha256_hex=digest.hexdigest(),
        header_sample=bytes(header),
        contains_eicar=found_eicar,
        size_exceeded=False,
    )


def is_object_not_found(exc: Exception) -> bool:
    if not isinstance(exc, ClientError):
        return False
    code = str(exc.response.get("Error", {}).get("Code", ""))
    return code in ("404", "NoSuchKey", "NotFound")


async def stream_object_info(object_key: str, max_bytes: int = MAX_UPLOAD_BYTES) -> StreamedObjectInfo:
    return await asyncio.to_thread(_stream_object_sync, object_key, max_bytes)


async def delete_object_strict(object_key: str) -> None:
    await asyncio.to_thread(s3_internal.delete_object, Bucket=MINIO_BUCKET, Key=object_key)


async def delete_object_safe(object_key: str) -> bool:
    try:
        await delete_object_strict(object_key)
        return True
    except Exception:
        logger.warning("Failed deleting object %s", object_key, exc_info=True)
        return False

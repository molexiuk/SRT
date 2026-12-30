"""Environment configuration and domain constants for document-service."""

from __future__ import annotations

import os
import re

SERVICE_NAME = "document-service"
SERVICE_TITLE = "SRT Document Service"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_document:dev_document_pw@postgres-document:5432/document_db"
)
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_PUBLIC_ENDPOINT = os.getenv("MINIO_PUBLIC_ENDPOINT", "http://localhost:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin_dev_secret")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "srt-documents")
PUBLIC_APP_BASE_URL = os.getenv("PUBLIC_APP_BASE_URL", "http://localhost:8088").rstrip("/")

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", "52428800"))  # 50 MiB
UPLOAD_INTENT_TTL_SECONDS = int(os.getenv("UPLOAD_INTENT_TTL_SECONDS", "300"))
DOWNLOAD_URL_TTL_SECONDS = int(os.getenv("DOWNLOAD_URL_TTL_SECONDS", "60"))
DEFAULT_RETENTION_DAYS = int(os.getenv("DEFAULT_RETENTION_DAYS", "2555"))
DEFAULT_SENSITIVITY_TIER = os.getenv("DEFAULT_SENSITIVITY_TIER", "PUBLIC_INTERNAL")
AV_SCAN_DELAY_SECONDS = float(os.getenv("AV_SCAN_DELAY_SECONDS", "0.8"))
MAGIC_HEADER_SAMPLE_BYTES = 8192
STREAM_CHUNK_BYTES = 65536

VALID_VALIDATOR_KINDS = frozenset({"PDF", "PNG", "JPEG", "ZIP", "OLE2", "RTF", "TEXT"})
VALID_SENSITIVITIES = frozenset({"PUBLIC_INTERNAL", "CONFIDENTIAL", "RESTRICTED_MNPI", "PII_SENSITIVE"})
SENSITIVITY_RANK: dict[str, int] = {
    "PUBLIC_INTERNAL": 0,
    "CONFIDENTIAL": 1,
    "PII_SENSITIVE": 2,
    "RESTRICTED_MNPI": 3,
}
PUBLIC_UPLOAD_PENDING_INTENT_FACTOR = 2
VALID_COMPLETABLE_SCAN_STATUSES = frozenset({"UPLOAD_INTENT", "SCAN_FAILED"})
DOC_TYPE_CODE_RE = re.compile(r"^[A-Z0-9_]{2,64}$")
EICAR_MARKER = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
SYSTEM_ACTOR_ID = "00000000-0000-4000-0000-000000000000"
RMQ_SCOPE_QUEUE = "q.document.scope-events.v1"
RMQ_SCOPE_BINDING_KEYS = [
    "request.case.created.v1",
    "request.case.updated.v1",
    "request.case.reassigned.v1",
    "request.case.status_changed.v1",
]

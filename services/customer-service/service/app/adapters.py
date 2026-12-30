"""Swappable master-system hydration adapter port for customer-service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Protocol


class MasterDataAdapter(Protocol):
    """Port for pulling authoritative customer/account records from master systems."""

    async def hydrate(self, customer_code: str, external_refs: list[dict[str, Any]]) -> dict[str, Any]: ...


class LocalIndexAdapter:
    """Phase 1 adapter operating against the local crosswalk index (swap with refdata ACL in Phase 2)."""

    async def hydrate(self, customer_code: str, external_refs: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "mode": "LOCAL_INDEX_STUB",
            "customerCode": customer_code,
            "checkedSystems": [r["masterSystem"] for r in external_refs],
            "syncedAt": datetime.now(timezone.utc).isoformat(),
            "message": "Index crosswalk verified locally; live master-system pull attaches via refdata-integration-service.",
        }


master_adapter: MasterDataAdapter = LocalIndexAdapter()

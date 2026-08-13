from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import SyncOutbox

logger = logging.getLogger(__name__)

SHEET_COLUMNS: dict[str, list[str]] = {
    "order": ["public_id", "status", "city", "area", "category", "client_id", "created_at"],
    "order_status": ["public_id", "status", "updated_at"],
    "provider": ["provider_id", "name", "status", "categories", "created_at"],
    "provider_status": ["provider_id", "status", "updated_at"],
    "offer": ["offer_id", "order_id", "provider_id", "price_type", "amount_cents", "status"],
    "commission": ["provider_id", "order_id", "charge_cents", "debt_cents", "created_at"],
    "parking": [
        "public_id",
        "status",
        "plate_number",
        "hours",
        "official_cost_cents",
        "service_fee_cents",
        "total_cents",
        "payment_method",
        "created_at",
    ],
    "parking_status": [
        "public_id",
        "status",
        "official_cost_cents",
        "service_fee_cents",
        "total_cents",
        "payment_method",
        "expires_at",
        "updated_at",
    ],
    "tow_check": ["public_id", "status", "city", "plate_number", "created_at"],
    "tow_check_status": ["public_id", "status", "checked_at", "updated_at"],
}

SHEET_TABS = {
    "order": "Orders",
    "order_status": "Events",
    "provider": "Providers",
    "provider_status": "Events",
    "offer": "Offers",
    "commission": "Commissions",
    "parking": "Parking",
    "parking_status": "Parking",
    "tow_check": "TowChecks",
    "tow_check_status": "TowChecks",
}


class GoogleSheetsSync:
    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self._service: Any | None = None

    @property
    def enabled(self) -> bool:
        path = self.settings.google_service_account_file
        return bool(self.settings.google_sheet_id and path is not None and path.exists())

    def _build_service(self) -> Any:
        if self._service is None:
            credentials = Credentials.from_service_account_file(
                str(self.settings.google_service_account_file),
                scopes=["https://www.googleapis.com/auth/spreadsheets"],
            )
            self._service = build("sheets", "v4", credentials=credentials, cache_discovery=False)
        return self._service

    async def run_forever(self, interval_seconds: int = 30) -> None:
        while True:
            try:
                if self.enabled:
                    await self.flush_batch()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Google Sheets synchronization failed")
            await asyncio.sleep(interval_seconds)

    async def flush_batch(self, limit: int = 50) -> None:
        async with self.session_factory() as session:
            rows = list(
                await session.scalars(
                    select(SyncOutbox)
                    .where(SyncOutbox.processed_at.is_(None), SyncOutbox.attempts < 10)
                    .order_by(SyncOutbox.id)
                    .limit(limit)
                )
            )
            for row in rows:
                try:
                    await asyncio.to_thread(self._append, row.event_type, row.payload)
                    row.processed_at = datetime.now(UTC)
                    row.last_error = None
                except Exception as error:
                    row.attempts += 1
                    row.last_error = str(error)[:1000]
                    logger.warning("Sheet event %s failed: %s", row.id, error)
            await session.commit()

    def _append(self, event_type: str, payload: dict[str, Any]) -> None:
        columns = SHEET_COLUMNS.get(event_type)
        tab = SHEET_TABS.get(event_type)
        if not columns or not tab:
            return
        values = [payload.get(column) for column in columns]
        for index, value in enumerate(values):
            if isinstance(value, (dict, list)):
                values[index] = ", ".join(value) if isinstance(value, list) else str(value)
        service = self._build_service()
        (
            service.spreadsheets()
            .values()
            .append(
                spreadsheetId=self.settings.google_sheet_id,
                range=f"{tab}!A:Z",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [values]},
            )
            .execute()
        )

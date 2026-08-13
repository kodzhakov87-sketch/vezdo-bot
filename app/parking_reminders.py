from __future__ import annotations

import asyncio
import logging
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.domain import ParkingStatus
from app.handlers.utils import notify_user
from app.i18n import tr
from app.keyboards import parking_active_keyboard
from app.models import ParkingRequest, User
from app.services import now_utc, queue_parking_status

logger = logging.getLogger(__name__)


def _aware_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class ParkingReminderService:
    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        bot: Bot,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.bot = bot

    async def run_forever(self, interval_seconds: int = 30) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Parking reminder processing failed")
            await asyncio.sleep(interval_seconds)

    async def tick(self) -> None:
        now = now_utc()
        horizon = now + timedelta(minutes=self.settings.parking_reminder_minutes)
        async with self.session_factory() as session:
            active = list(
                await session.scalars(
                    select(ParkingRequest).where(
                        ParkingRequest.status == ParkingStatus.ACTIVE.value,
                        ParkingRequest.expires_at.is_not(None),
                    )
                )
            )
            for request in active:
                expires_at = _aware_utc(request.expires_at)
                if expires_at <= now:
                    request.status = ParkingStatus.EXPIRED.value
                    await queue_parking_status(session, request)
                    continue
                if request.reminder_sent_at is not None or expires_at > horizon:
                    continue
                client = await session.get(User, request.client_id)
                if client is None:
                    continue
                expires_local = expires_at.astimezone(ZoneInfo(self.settings.timezone)).strftime(
                    "%H:%M"
                )
                sent = await notify_user(
                    self.bot,
                    client.telegram_id,
                    tr(
                        client.language,
                        "parking_reminder",
                        public_id=request.public_id,
                        expires=expires_local,
                    ),
                    parking_active_keyboard(request.id, client.language),
                )
                if sent:
                    request.reminder_sent_at = now
            await session.commit()

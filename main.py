from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import MenuButtonWebApp, WebAppInfo

from app.config import Settings
from app.database import (
    DatabaseSessionMiddleware,
    build_engine,
    build_session_factory,
    initialize_database,
)
from app.handlers import build_root_router
from app.parking_reminders import ParkingReminderService
from app.sheets import GoogleSheetsSync
from app.storage import SqliteFsmStorage


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings()
    settings.ensure_directories()

    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    await initialize_database(engine, session_factory)

    storage = SqliteFsmStorage(session_factory)
    dispatcher = Dispatcher(
        storage=storage,
        events_isolation=SimpleEventIsolation(),
    )
    dispatcher.update.outer_middleware(DatabaseSessionMiddleware(session_factory))
    dispatcher.include_router(build_root_router())

    bot = Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    sheet_sync = GoogleSheetsSync(settings, session_factory)
    sync_task = asyncio.create_task(sheet_sync.run_forever(), name="google-sheets-sync")
    parking_reminders = ParkingReminderService(settings, session_factory, bot)
    parking_task = asyncio.create_task(
        parking_reminders.run_forever(), name="parking-reminders"
    )
    try:
        if settings.estate_public_url:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="VEZDO · Real estate", web_app=WebAppInfo(url=settings.estate_public_url)
                )
            )
        await bot.delete_webhook(drop_pending_updates=False)
        await dispatcher.start_polling(
            bot,
            settings=settings,
            allowed_updates=dispatcher.resolve_used_update_types(),
        )
    finally:
        sync_task.cancel()
        parking_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sync_task
        with contextlib.suppress(asyncio.CancelledError):
            await parking_task
        await dispatcher.storage.close()
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

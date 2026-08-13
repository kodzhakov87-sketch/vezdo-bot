from pathlib import Path

from app.config import Settings
from app.database import build_engine, build_session_factory, initialize_database
from app.domain import TowCheckStatus
from app.keyboards import admin_tow_check_keyboard, main_keyboard
from app.models import SchemaMigration, TowCheckRequest, User
from app.presenters import tow_check_found_card
from app.services import create_tow_check_request
from app.sheets import SHEET_COLUMNS


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_tow_check_keyboards_and_private_sheet_columns() -> None:
    assert "menu:tow_check" in _callbacks(main_keyboard("ru"))
    callbacks = _callbacks(admin_tow_check_keyboard(42))
    assert callbacks == {
        "adm_tow_found:42",
        "adm_tow_not_found:42",
        "adm_tow_clarify:42",
        "adm_tow_cancel:42",
    }
    assert SHEET_COLUMNS["tow_check"] == [
        "public_id",
        "status",
        "city",
        "plate_number",
        "created_at",
    ]
    assert "last_seen_location" not in SHEET_COLUMNS["tow_check"]


async def test_create_and_complete_free_tow_check(tmp_path: Path) -> None:
    settings = Settings(
        bot_token="123456:TEST_TOKEN",
        database_path=tmp_path / "tow-check.db",
    )
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    await initialize_database(engine, factory)
    try:
        async with factory() as session:
            assert await session.get(SchemaMigration, 4) is not None
            client = User(telegram_id=202, language="en")
            session.add(client)
            await session.commit()
            request = await create_tow_check_request(
                session,
                client,
                {
                    "plate_number": "de-ab 1234",
                    "vehicle_description": "white Renault Clio",
                    "last_seen_location": "Mediteranska, near TQ Plaza",
                    "last_seen_at_text": "today around 14:30",
                },
            )
            assert request.public_id == "EV-000001"
            assert request.status == TowCheckStatus.PENDING.value
            assert request.plate_number == "DEAB1234"
            assert await session.get(TowCheckRequest, request.id) is not None

            request.status = TowCheckStatus.CONFIRMED_TOWED.value
            request.result_location = "Confirmed vehicle release point"
            request.result_phone = "+382 00 000 000"
            request.result_instructions = "Call before travelling"
            card = tow_check_found_card(request, "en")
            assert "Official towing confirmed" in card
            assert "Confirmed vehicle release point" in card
            assert "does not collect vehicle-release payments" in card
    finally:
        await engine.dispose()

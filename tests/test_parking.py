from datetime import UTC
from pathlib import Path

from app.config import Settings
from app.database import build_engine, build_session_factory, initialize_database
from app.domain import ParkingStatus, calculate_parking_total
from app.keyboards import main_keyboard, parking_active_keyboard, parking_self_pay_keyboard
from app.models import ParkingRequest, SchemaMigration, User
from app.services import (
    create_parking_request,
    mask_parking_plate,
    normalize_parking_plate,
    parse_parking_expiry,
    quote_parking_request,
)


def _callbacks(keyboard) -> set[str]:
    return {
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    }


def test_parking_plate_money_expiry_and_keyboards() -> None:
    assert normalize_parking_plate("bd-ab 123") == "BDAB123"
    assert mask_parking_plate("BDAB123") == "***B123"
    assert calculate_parking_total(300, 150) == 450
    expiry = parse_parking_expiry("2026-08-11 15:40", "Europe/Podgorica")
    assert expiry.tzinfo == UTC
    assert "menu:parking" in _callbacks(main_keyboard("ru"))
    assert "parking_extend:42" in _callbacks(parking_active_keyboard(42, "en"))
    links = parking_self_pay_keyboard(
        "ru",
        android_url="https://example.com/android",
        ios_url="https://example.com/ios",
    )
    urls = {button.url for row in links.inline_keyboard for button in row if button.url}
    assert urls == {"https://example.com/android", "https://example.com/ios"}


async def test_parking_pilot_quote_and_paid_extension(tmp_path: Path) -> None:
    settings = Settings(
        bot_token="123456:TEST_TOKEN",
        database_path=tmp_path / "parking.db",
        parking_paid_enabled=False,
        parking_service_fee_cents=150,
        parking_extension_fee_cents=50,
    )
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    await initialize_database(engine, factory)
    try:
        async with factory() as session:
            assert await session.get(SchemaMigration, 4) is not None
            client = User(telegram_id=101, language="ru")
            session.add(client)
            await session.commit()
            request = await create_parking_request(
                session,
                client,
                {
                    "sign_photo_file_id": "photo-1",
                    "plate_number": "bd ab 123",
                    "hours": 2,
                },
                settings,
            )
            assert request.public_id == "PK-000001"
            assert request.status == ParkingStatus.AWAITING_QUOTE.value
            assert request.service_fee_cents == 0
            await quote_parking_request(session, request, 300, admin_telegram_id=999)
            assert request.status == ParkingStatus.QUOTED.value
            assert request.total_cents == 300

            paid_settings = settings.model_copy(update={"parking_paid_enabled": True})
            extension = await create_parking_request(
                session,
                client,
                {
                    "parent_request_id": request.id,
                    "sign_photo_file_id": request.sign_photo_file_id,
                    "plate_number": request.plate_number,
                    "hours": 1,
                },
                paid_settings,
            )
            assert extension.service_fee_cents == 50
            assert await session.get(ParkingRequest, extension.id) is not None
    finally:
        await engine.dispose()

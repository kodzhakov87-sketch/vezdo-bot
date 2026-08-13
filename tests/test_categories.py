from pathlib import Path

from app.config import Settings
from app.database import build_engine, build_session_factory, category_names, initialize_database
from app.domain import NO_MATERIAL_CATEGORIES, SEPARATE_PURCHASE_CATEGORIES
from app.keyboards import (
    area_keyboard,
    gift_payment_keyboard,
    gift_purchase_keyboard,
    offer_price_keyboard,
)
from app.models import ServiceCategory


async def test_catalog_contains_new_services_and_is_idempotent(tmp_path: Path) -> None:
    settings = Settings(
        bot_token="123456:TEST_TOKEN",
        database_path=tmp_path / "catalog.db",
    )
    engine = build_engine(settings)
    factory = build_session_factory(engine)
    try:
        await initialize_database(engine, factory)
        async with factory() as session:
            transport = await session.get(ServiceCategory, "passenger_transport")
            transport.names = {"ru": "Старое название"}
            await session.commit()
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                "ALTER TABLE providers DROP COLUMN transport_documents_verified_at"
            )
            await connection.exec_driver_sql(
                "ALTER TABLE providers DROP COLUMN transport_documents_verified_by"
            )
        await initialize_database(engine, factory)
        async with factory() as session:
            names = await category_names(session, "ru")
            assert "passenger_transport" in names
            assert "housing_help" in names
            assert names["flowers_gifts"].startswith("💐")
            assert "Техника" in names["technology"]
            assert names["passenger_transport"].startswith("🚗")
            assert names["housing_help"].startswith("🏠")
        async with engine.begin() as connection:
            columns = await connection.exec_driver_sql("PRAGMA table_info(providers)")
            column_names = {row[1] for row in columns}
            assert "transport_documents_verified_at" in column_names
            assert "transport_documents_verified_by" in column_names
        assert "passenger_transport" in NO_MATERIAL_CATEGORIES
        assert "housing_help" in NO_MATERIAL_CATEGORIES
        assert "consultation" in NO_MATERIAL_CATEGORIES
        assert "flowers_gifts" in SEPARATE_PURCHASE_CATEGORIES
    finally:
        await engine.dispose()


def test_consultation_has_online_format_and_own_price_type() -> None:
    area_callbacks = {
        button.callback_data
        for row in area_keyboard("ru", online=True).inline_keyboard
        for button in row
    }
    price_callbacks = {
        button.callback_data
        for row in offer_price_keyboard("ru", consultation=True).inline_keyboard
        for button in row
    }
    assert "client_area:Online" in area_callbacks
    transport_callbacks = {
        button.callback_data
        for row in area_keyboard("ru", transport=True).inline_keyboard
        for button in row
    }
    assert "client_area:Tivat Airport" in transport_callbacks
    assert "offer_price:per_session" in price_callbacks
    assert "offer_price:hourly" in price_callbacks


def test_flowers_are_prepaid_and_goods_are_separate_from_service() -> None:
    purchase_callbacks = {
        button.callback_data
        for row in gift_purchase_keyboard("ru").inline_keyboard
        for button in row
    }
    payment_callbacks = {
        button.callback_data
        for row in gift_payment_keyboard("ru").inline_keyboard
        for button in row
    }
    price_callbacks = {
        button.callback_data
        for row in offer_price_keyboard("ru", gift=True).inline_keyboard
        for button in row
    }
    assert "client_materials:gift_buy_deliver" in purchase_callbacks
    assert "client_materials:gift_collect_deliver" in purchase_callbacks
    assert "client_payment:transfer" in payment_callbacks
    assert "client_payment:crypto" in payment_callbacks
    assert "client_payment:cash" not in payment_callbacks
    assert price_callbacks == {"offer_price:fixed"}

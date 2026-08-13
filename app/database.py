from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from sqlalchemy import event, inspect, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings
from app.models import Base, SchemaMigration, ServiceCategory

DEFAULT_CATEGORIES = [
    (
        "passenger_transport",
        10,
        {"ru": "🚗 Трансфер и поездки", "me": "🚗 Transfer i prevoz", "en": "🚗 Transfers & rides"},
    ),
    (
        "housing_help",
        20,
        {"ru": "🏠 Помощь с жильём", "me": "🏠 Pomoć oko smještaja", "en": "🏠 Housing help"},
    ),
    (
        "flowers_gifts",
        30,
        {
            "ru": "💐 Цветы и сюрпризы",
            "me": "💐 Cvijeće i iznenađenja",
            "en": "💐 Flowers & surprises",
        },
    ),
    (
        "consultation",
        40,
        {
            "ru": "💬 Консультация специалиста",
            "me": "💬 Konsultacija stručnjaka",
            "en": "💬 Specialist consultation",
        },
    ),
    (
        "minor_repair",
        50,
        {"ru": "🔧 Мелкий ремонт", "me": "🔧 Sitne popravke", "en": "🔧 Minor repairs"},
    ),
    (
        "technology",
        60,
        {
            "ru": "💻 Техника и транспорт",
            "me": "💻 Tehnika i prevozna sredstva",
            "en": "💻 Devices & personal transport",
        },
    ),
    (
        "furniture",
        70,
        {
            "ru": "🪑 Мебель и установка",
            "me": "🪑 Namještaj i montaža",
            "en": "🪑 Furniture & installation",
        },
    ),
    (
        "moving",
        80,
        {"ru": "📦 Переезд и груз", "me": "📦 Selidba i teret", "en": "📦 Moving & cargo"},
    ),
    ("cleaning", 90, {"ru": "🧹 Уборка", "me": "🧹 Čišćenje", "en": "🧹 Cleaning"}),
    (
        "errands",
        100,
        {
            "ru": "🛒 Доставка и поручения",
            "me": "🛒 Dostava i obaveze",
            "en": "🛒 Delivery & errands",
        },
    ),
    (
        "garden",
        110,
        {"ru": "🌿 Дом и участок", "me": "🌿 Dom i dvorište", "en": "🌿 Home & garden"},
    ),
    (
        "inspection",
        120,
        {"ru": "📸 Фото и проверка", "me": "📸 Foto i provjera", "en": "📸 Photo & property check"},
    ),
    (
        "unknown",
        130,
        {"ru": "❓ Не знаю категорию", "me": "❓ Ne znam kategoriju", "en": "❓ Not sure"},
    ),
    (
        "other",
        140,
        {
            "ru": "🧑‍🔧 Другой специалист",
            "me": "🧑‍🔧 Drugi stručnjak",
            "en": "🧑‍🔧 Other specialist",
        },
    ),
]


def build_engine(settings: Settings) -> AsyncEngine:
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)

    @event.listens_for(engine.sync_engine, "connect")
    def configure_sqlite(dbapi_connection: Any, _: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    return engine


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def initialize_database(
    engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        provider_columns = await connection.run_sync(
            lambda sync_connection: {
                column["name"] for column in inspect(sync_connection).get_columns("providers")
            }
        )
        if "transport_documents_verified_at" not in provider_columns:
            await connection.exec_driver_sql(
                "ALTER TABLE providers ADD COLUMN transport_documents_verified_at DATETIME"
            )
        if "transport_documents_verified_by" not in provider_columns:
            await connection.exec_driver_sql(
                "ALTER TABLE providers ADD COLUMN transport_documents_verified_by BIGINT"
            )

    async with session_factory() as session:
        migration = await session.get(SchemaMigration, 1)
        if migration is None:
            session.add(SchemaMigration(version=1))
        migration_2 = await session.get(SchemaMigration, 2)
        if migration_2 is None:
            session.add(SchemaMigration(version=2))
        migration_3 = await session.get(SchemaMigration, 3)
        if migration_3 is None:
            session.add(SchemaMigration(version=3))
        migration_4 = await session.get(SchemaMigration, 4)
        if migration_4 is None:
            session.add(SchemaMigration(version=4))
        for code, sort_order, names in DEFAULT_CATEGORIES:
            category = await session.get(ServiceCategory, code)
            if category is None:
                session.add(
                    ServiceCategory(code=code, sort_order=sort_order, names=names, enabled=True)
                )
            else:
                category.sort_order = sort_order
                category.names = names
                category.enabled = True
        await session.commit()


class DatabaseSessionMiddleware(BaseMiddleware):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: dict[str, Any],
    ) -> Any:
        async with self.session_factory() as session:
            data["session"] = session
            try:
                return await handler(event, data)
            except Exception:
                await session.rollback()
                raise


async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


async def category_names(session: AsyncSession, language: str) -> dict[str, str]:
    result = await session.scalars(
        select(ServiceCategory)
        .where(ServiceCategory.enabled.is_(True))
        .order_by(ServiceCategory.sort_order)
    )
    return {
        category.code: category.names.get(language, category.names.get("ru", category.code))
        for category in result
    }

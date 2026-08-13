from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from aiogram.exceptions import DataNotDictLikeError
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import FsmRecord


class SqliteFsmStorage(BaseStorage):
    """Persistent aiogram FSM storage backed by the main SQLite database."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._lock = asyncio.Lock()

    @staticmethod
    def _key(key: StorageKey) -> str:
        parts = [
            key.bot_id,
            key.chat_id,
            key.user_id,
            getattr(key, "thread_id", None),
            getattr(key, "business_connection_id", None),
            getattr(key, "destiny", "default"),
        ]
        return ":".join("_" if part is None else str(part) for part in parts)

    @staticmethod
    def _state(value: StateType) -> str | None:
        if value is None:
            return None
        if isinstance(value, State):
            return value.state
        return str(value)

    async def close(self) -> None:
        return None

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        storage_key = self._key(key)
        async with self._lock, self.session_factory() as session:
            record = await session.get(FsmRecord, storage_key)
            if record is None:
                record = FsmRecord(storage_key=storage_key, state=self._state(state), data={})
                session.add(record)
            else:
                record.state = self._state(state)
            await session.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        async with self.session_factory() as session:
            record = await session.get(FsmRecord, self._key(key))
            return None if record is None else record.state

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        if not isinstance(data, Mapping):
            raise DataNotDictLikeError(
                f"Data must be a dict-like object, got {type(data).__name__}"
            )
        storage_key = self._key(key)
        async with self._lock, self.session_factory() as session:
            record = await session.get(FsmRecord, storage_key)
            if record is None:
                record = FsmRecord(storage_key=storage_key, state=None, data=dict(data))
                session.add(record)
            else:
                record.data = dict(data)
            await session.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        async with self.session_factory() as session:
            record = await session.get(FsmRecord, self._key(key))
            return {} if record is None else dict(record.data or {})

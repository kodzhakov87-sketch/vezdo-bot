from __future__ import annotations

import asyncio
import json
from urllib.parse import urlparse

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from app.config import Settings
from app.estate import LeadStore, admin_message

router = Router(name="estate")


def opening_keyboard(settings: Settings) -> InlineKeyboardMarkup | None:
    url = settings.estate_public_url
    if urlparse(url).scheme != "https":
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="VEZDO · Immobilien / Недвижимость / Properties", web_app=WebAppInfo(url=url))
    ]])


@router.message(Command("homes"))
async def homes(message: Message, settings: Settings) -> None:
    keyboard = opening_keyboard(settings)
    if not keyboard:
        await message.answer("Раздел недвижимости готовится к запуску. / Real estate is coming soon.")
        return
    if message.chat.type != "private":
        await message.answer("Откройте /homes в личном чате с ботом. / Open /homes in a private chat.")
        return
    await message.answer("VEZDO · Montenegro Real Estate", reply_markup=keyboard)


@router.callback_query(F.data == "menu:estate")
async def open_estate(callback: CallbackQuery, settings: Settings) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await homes(callback.message, settings)


@router.message(Command("estate_leads"))
async def recent_leads(message: Message, settings: Settings) -> None:
    if not message.from_user or message.from_user.id not in settings.admin_id_set:
        return
    store = await asyncio.to_thread(LeadStore, settings.estate_database_path)
    leads = await asyncio.to_thread(store.recent)
    if not leads:
        await message.answer("Заявок на недвижимость пока нет.")
    for lead in leads:
        for chunk in admin_message(lead["id"], json.loads(lead["payload"])):
            await message.answer(chunk)
        await message.answer(f"Статус: {lead['status']}\n/estate_status {lead['id']} contacted")


@router.message(Command("estate_status"))
async def lead_status(message: Message, settings: Settings) -> None:
    if not message.from_user or message.from_user.id not in settings.admin_id_set:
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or parts[2] not in {"new", "contacted", "closed"}:
        await message.answer("/estate_status ID new|contacted|closed")
        return
    store = await asyncio.to_thread(LeadStore, settings.estate_database_path)
    updated = await asyncio.to_thread(store.set_status, parts[1].upper(), parts[2])
    await message.answer("Статус обновлён." if updated else "Заявка не найдена.")

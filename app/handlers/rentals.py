"""Bridge the existing bot to the web rental service; no second update poller."""
import hashlib
import hmac
import json
import time
from urllib.parse import urlparse
from aiohttp import ClientSession, ClientTimeout
from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, CallbackQuery
from app.config import Settings

router=Router(name='rentals')

async def forward(settings, payload, path='/api/rentals/telegram'):
    base=getattr(settings,'estate_public_url','').rstrip('/') or 'https://vezdom.com'
    if urlparse(base).scheme!='https':raise ValueError('not_configured')
    raw=json.dumps(payload,separators=(',',':')).encode();stamp=str(int(time.time()))
    signature=hmac.new(settings.bot_token.get_secret_value().encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    async with ClientSession(timeout=ClientTimeout(total=15)) as http:
        async with http.post(base+path,data=raw,headers={'Content-Type':'application/json','X-Rental-Time':stamp,'X-Rental-Signature':signature}) as response:
            if response.status!=200:raise ValueError('action_unavailable')
            return (await response.json())['message']

@router.message(CommandStart(deep_link=True),F.text.regexp(r'^/start(?:@\w+)? rental_'))
async def rental_link(message:Message,command:CommandObject,settings:Settings):
    if message.chat.type!='private' or not message.from_user:return
    try:
        result=await forward(settings,{'action':'link','token':command.args.removeprefix('rental_'),'user':message.from_user.id})
        await message.answer(result,parse_mode=None)
    except Exception:
        await message.answer('Ссылка истекла. Создайте новую в кабинете. / Link expired. Generate a new one. / Link je istekao. Napravite novi u nalogu.')

@router.callback_query(F.data.startswith('rent:'))
async def rental_action(callback:CallbackQuery,settings:Settings):
    if not callback.from_user:return
    try:
        _,action,identifier=callback.data.split(':',2)
        result=await forward(settings,{'action':action,'id':identifier,'user':callback.from_user.id})
        await callback.answer(result,show_alert=True)
        if isinstance(callback.message,Message):await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        await callback.answer('Недоступно / Unavailable / Nedostupno',show_alert=True)


@router.message(CommandStart(deep_link=True),F.text.regexp(r'^/start(?:@\w+)? notify_'))
async def provider_notice_link(message:Message,command:CommandObject,settings:Settings):
    if message.chat.type!='private' or not message.from_user:return
    try:
        result=await forward(settings,{'token':command.args.removeprefix('notify_'),'user':message.from_user.id},'/api/workflow/notifications/telegram')
        await message.answer(result,parse_mode=None)
    except Exception:
        await message.answer('Ссылка истекла или открыта другим аккаунтом. / Link expired or opened by another account. / Link je istekao ili je otvoren sa drugog naloga.')

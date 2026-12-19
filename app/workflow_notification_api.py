"""Authenticated channel preferences and the existing bot's signed confirmation bridge."""
import hashlib
import hmac
import json
import secrets
import time

from aiohttp import web
from app.client_portal import digest
from app.site_config import LANGUAGES


def register_notification_api(app,runtime):
    queue=runtime.store.queue
    def identity(request):
        session=runtime.current(request)
        if not session or session['telegram_id'] is None:raise web.HTTPUnauthorized()
        return session,runtime.store.principal(session)

    async def preferences(request):
        session,principal=identity(request)
        with runtime.leads.connect() as db:
            prefs=queue.preferences(db,principal);channels=queue.channels(db,principal)
        return web.json_response({'preferences':{key:prefs[key] for key in ['telegram','email','address','language']},
            'channels':channels,'email_available':queue.email_available,'telegram_linkable':session['telegram_id']>0})

    async def save(request):
        value=await runtime.body(request);runtime.limit(request,'notice_preferences',30)
        _,principal=identity(request)
        if any(type(value.get(key)) is not bool for key in ['telegram','email']):raise ValueError('invalid_channels')
        language=value.get('language','ru')
        if language not in LANGUAGES:raise ValueError('invalid_language')
        address=value.get('address','')
        if not isinstance(address,str) or len(address)>180:raise ValueError('invalid_email')
        address=address.lower().strip()
        if (value['telegram'] or value['email']) and value.get('consent') is not True:raise ValueError('consent_required')
        if value['email'] and not queue.email_available:raise ValueError('email_not_configured')
        with runtime.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');channels=queue.channels(db,principal)
            if value['telegram'] and not channels['telegram']:raise ValueError('telegram_not_confirmed')
            if value['email'] and address not in channels['emails']:raise ValueError('email_not_verified')
            db.execute('INSERT INTO wf_notice_preferences VALUES(?,?,?,?,?,?) ON CONFLICT(principal) DO UPDATE SET telegram=excluded.telegram,email=excluded.email,address=excluded.address,language=excluded.language,updated_at=excluded.updated_at',
                (principal,int(value['telegram']),int(value['email']),address if address in channels['emails'] else '',language,int(time.time())))
        return web.json_response({'ok':True})

    async def link(request):
        value=await runtime.body(request);runtime.limit(request,'notice_link',10)
        session,principal=identity(request)
        if session['telegram_id']<=0:raise ValueError('telegram_identity_required')
        token=secrets.token_urlsafe(24)
        with runtime.leads.connect() as db:
            db.execute('DELETE FROM wf_notice_links WHERE principal=? OR expires_at<?',(principal,int(time.time())))
            db.execute('INSERT INTO wf_notice_links VALUES(?,?,?)',(digest(token),principal,int(time.time())+600))
        return web.json_response({'url':'https://t.me/vezdo_help_bot?start=notify_'+token})

    async def telegram(request):
        raw=await request.read()
        if len(raw)>4096:raise web.HTTPBadRequest()
        stamp=request.headers.get('X-Rental-Time','')
        if not stamp.isdigit() or abs(time.time()-int(stamp))>60:raise web.HTTPForbidden()
        expected=hmac.new(runtime.settings.bot_token.get_secret_value().encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected,request.headers.get('X-Rental-Signature','')):raise web.HTTPForbidden()
        value=json.loads(raw);user=value.get('user');token=value.get('token')
        if type(user) is not int or user<=0 or not isinstance(token,str) or len(token)>100:raise web.HTTPForbidden()
        with runtime.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT l.principal FROM wf_notice_links l JOIN wf_identities i ON i.principal=l.principal WHERE l.token_hash=? AND l.expires_at>? AND i.telegram_id=?',(digest(token),int(time.time()),user)).fetchone()
            if not row:raise ValueError('link_expired_or_wrong_identity')
            db.execute('INSERT INTO wf_notice_telegram VALUES(?,?,?) ON CONFLICT(principal) DO UPDATE SET user_id=excluded.user_id,confirmed_at=excluded.confirmed_at',(row[0],user,int(time.time())))
            db.execute('DELETE FROM wf_notice_links WHERE principal=?',(row[0],))
        return web.json_response({'message':'Telegram подтверждён. Включите уведомления в кабинете. / Telegram confirmed. Enable notifications in your account. / Telegram je potvrđen. Uključite obavještenja na nalogu.'})

    async def deliveries(request):
        runtime.actor(request)
        if request.query.get('role')!='admin':raise web.HTTPNotFound()
        with runtime.leads.connect() as db:
            rows=[dict(row) for row in db.execute('SELECT id,lead_id,principal,channel,kind,state,attempts,last_error,created_at FROM wf_delivery ORDER BY created_at DESC,id DESC LIMIT 100')]
            counts={row[0]:row[1] for row in db.execute('SELECT state,count(*) FROM wf_delivery GROUP BY state')}
        return web.json_response({'deliveries':rows,'counts':counts})

    app.router.add_get('/api/workflow/notifications/preferences',preferences)
    app.router.add_post('/api/workflow/notifications/preferences',save)
    app.router.add_post('/api/workflow/notifications/telegram-link',link)
    app.router.add_post('/api/workflow/notifications/telegram',telegram)
    app.router.add_get('/api/workflow/notifications',deliveries)

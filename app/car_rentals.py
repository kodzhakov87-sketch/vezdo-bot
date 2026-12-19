"""Tenant-isolated car rental inventory and atomic, expiring reservation holds."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import re
import secrets
import sqlite3
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aiohttp import web
from app.client_portal import digest
from app.service_workflow import money, password_record, text
from app.service_photos import sanitise_photo, MAX_PHOTO_BYTES
from app.service_pages import HTML_LANGUAGES, HREFLANGS

LANGS = ('ru', 'en', 'me')
HOLD_SECONDS = 1800
OCCUPIED = "(state='confirmed' OR state='blocked' OR (state='pending' AND expires_at>?))"
WORDS = {
 'ru': {'title':'Аренда авто в Черногории', 'accept':'Подтвердить', 'decline':'Отказать', 'pending':'Ожидает подтверждения', 'confirmed':'Бронь подтверждена', 'declined':'Бронь отклонена', 'expired':'Время подтверждения истекло', 'cancelled':'Бронь отменена', 'new':'Новая бронь', 'until':'Подтвердите до', 'linked':'Telegram подключён к прокатной компании.', 'changed':'Статус обновлён.', 'error':'Действие недоступно. Проверьте бронь в кабинете.'},
 'en': {'title':'Car rental in Montenegro', 'accept':'Confirm', 'decline':'Decline', 'pending':'Awaiting confirmation', 'confirmed':'Booking confirmed', 'declined':'Booking declined', 'expired':'Confirmation time expired', 'cancelled':'Booking cancelled', 'new':'New booking', 'until':'Confirm before', 'linked':'Telegram connected to the rental company.', 'changed':'Status updated.', 'error':'Action unavailable. Check the booking in your dashboard.'},
 'me': {'title':'Iznajmljivanje automobila u Crnoj Gori', 'accept':'Potvrdite', 'decline':'Odbijte', 'pending':'Čeka potvrdu', 'confirmed':'Rezervacija potvrđena', 'declined':'Rezervacija odbijena', 'expired':'Rok za potvrdu je istekao', 'cancelled':'Rezervacija otkazana', 'new':'Nova rezervacija', 'until':'Potvrdite do', 'linked':'Telegram je povezan sa rent-a-car kompanijom.', 'changed':'Status je ažuriran.', 'error':'Radnja nije dostupna. Provjerite rezervaciju u svom nalogu.'}}


def dates(start, end, *, past=False):
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError, TypeError):
        raise ValueError('invalid_dates') from None
    today = datetime.now(ZoneInfo('Europe/Podgorica')).date()
    if not 1 <= (b-a).days <= 365 or (not past and a < today) or b > date(today.year+3, 12, 31):
        raise ValueError('invalid_dates')
    return a.isoformat(), b.isoformat(), (b-a).days


def translations(value, maximum):
    if not isinstance(value, dict) or set(value) != set(LANGS):
        raise ValueError('three_languages_required')
    return {lang:text(value[lang], maximum) for lang in LANGS}


class RentalStore:
    def __init__(self, leads):
        self.leads = leads
        with leads.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS rental_companies (
              id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, credentials TEXT NOT NULL,
              name TEXT NOT NULL, description TEXT NOT NULL, city TEXT NOT NULL, contact TEXT NOT NULL,
              language TEXT NOT NULL, logo TEXT, approved INTEGER NOT NULL DEFAULT 0,
              telegram_id INTEGER, created_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS rental_sessions (
              token_hash TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES rental_companies(id), expires_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS rental_links (
              token_hash TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES rental_companies(id), expires_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS rental_media (
              id TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES rental_companies(id), data BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS rental_cars (
              id TEXT PRIMARY KEY, company TEXT NOT NULL REFERENCES rental_companies(id), title TEXT NOT NULL,
              description TEXT NOT NULL, price INTEGER NOT NULL, photos TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS rental_bookings (
              id TEXT PRIMARY KEY, car TEXT NOT NULL REFERENCES rental_cars(id), company TEXT NOT NULL,
              start TEXT NOT NULL, end TEXT NOT NULL, state TEXT NOT NULL, created_at INTEGER NOT NULL,
              expires_at INTEGER NOT NULL, session_hash TEXT NOT NULL, user_id INTEGER,
              name TEXT NOT NULL, contact TEXT NOT NULL, note TEXT NOT NULL, language TEXT NOT NULL,
              price INTEGER NOT NULL, total INTEGER NOT NULL, mutation TEXT NOT NULL, payload_hash TEXT NOT NULL,
              UNIQUE(session_hash,mutation));
            CREATE INDEX IF NOT EXISTS rental_booking_dates ON rental_bookings(car,start,end,state);
            CREATE TABLE IF NOT EXISTS rental_events (
              id INTEGER PRIMARY KEY AUTOINCREMENT, booking TEXT NOT NULL, action TEXT NOT NULL,
              actor TEXT NOT NULL, created_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS rental_notices (
              id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, body TEXT NOT NULL,
              keyboard TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0, booking TEXT, kind TEXT NOT NULL);
            ''')
        self.admin_chats = []

    def expire(self, db):
        now = int(time.time())
        for row in db.execute("SELECT * FROM rental_bookings WHERE state='pending' AND expires_at<=?", (now,)).fetchall():
            db.execute("UPDATE rental_bookings SET state='expired' WHERE id=?", (row['id'],))
            self.event(db, dict(row), 'expired', 'system')

    def event(self, db, booking, action, actor):
        db.execute('INSERT INTO rental_events(booking,action,actor,created_at) VALUES(?,?,?,?)', (booking['id'], action, actor, int(time.time())))
        company = db.execute('SELECT * FROM rental_companies WHERE id=?', (booking['company'],)).fetchone()
        car = db.execute('SELECT title FROM rental_cars WHERE id=?', (booking['car'],)).fetchone()
        lang = company['language']
        w = WORDS[lang]
        body = f"VEZDOM · {w.get(action, action)}\n{booking['id']} · {car['title']}\n{booking['start']} → {booking['end']}\n€{booking['total']/100:.2f}"
        keyboard = {}
        if action == 'pending':
            deadline=datetime.fromtimestamp(booking['expires_at'], ZoneInfo('Europe/Podgorica')).strftime('%d.%m %H:%M')
            body = f"VEZDOM · {w['new']}\n{body}\n{booking['name']} · {booking['contact']}\n{booking['note']}\n{w['until']} {deadline} (Europe/Podgorica)"
            keyboard={'inline_keyboard':[[{'text':w['accept'],'callback_data':'rent:confirm:'+booking['id']}, {'text':w['decline'],'callback_data':'rent:decline:'+booking['id']}]]}
        recipients=set(self.admin_chats)
        if company['telegram_id']: recipients.add(company['telegram_id'])
        # Clients receive notifications only after signing in with a positive Telegram ID.
        for chat in recipients:
            db.execute('INSERT INTO rental_notices(chat_id,body,keyboard,booking,kind) VALUES(?,?,?,?,?)', (chat, body, json.dumps(keyboard) if chat==company['telegram_id'] else '{}',booking['id'],action))
        if booking.get('user_id') and booking['user_id']>0:
            message=f"VEZDOM · {WORDS[booking['language']][action]}\n{booking['id']} · {car['title']}\n{booking['start']} → {booking['end']}"
            db.execute("INSERT INTO rental_notices(chat_id,body,keyboard,booking,kind) VALUES(?,?,'{}',?,?)",(booking['user_id'],message,booking['id'],action))

    def reserve(self, owner, value):
        start,end,days=dates(value.get('start'),value.get('end'))
        mutation=str(uuid.UUID(text(value.get('mutation_id'),36)))
        car_id=text(value.get('car'),32)
        name=text(value.get('name'),100);contact=text(value.get('contact'),180)
        if len(contact)<5 or value.get('consent') is not True: raise ValueError('consent_contact_required')
        note=text(value.get('note',''),1000,False);lang=value.get('language','ru')
        if lang not in LANGS: raise ValueError('invalid_language')
        fingerprint=digest(json.dumps(value,sort_keys=True,ensure_ascii=False))
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.expire(db)
            old=db.execute('SELECT * FROM rental_bookings WHERE session_hash=? AND mutation=?',(owner['token_hash'],mutation)).fetchone()
            if old:
                if old['payload_hash']!=fingerprint: raise ValueError('idempotency_conflict')
                return dict(old)
            car=db.execute('SELECT c.* FROM rental_cars c JOIN rental_companies p ON p.id=c.company WHERE c.id=? AND c.active=1 AND p.approved=1',(car_id,)).fetchone()
            if not car: raise LookupError()
            if value.get('expected_price') != car['price']: raise RuntimeError('price_changed')
            if db.execute('SELECT 1 FROM rental_bookings WHERE car=? AND start<? AND end>? AND '+OCCUPIED,(car_id,end,start,int(time.time()))).fetchone(): raise RuntimeError('dates_unavailable')
            if db.execute("SELECT COUNT(*) FROM rental_bookings WHERE session_hash=? AND state='pending'",(owner['token_hash'],)).fetchone()[0]>=3: raise ValueError('too_many_holds')
            now=int(time.time());identifier=uuid.uuid4().hex[:20]
            db.execute('INSERT INTO rental_bookings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (identifier,car_id,car['company'],start,end,'pending',now,now+HOLD_SECONDS,owner['token_hash'],owner['telegram_id'],name,contact,note,lang,car['price'],car['price']*days,mutation,fingerprint))
            booking=dict(db.execute('SELECT * FROM rental_bookings WHERE id=?',(identifier,)).fetchone())
            self.leads.portal.customers.capture(db,'rental',identifier,owner,booking)
            self.event(db,booking,'pending','client')
            return booking

    def transition(self, identifier, action, *, company=None, telegram=None, manager=False, owner=None):
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.expire(db)
            row=db.execute('SELECT * FROM rental_bookings WHERE id=?',(identifier,)).fetchone()
            if not row: raise LookupError()
            row=dict(row)
            if owner:
                if not (row['session_hash']==owner['token_hash'] or (owner['telegram_id'] is not None and owner['telegram_id']==row['user_id'])): raise LookupError()
                if action!='cancel' or row['state']!='pending': raise ValueError('contact_company_to_cancel')
            elif not manager:
                if telegram is not None:
                    linked=db.execute('SELECT 1 FROM rental_companies WHERE id=? AND telegram_id=? AND approved=1',(row['company'],telegram)).fetchone()
                    if not linked: raise LookupError()
                elif row['company']!=company: raise LookupError()
            target={'confirm':'confirmed','decline':'declined','cancel':'cancelled'}.get(action)
            if not target: raise ValueError('invalid_action')
            if row['state']==target:return row
            if row['state'] not in ({'pending','confirmed','blocked'} if action=='cancel' else {'pending'}): raise RuntimeError('booking_not_pending')
            db.execute('UPDATE rental_bookings SET state=? WHERE id=?',(target,identifier))
            row['state']=target;self.event(db,row,target,'admin' if manager else 'client' if owner else 'company')
            return row


class RentalRuntime:
    def __init__(self, leads, settings, workflow):
        self.leads,self.settings,self.workflow=leads,settings,workflow
        self.store=RentalStore(leads)
        self.store.admin_chats=settings.recipients() if not settings.estate_demo else []
        self.cookie='rental_company_local' if settings.estate_demo else '__Host-vezdom_rental'

    def company(self, request):
        with self.leads.connect() as db:
            row=db.execute('SELECT c.* FROM rental_companies c JOIN rental_sessions s ON s.company=c.id WHERE s.token_hash=? AND s.expires_at>?',(digest(request.cookies.get(self.cookie,'')),int(time.time()))).fetchone()
        return dict(row) if row else None

    def access(self, request):
        if self.workflow.manager(request): return None
        company=self.company(request)
        if not company: raise web.HTTPUnauthorized()
        return company['id']

    def public_company(self,row):
        return {k:row[k] for k in ('id','name','description','city','logo')}

    async def companies(self,request):
        with self.leads.connect() as db:
            rows=db.execute('SELECT * FROM rental_companies WHERE approved=1 ORDER BY name').fetchall()
        return web.json_response({'companies':[self.public_company(r) for r in rows]})

    async def inventory(self,request):
        start=request.query.get('start');end=request.query.get('end')
        if start or end:start,end,_=dates(start,end)
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.store.expire(db)
            company=db.execute('SELECT * FROM rental_companies WHERE id=? AND approved=1',(request.match_info['company'],)).fetchone()
            if not company:raise LookupError()
            cars=[]
            for row in db.execute('SELECT * FROM rental_cars WHERE company=? AND active=1 ORDER BY title',(company['id'],)):
                car={k:row[k] for k in ('id','title','price')};car['description']=json.loads(row['description']);car['photos']=json.loads(row['photos'])
                intervals=[dict(r) for r in db.execute('SELECT start,end,state FROM rental_bookings WHERE car=? AND end>=? AND '+OCCUPIED+' ORDER BY start',(row['id'],datetime.now(ZoneInfo('Europe/Podgorica')).date().isoformat(),int(time.time())))]
                car['unavailable']=intervals
                overlap=next((i for i in intervals if i['start']<end and i['end']>start),None) if start else None
                car['available']=not bool(overlap);car['available_from']=overlap['end'] if overlap else None
                if overlap:
                    for interval in intervals:
                        if interval['start']<=car['available_from'] and interval['end']>car['available_from']:
                            car['available_from']=interval['end']
                cars.append(car)
        return web.json_response({'company':self.public_company(company),'cars':cars,'server_time':int(time.time())})

    async def session(self,request):
        c=self.company(request);manager=self.workflow.manager(request)
        return web.json_response({'company':{k:c[k] for k in ('id','name','approved','language','city','contact','logo','telegram_id')} if c else None,'manager':manager})

    async def register(self,request):
        v=await self.workflow.body(request);self.workflow.limit(request,'rental_register',5)
        username=text(v.get('username'),60).lower();password=text(v.get('password'),200)
        if not re.fullmatch('[a-z0-9_.-]{4,60}',username) or len(password)<12:raise ValueError('credentials_requirements')
        description=translations(v.get('description'),1500)
        if v.get('consent') is not True or v.get('language') not in LANGS:raise ValueError('consent_required')
        record=await asyncio.to_thread(password_record,username,password)
        identifier=uuid.uuid4().hex
        with self.leads.connect() as db:
            db.execute('INSERT INTO rental_companies(id,username,credentials,name,description,city,contact,language,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(identifier,username,json.dumps(record),text(v.get('name'),100),json.dumps(description),text(v.get('city'),100),text(v.get('contact'),180),v['language'],int(time.time())))
            for chat in self.store.admin_chats:
                message='VEZDOM · Новая прокатная компания / New rental company / Nova rent-a-car kompanija\n'+v['name']+' · '+v['city']+'\n'+v['contact']+'\nhttps://vezdom.com/_office/rentals'
                db.execute("INSERT INTO rental_notices(chat_id,body,keyboard,kind) VALUES(?,?,'{}','company')",(chat,message))
        return web.json_response({'ok':True},status=201)

    async def login(self,request):
        v=await self.workflow.body(request);self.workflow.limit(request,'rental_login',10)
        username=text(v.get('username'),60).lower();password=text(v.get('password'),200)
        with self.leads.connect() as db:row=db.execute('SELECT * FROM rental_companies WHERE username=?',(username,)).fetchone()
        record=json.loads(row['credentials']) if row else {'salt':'00'*16,'hash':'00'*64}
        def verify():return hashlib.scrypt(password.encode(),salt=bytes.fromhex(record['salt']),n=16384,r=8,p=1).hex()
        if not hmac.compare_digest(await asyncio.to_thread(verify),record['hash']) or not row:raise web.HTTPUnauthorized()
        token=secrets.token_urlsafe(32)
        with self.leads.connect() as db:
            db.execute('DELETE FROM rental_sessions WHERE expires_at<=?',(int(time.time()),))
            db.execute('INSERT INTO rental_sessions VALUES(?,?,?)',(digest(token),row['id'],int(time.time())+28800))
        response=web.json_response({'ok':True});response.set_cookie(self.cookie,token,secure=not self.settings.estate_demo,httponly=True,samesite='Strict',max_age=28800,path='/')
        return response

    async def logout(self,request):
        await self.workflow.body(request)
        with self.leads.connect() as db:db.execute('DELETE FROM rental_sessions WHERE token_hash=?',(digest(request.cookies.get(self.cookie,'')),))
        response=web.json_response({'ok':True});response.del_cookie(self.cookie,path='/',secure=not self.settings.estate_demo,httponly=True,samesite='Strict');return response

    async def dashboard(self,request):
        company=self.access(request)
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.store.expire(db)
            companies=[{**self.public_company(r),'approved':r['approved'],'username':r['username'],'telegram_id':r['telegram_id'],'contact':r['contact']} for r in db.execute('SELECT * FROM rental_companies'+(' WHERE id=?' if company else ''),(company,) if company else ())]
            cars=[dict(r) for r in db.execute('SELECT * FROM rental_cars'+(' WHERE company=?' if company else ''),(company,) if company else ())]
            bookings=[dict(r) for r in db.execute('SELECT * FROM rental_bookings'+(' WHERE company=?' if company else '')+' ORDER BY created_at DESC LIMIT 300',(company,) if company else ())]
        for booking in bookings:
            for k in ('session_hash','payload_hash','mutation','user_id'):booking.pop(k,None)
        with self.leads.connect() as db:
            for booking in bookings:booking['customer_number']=self.leads.portal.customers.for_source(db,'rental',booking['id'])
        return web.json_response({'companies':companies,'cars':cars,'bookings':bookings})

    async def review(self,request):
        v=await self.workflow.body(request)
        if not self.workflow.manager(request):raise web.HTTPNotFound()
        if not isinstance(v.get('approved'),bool):raise ValueError('invalid_state')
        with self.leads.connect() as db:
            changed=db.execute('UPDATE rental_companies SET approved=? WHERE id=?',(int(v['approved']),text(v.get('company'),32))).rowcount
            if not changed:raise LookupError()
        return web.json_response({'ok':True})

    async def save_car(self,request):
        v=await self.workflow.body(request);tenant=self.access(request)
        company=tenant or text(v.get('company'),32)
        identifier=text(v.get('id') or uuid.uuid4().hex,32)
        description=translations(v.get('description'),2000);title=text(v.get('title'),120)
        price=money(v.get('price'), '100000');photos=v.get('photos',[])
        if not isinstance(v.get('active',True),bool) or not isinstance(photos,list) or not 1<=len(photos)<=12 or any(not isinstance(p,str) or not re.fullmatch('[a-f0-9]{32}',p) for p in photos):raise ValueError('photos_required')
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM rental_companies WHERE id=?',(company,)).fetchone():raise LookupError()
            old=db.execute('SELECT company FROM rental_cars WHERE id=?',(identifier,)).fetchone()
            if old and old['company']!=company:raise LookupError()
            for p in photos:
                if not db.execute('SELECT 1 FROM rental_media WHERE id=? AND company=?',(p,company)).fetchone():raise ValueError('invalid_photo')
            db.execute('INSERT INTO rental_cars VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,description=excluded.description,price=excluded.price,photos=excluded.photos,active=excluded.active',(identifier,company,title,json.dumps(description),price,json.dumps(photos),int(v.get('active',True))))
        return web.json_response({'id':identifier})

    async def upload(self,request):
        # The same origin/CSRF checks apply, with a larger bounded image body.
        if request.headers.get('X-VEZDOM-Request')!='1':raise web.HTTPForbidden()
        origin=request.headers.get('Origin')
        if origin and origin!=self.settings.estate_public_url.rstrip('/'):raise web.HTTPForbidden()
        tenant=self.access(request);company=tenant or text(request.query.get('company'),32)
        self.workflow.limit(request,'rental_upload',60)
        data=bytearray()
        async for chunk in request.content.iter_chunked(65536):
            data.extend(chunk)
            if len(data)>MAX_PHOTO_BYTES:raise web.HTTPRequestEntityTooLarge(max_size=MAX_PHOTO_BYTES,actual_size=len(data))
        clean=await asyncio.to_thread(sanitise_photo,bytes(data),request.content_type)
        identifier=uuid.uuid4().hex
        with self.leads.connect() as db:
            db.execute('INSERT INTO rental_media VALUES(?,?,?)',(identifier,company,clean))
            if request.query.get('logo')=='1':db.execute('UPDATE rental_companies SET logo=? WHERE id=?',(identifier,company))
        return web.json_response({'id':identifier},status=201)

    async def image(self,request):
        identifier=request.match_info['id'];tenant=self.company(request);manager=self.workflow.manager(request)
        with self.leads.connect() as db:
            row=db.execute('SELECT m.*,p.approved,p.logo FROM rental_media m JOIN rental_companies p ON p.id=m.company WHERE m.id=?',(identifier,)).fetchone()
            if not row:raise LookupError()
            public=row['approved'] and (row['logo']==identifier or db.execute("SELECT 1 FROM rental_cars WHERE company=? AND active=1 AND EXISTS(SELECT 1 FROM json_each(photos) WHERE value=?)",(row['company'],identifier)).fetchone())
        if not public and not manager and not (tenant and tenant['id']==row['company']):raise LookupError()
        return web.Response(body=row['data'],content_type='image/jpeg',headers={'Cache-Control':'public, max-age=300' if public else 'no-store'})

    async def reserve(self,request):
        v=await self.workflow.body(request);self.workflow.limit(request,'rental_reserve',10)
        token=request.cookies.get(self.workflow.cookie,'');owner=self.workflow.portal.session(token)
        if not owner:
            token=self.workflow.portal.create_session();owner=self.workflow.portal.session(token)
        row=self.store.reserve(owner,v)
        response=web.json_response({'id':row['id'],'state':row['state'],'expires_at':row['expires_at'],'total':row['total']},status=201)
        response.set_cookie(self.workflow.cookie,token,secure=not self.settings.estate_demo,httponly=True,samesite='Lax',max_age=60*86400,path='/')
        return response

    async def mine(self,request):
        owner=self.workflow.current(request)
        if not owner:return web.json_response({'bookings':[]})
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.store.expire(db)
            rows=[dict(r) for r in db.execute('SELECT b.id,b.start,b.end,b.state,b.expires_at,b.created_at,b.total,c.title,p.name AS company FROM rental_bookings b JOIN rental_cars c ON c.id=b.car JOIN rental_companies p ON p.id=b.company WHERE b.state!=\'blocked\' AND (b.session_hash=? OR (b.user_id IS NOT NULL AND b.user_id=?)) ORDER BY b.created_at DESC LIMIT 100',(owner['token_hash'],owner['telegram_id']))]
        return web.json_response({'bookings':rows,'server_time':int(time.time())})

    async def action(self,request):
        v=await self.workflow.body(request)
        if request.query.get('client')=='1':
            owner=self.workflow.current(request)
            if not owner:raise web.HTTPUnauthorized()
            self.store.transition(request.match_info['id'],v.get('action'),owner=owner)
        else:
            tenant=self.access(request)
            self.store.transition(request.match_info['id'],v.get('action'),company=tenant,manager=tenant is None)
        return web.json_response({'ok':True})

    async def block(self,request):
        v=await self.workflow.body(request);tenant=self.access(request)
        start,end,_=dates(v.get('start'),v.get('end'));car_id=text(v.get('car'),32)
        mutation=str(uuid.UUID(text(v.get('mutation_id'),36)))
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.store.expire(db)
            car=db.execute('SELECT * FROM rental_cars WHERE id=?',(car_id,)).fetchone()
            if not car or (tenant and tenant!=car['company']):raise LookupError()
            owner='block:'+car['company']
            old=db.execute('SELECT id FROM rental_bookings WHERE session_hash=? AND mutation=?',(owner,mutation)).fetchone()
            if old:return web.json_response({'id':old['id']})
            if db.execute('SELECT 1 FROM rental_bookings WHERE car=? AND start<? AND end>? AND '+OCCUPIED,(car_id,end,start,int(time.time()))).fetchone():raise RuntimeError('dates_unavailable')
            identifier=uuid.uuid4().hex[:20]
            db.execute('INSERT INTO rental_bookings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(identifier,car_id,car['company'],start,end,'blocked',int(time.time()),0,owner,None,'','',text(v.get('note',''),300,False),'ru',0,0,mutation,''))
        return web.json_response({'id':identifier})

    async def link(self,request):
        await self.workflow.body(request);company=self.company(request)
        if not company:raise web.HTTPUnauthorized()
        token=secrets.token_urlsafe(24)
        with self.leads.connect() as db:
            db.execute('DELETE FROM rental_links WHERE company=?',(company['id'],))
            db.execute('INSERT INTO rental_links VALUES(?,?,?)',(digest(token),company['id'],int(time.time())+600))
        return web.json_response({'url':'https://t.me/vezdo_help_bot?start=rental_'+token})

    async def telegram(self,request):
        raw=await request.read()
        if len(raw)>4096:raise web.HTTPBadRequest()
        stamp=request.headers.get('X-Rental-Time','')
        if not stamp.isdigit() or abs(time.time()-int(stamp))>60:raise web.HTTPForbidden()
        expected=hmac.new(self.settings.bot_token.get_secret_value().encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected,request.headers.get('X-Rental-Signature','')):raise web.HTTPForbidden()
        v=json.loads(raw);user=v.get('user')
        if not isinstance(user,int) or isinstance(user,bool) or user<=0:raise web.HTTPForbidden()
        if v.get('action')=='link':
            with self.leads.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                row=db.execute('SELECT * FROM rental_links WHERE token_hash=? AND expires_at>?',(digest(text(v.get('token'),100)),int(time.time()))).fetchone()
                if not row:raise ValueError('link_expired')
                company=db.execute('SELECT language FROM rental_companies WHERE id=?',(row['company'],)).fetchone()
                db.execute('UPDATE rental_companies SET telegram_id=? WHERE id=?',(user,row['company']))
                db.execute('DELETE FROM rental_links WHERE company=?',(row['company'],))
            return web.json_response({'message':WORDS[company['language']]['linked']})
        row=self.store.transition(text(v.get('id'),20),v.get('action'),telegram=user)
        return web.json_response({'message':WORDS[row['language']]['changed']})

    async def deliver(self,http):
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');self.store.expire(db)
            notices=[dict(r) for r in db.execute('SELECT * FROM rental_notices WHERE delivered=0 ORDER BY id LIMIT 20')]
        for n in notices:
            if n['kind']=='pending':
                with self.leads.connect() as db:
                    state=db.execute('SELECT state FROM rental_bookings WHERE id=?',(n['booking'],)).fetchone()
                    if not state or state['state']!='pending':
                        db.execute('UPDATE rental_notices SET delivered=1 WHERE id=?',(n['id'],))
                        continue
            payload={'chat_id':n['chat_id'],'text':n['body']}
            keyboard=json.loads(n['keyboard'])
            if keyboard:
                with self.leads.connect() as db:state=db.execute('SELECT state FROM rental_bookings WHERE id=?',(n['booking'],)).fetchone()
                if state and state['state']=='pending':payload['reply_markup']=keyboard
            try:
                async with http.post('https://api.telegram.org/bot'+self.settings.bot_token.get_secret_value()+'/sendMessage',json=payload) as result:
                    if not (await result.json()).get('ok'):continue
                with self.leads.connect() as db:db.execute('UPDATE rental_notices SET delivered=1 WHERE id=?',(n['id'],))
            except Exception:break

    async def page(self,request):
        lang=request.query.get('lang',request.match_info.get('lang','ru')) if request.path.startswith('/_office/') else request.match_info.get('lang','ru')
        if lang not in LANGS:raise web.HTTPNotFound()
        private=bool(request.match_info.get('office')) or request.path.startswith('/_office/')
        if request.path.startswith('/_office/') and not self.workflow.manager(request):raise web.HTTPNotFound()
        role='admin' if request.path.startswith('/_office/') else 'company' if private else 'public'
        title=WORDS[lang]['title'];path='/car-rental'+('/company' if private and role!='admin' else '')
        description={'ru':'Выберите компанию проката и автомобиль в Черногории. Проверьте даты и отправьте запрос без предоплаты. Подтверждение компании — в течение 30 минут.','en':'Choose a rental company and car in Montenegro. Check dates and request a reservation without prepayment. Company confirmation within 30 minutes.','me':'Izaberite rent-a-car kompaniju i automobil u Crnoj Gori. Provjerite datume i rezervišite bez avansa. Potvrda kompanije u roku od 30 minuta.'}[lang]
        if request.match_info.get('company'):
            with self.leads.connect() as db:company=db.execute('SELECT * FROM rental_companies WHERE id=? AND approved=1',(request.match_info['company'],)).fetchone()
            if not company:raise LookupError()
            path+='/providers/'+company['id'];title=company['name']+' · '+title;description=json.loads(company['description'])[lang]
        template=(Path(__file__).parent/'web/redesign/rentals.html').read_text(encoding='utf-8')
        public_source=(Path(__file__).parent/'web/redesign'/lang/'index.html').read_text(encoding='utf-8')
        footer=re.search(r'<footer\b[^>]*>.*?</footer>',public_source,re.S)
        if footer:template=re.sub(r'<footer>.*?</footer>',lambda _:footer[0],template,count=1,flags=re.S)
        values={'LANG':lang,'HTML_LANG':HTML_LANGUAGES[lang],'TITLE':html.escape(title),'ROLE':role,'COMPANY':html.escape(request.match_info.get('company','')),'SEO':'<meta name="robots" content="noindex,nofollow">' if private else '<link rel="canonical" href="https://vezdom.com/'+lang+path+'">'+''.join('<link rel="alternate" hreflang="'+HREFLANGS[l]+'" href="https://vezdom.com/'+l+path+'">' for l in LANGS)}
        for k,v in values.items():template=template.replace('{{'+k+'}}',v)
        template=template.replace('</head>','<meta name="description" content="'+html.escape(description,quote=True)+'"><meta property="og:title" content="'+html.escape(title,quote=True)+'"><meta property="og:description" content="'+html.escape(description,quote=True)+'"><meta property="og:image" content="https://vezdom.com/assets/og-vezdom-20261203.png"></head>')
        from app.site_shell import apply_shell
        response=web.Response(text=apply_shell(template,lang,request.path),content_type='text/html')
        if private:response.headers.update({'X-Robots-Tag':'noindex,nofollow','Cache-Control':'no-store'})
        return response


def register_rentals(app,leads,settings,workflow):
    runtime=RentalRuntime(leads,settings,workflow)
    @web.middleware
    async def errors(request,handler):
        if not (request.path.startswith('/api/rentals/') or '/car-rental' in request.path or request.path=='/_office/rentals'):return await handler(request)
        if not settings.estate_services_enabled:raise web.HTTPNotFound()
        try:return await handler(request)
        except LookupError:raise web.HTTPNotFound() from None
        except RuntimeError as e:return web.json_response({'error':str(e)},status=409)
        except sqlite3.IntegrityError:return web.json_response({'error':'already_exists'},status=409)
        except (ValueError,TypeError,AttributeError) as e:return web.json_response({'error':str(e)[:80]},status=400)
    app.middlewares.append(errors)
    routes=[('GET','companies',runtime.companies),('GET','companies/{company}/cars',runtime.inventory),('GET','session',runtime.session),('POST','register',runtime.register),('POST','login',runtime.login),('POST','logout',runtime.logout),('GET','dashboard',runtime.dashboard),('POST','review',runtime.review),('POST','cars',runtime.save_car),('POST','upload',runtime.upload),('GET','images/{id}',runtime.image),('POST','bookings',runtime.reserve),('GET','mine',runtime.mine),('POST','bookings/{id}/action',runtime.action),('POST','block',runtime.block),('POST','telegram-link',runtime.link),('POST','telegram',runtime.telegram)]
    for method,path,handler in routes:app.router.add_route(method,'/api/rentals/'+path,handler)
    app.router.add_get('/{lang}/car-rental',runtime.page)
    app.router.add_get('/{lang}/car-rental/{office:company}',runtime.page)
    app.router.add_get('/{lang}/car-rental/providers/{company}',runtime.page)
    app.router.add_get('/_office/rentals',runtime.page)
    return runtime

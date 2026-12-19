"""Request assignment, moderated communication and explicit commercial approvals.

All access decisions live here; browser controls are not authorization.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from aiohttp import web

from app.client_portal import COOKIE, LOCAL_COOKIE, digest
from app.service_site import CATEGORIES
from app.site_config import DEFAULT_COUNTRY

CONTACT = re.compile(r'https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|@[A-Za-z0-9_]{4,}|(?:\+?\d[\d ()\-]{5,}\d)|(?:t\.me|wa\.me|telegram\.me)/\S+', re.I)


def redact(value):
    return CONTACT.sub('[контакт скрыт / contact hidden]', str(value))


def money(value, maximum='10000000'):
    if isinstance(value, (bool, float, list, dict)):
        raise ValueError('invalid_amount')
    try:
        number = Decimal(str(value).replace(',', '.'))
        if not number.is_finite() or number <= 0 or number > Decimal(maximum) or number.as_tuple().exponent < -2:
            raise ValueError('invalid_amount')
        return int((number * 100).to_integral_exact())
    except (InvalidOperation, TypeError):
        raise ValueError('invalid_amount') from None


def text(value, maximum=2000, required=True):
    if not isinstance(value, str) or len(value) > maximum or '\x00' in value:
        raise ValueError('invalid_text')
    value = value.strip()
    if required and not value:
        raise ValueError('missing_text')
    return value


class WorkflowStore:
    def __init__(self, leads):
        self.leads = leads
        with leads.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS wf_providers (
                    principal TEXT PRIMARY KEY, profile TEXT NOT NULL, state TEXT NOT NULL,
                    created_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_jobs (
                    lead_id TEXT PRIMARY KEY REFERENCES estate_leads(id), published INTEGER NOT NULL DEFAULT 0,
                    photo_approved INTEGER NOT NULL DEFAULT 0, provider TEXT,
                    amount INTEGER, rate INTEGER, fee INTEGER, terms TEXT NOT NULL DEFAULT '',
                    quote_version INTEGER NOT NULL DEFAULT 0, client_approved INTEGER NOT NULL DEFAULT 0,
                    released INTEGER NOT NULL DEFAULT 0, phase TEXT NOT NULL DEFAULT 'received',
                    version INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS wf_bids (
                    lead_id TEXT NOT NULL REFERENCES estate_leads(id), principal TEXT NOT NULL,
                    state TEXT NOT NULL, note TEXT NOT NULL, PRIMARY KEY(lead_id,principal));
                CREATE TABLE IF NOT EXISTS wf_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id TEXT NOT NULL REFERENCES estate_leads(id),
                    provider TEXT NOT NULL, sender TEXT NOT NULL, role TEXT NOT NULL,
                    body TEXT NOT NULL, state TEXT NOT NULL, created_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id TEXT NOT NULL REFERENCES estate_leads(id),
                    actor TEXT NOT NULL, role TEXT NOT NULL, action TEXT NOT NULL,
                    body TEXT NOT NULL, created_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_mutations (
                    principal TEXT NOT NULL, mutation TEXT NOT NULL, payload_hash TEXT NOT NULL,
                    PRIMARY KEY(principal,mutation));
                CREATE TABLE IF NOT EXISTS wf_presence (
                    lead_id TEXT NOT NULL, provider TEXT NOT NULL, until_at INTEGER NOT NULL,
                    PRIMARY KEY(lead_id,provider));
                CREATE TABLE IF NOT EXISTS wf_ledger (
                    lead_id TEXT NOT NULL, quote_version INTEGER NOT NULL, amount INTEGER NOT NULL,
                    rate INTEGER NOT NULL, fee INTEGER NOT NULL, provider TEXT NOT NULL,
                    approved_at INTEGER NOT NULL, PRIMARY KEY(lead_id,quote_version));
                CREATE TABLE IF NOT EXISTS wf_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
                    body TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS wf_admin_sessions (
                    token_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_email_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, user_id INTEGER);
                CREATE TABLE IF NOT EXISTS wf_identities (
                    telegram_id INTEGER PRIMARY KEY, principal TEXT UNIQUE NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_email_codes (
                    email TEXT PRIMARY KEY, code_hash TEXT NOT NULL, session_hash TEXT NOT NULL,
                    expires_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
            ''')
            # Additive migrations keep existing requests and staged preview data intact.
            columns={row[1] for row in db.execute('PRAGMA table_info(wf_jobs)')}
            if 'resume_phase' not in columns:
                db.execute("ALTER TABLE wf_jobs ADD COLUMN resume_phase TEXT NOT NULL DEFAULT ''")
            if 'provider_approved' not in columns:
                db.execute('ALTER TABLE wf_jobs ADD COLUMN provider_approved INTEGER NOT NULL DEFAULT 0')
            for column in ('public_summary','public_city','public_timing'):
                if column not in columns:
                    db.execute('ALTER TABLE wf_jobs ADD COLUMN '+column+" TEXT NOT NULL DEFAULT ''")
            if 'publication_version' not in columns:
                db.execute('ALTER TABLE wf_jobs ADD COLUMN publication_version INTEGER NOT NULL DEFAULT 0')
            columns={row[1] for row in db.execute('PRAGMA table_info(wf_email_accounts)')}
            if 'user_id' not in columns:
                db.execute('ALTER TABLE wf_email_accounts ADD COLUMN user_id INTEGER')

        from app.workflow_notifications import NotificationQueue
        self.queue=NotificationQueue(self)

    def event(self, db, lead_id, actor, role, action, body=''):
        db.execute('INSERT INTO wf_events(lead_id,actor,role,action,body,created_at) VALUES(?,?,?,?,?,?)',
                   (lead_id, actor, role, action, body, int(time.time())))
        # A durable in-app event is the source of truth. Telegram is an additional notice.
        for chat in getattr(self, 'admin_chats', []):
            db.execute('INSERT INTO wf_notifications(chat_id,body) VALUES(?,?)',
                       (chat, f'VEZDOM · {lead_id}\n{action}\nhttps://vezdom.com/_office'))
        self.queue.updates(db,lead_id,action)

    def principal(self, session):
        if session and session['telegram_id'] is not None:
            with self.leads.connect() as db:
                db.execute('INSERT OR IGNORE INTO wf_identities VALUES(?,?)',(session['telegram_id'],'u:'+secrets.token_urlsafe(24)))
                return db.execute('SELECT principal FROM wf_identities WHERE telegram_id=?',(session['telegram_id'],)).fetchone()[0]
        return 'b:' + session['token_hash'] if session else None

    def owns(self, db, session, lead_id):
        if not session:
            return False
        return db.execute('SELECT 1 FROM portal_owners WHERE lead_id=? AND (session_hash=? OR (telegram_id IS NOT NULL AND telegram_id=?))',
                          (lead_id, session['token_hash'], session['telegram_id'])).fetchone() is not None

    def provider(self, principal):
        with self.leads.connect() as db:
            row = db.execute('SELECT p.*,COALESCE(v.version,1) AS version FROM wf_providers p LEFT JOIN wf_provider_versions v ON v.principal=p.principal WHERE p.principal=?', (principal,)).fetchone()
        return dict(row) if row else None

    def provider_owns(self, db, principal, lead_id):
        identity=db.execute('SELECT telegram_id FROM wf_identities WHERE principal=?',(principal,)).fetchone()
        if not identity:
            return False
        if db.execute('SELECT 1 FROM portal_owners WHERE lead_id=? AND telegram_id=?',(lead_id,identity[0])).fetchone():
            return True
        # Canonical customer links also protect identities explicitly joined in a later release.
        return db.execute('''SELECT 1 FROM customer_sources s JOIN customer_links l ON l.customer=s.customer
            WHERE s.kind='service' AND s.source_id=? AND l.identity=?''',
            (lead_id,'u:'+str(identity[0]))).fetchone() is not None

    def visible(self, db, session, lead_id, role, principal):
        if role == 'admin':
            return True
        if role == 'client':
            return self.owns(db, session, lead_id)
        if self.owns(db,session,lead_id) or self.provider_owns(db,principal,lead_id):
            return False
        profile = db.execute('SELECT profile,state FROM wf_providers WHERE principal=?', (principal,)).fetchone()
        if not profile or profile['state'] != 'approved':
            return False
        row = db.execute('SELECT j.*,l.payload FROM wf_jobs j JOIN estate_leads l ON l.id=j.lead_id WHERE j.lead_id=?', (lead_id,)).fetchone()
        if not row:
            return False
        if row['provider'] == principal:
            return True
        payload=json.loads(row['payload']);provider=json.loads(profile['profile'])
        return bool(row['published'] and row['public_summary'] and not row['provider']
                    and payload['category'] in provider['categories']
                    and payload.get('country',DEFAULT_COUNTRY)==provider.get('country',DEFAULT_COUNTRY))

    def jobs(self, session, role, principal):
        with self.leads.connect() as db:
            if role == 'client':
                if not session:
                    return []
                rows = db.execute("""SELECT l.* FROM estate_leads l JOIN portal_owners o ON o.lead_id=l.id
                    WHERE json_extract(l.payload,'$.platform')='services'
                    AND (o.session_hash=? OR (o.telegram_id IS NOT NULL AND o.telegram_id=?))
                    ORDER BY l.created_at DESC,l.id DESC LIMIT 200""",(session['token_hash'],session['telegram_id'])).fetchall()
            else:
                rows = db.execute("SELECT * FROM estate_leads WHERE json_extract(payload,'$.platform')='services' ORDER BY created_at DESC,id DESC LIMIT 200").fetchall()
            result = []
            for row in rows:
                payload = json.loads(row['payload'])
                if payload['role'] != 'client':
                    continue
                if not self.visible(db, session, row['id'], role, principal):
                    continue
                state = db.execute('SELECT * FROM wf_jobs WHERE lead_id=?', (row['id'],)).fetchone()
                job = dict(state) if state else dict(lead_id=row['id'], phase='received', version=0, published=0,
                     photo_approved=0, provider=None, amount=None, rate=None, fee=None, terms='', quote_version=0, client_approved=0, released=0)
                if not state and role in {'client','admin'}:
                    legacy=db.execute('SELECT status FROM portal_states WHERE lead_id=?',(row['id'],)).fetchone()
                    if legacy:job['display_status']=legacy[0]
                answers = dict(payload['answers'])
                if role == 'provider' and not (job['released'] and job['provider'] == principal):
                    # Unreviewed free text may contain names/addresses that regex cannot recognize.
                    answers = {k:redact(job.get(source,'')) for k,source in (
                        ('city','public_city'),('timing','public_timing'),('message','public_summary'))}
                job.update(id=row['id'], created_at=row['created_at'], category=payload['category'], country=payload.get('country',DEFAULT_COUNTRY), answers=answers,
                           photo=bool(payload.get('attachment')) and (role != 'provider' or bool(job['photo_approved'])))
                if role in {'admin','client'}:job['customer_number']=self.leads.portal.customers.for_source(db,'service',row['id'])
                if role == 'provider':
                    if job['provider'] != principal:
                        for key in ('amount', 'rate', 'fee', 'terms', 'client_approved', 'released'):
                            job.pop(key, None)
                if role == 'client' and job['released']:
                    provider = db.execute('SELECT profile FROM wf_providers WHERE principal=?', (job['provider'],)).fetchone()
                    if provider:
                        profile = json.loads(provider[0]);job['provider_contact'] = {k:profile[k] for k in ('name','contact')}
                if role == 'client' and job['phase'] == 'provider_review':
                    for key in ('amount','rate','fee','terms'):
                        job.pop(key, None)
                if role == 'admin':
                    job['candidates']=[{'principal':p['principal'],'name':json.loads(p['profile'])['name'],'city':json.loads(p['profile'])['city']} for p in db.execute("SELECT * FROM wf_providers WHERE state='approved'").fetchall() if self.queue.matches(db,p['principal'],row['id'],payload)]
                    job['bids'] = [dict(x) for x in db.execute('SELECT b.*,p.profile FROM wf_bids b JOIN wf_providers p ON p.principal=b.principal WHERE lead_id=?', (row['id'],))]
                    job['ledger'] = [dict(x) for x in db.execute('SELECT * FROM wf_ledger WHERE lead_id=? ORDER BY quote_version', (row['id'],))]
                if role == 'provider' and not job.get('released'):
                    job['terms'] = redact(job.get('terms',''))
                job['events'] = [dict(x) for x in db.execute('SELECT action,body,created_at FROM wf_events WHERE lead_id=? ORDER BY id', (row['id'],))]
                if role=='provider' and not job.get('released'):
                    for event in job['events']:
                        event['body']=''
                threads = []
                for bid in db.execute('SELECT b.principal,p.profile FROM wf_bids b JOIN wf_providers p ON p.principal=b.principal WHERE lead_id=?', (row['id'],)):
                    if role == 'provider' and bid['principal'] != principal:
                        continue
                    latest = db.execute("SELECT MAX(id) FROM wf_messages WHERE lead_id=? AND provider=? AND sender<>? AND (state='delivered' OR ?='admin')", (row['id'],bid['principal'],principal or '',role)).fetchone()[0] or 0
                    threads.append({'principal':bid['principal'],'name':redact(json.loads(bid['profile'])['name']),'latest':latest})
                job['threads'] = threads
                # Never expose the principal/session hash of another participant to customers.
                if role != 'admin':
                    job['selected'] = job['provider'] == principal
                    job.pop('provider', None)
                result.append(job)
            return result

    def action(self, session, principal, role, lead_id, value):
        mutation = str(uuid.UUID(value.get('mutation_id', '')))
        action = value.get('action')
        fingerprint = digest(json.dumps(value, sort_keys=True, ensure_ascii=False))
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if not self.visible(db, session, lead_id, role, principal):
                raise LookupError('not_found')
            old = db.execute('SELECT payload_hash FROM wf_mutations WHERE principal=? AND mutation=?', (principal, mutation)).fetchone()
            if old:
                if old[0] != fingerprint:
                    raise ValueError('mutation_reused')
                return
            lead = db.execute("SELECT payload FROM estate_leads WHERE id=? AND json_extract(payload,'$.role')='client'", (lead_id,)).fetchone()
            if not lead:
                raise LookupError('not_found')
            db.execute('INSERT OR IGNORE INTO wf_jobs(lead_id) VALUES(?)', (lead_id,))
            job = dict(db.execute('SELECT * FROM wf_jobs WHERE lead_id=?', (lead_id,)).fetchone())
            if type(value.get('version')) is not int or value['version'] != job['version']:
                raise RuntimeError('version_conflict')
            body = ''
            notify_publication=False
            if role == 'admin':
                if action == 'publish':
                    if job['released'] or job['phase'] not in {'received','searching','clarifying'}:
                        raise ValueError('cannot_publish')
                    if value.get('reviewed') is not True:
                        raise ValueError('review_required')
                    summary=text(value.get('summary'),700)
                    city=text(value.get('public_city'),100)
                    timing=text(value.get('public_timing',''),160,False)
                    if len(summary)<10:
                        raise ValueError('summary_too_short')
                    if CONTACT.search(summary+'\n'+city+'\n'+timing):
                        raise ValueError('contact_not_allowed')
                    notify_publication=not job['published']
                    if not job['published'] or (summary,city,timing)!=(job['public_summary'],job['public_city'],job['public_timing']):
                        job['publication_version']+=1
                    job.update(public_summary=summary,public_city=city,public_timing=timing)
                    job['published'] = 1
                    job['photo_approved'] = int(value.get('photo_approved') is True)
                    job['phase'] = 'searching'
                elif action == 'external_interest':
                    provider=text(value.get('provider'),100)
                    if not job['published'] or job['phase']!='searching' or job['provider'] or not self.queue.matches(db,provider,lead_id,json.loads(lead['payload'])):
                        raise ValueError('provider_not_eligible')
                    source=value.get('source')
                    if source not in {'phone','telegram','email','offline'}:raise ValueError('invalid_source')
                    note=text(value.get('note',''),700,False)
                    db.execute("INSERT INTO wf_bids VALUES(?,?,'interested',?) ON CONFLICT(lead_id,principal) DO UPDATE SET state='interested',note=excluded.note",(lead_id,provider,note))
                    db.execute('INSERT INTO wf_bid_origins VALUES(?,?,?,?) ON CONFLICT(lead_id,principal) DO UPDATE SET source=excluded.source,created_at=excluded.created_at',(lead_id,provider,source,int(time.time())))
                    body='external:'+source
                elif action == 'quote':
                    if job['released'] or job['phase'] in {'completed','cancelled'}:
                        raise ValueError('quote_locked')
                    provider = text(value.get('provider'), 100)
                    if self.provider_owns(db,provider,lead_id):
                        raise ValueError('cannot_assign_owner')
                    bid = db.execute("SELECT 1 FROM wf_bids b JOIN wf_providers p ON p.principal=b.principal WHERE b.lead_id=? AND b.principal=? AND b.state='interested' AND p.state='approved'", (lead_id,provider)).fetchone()
                    if not bid:
                        raise ValueError('provider_must_accept')
                    amount, rate = money(value.get('amount')), money(value.get('rate'), '100')
                    job.update(provider=provider, amount=amount, rate=rate,
                               fee=int((Decimal(amount)*rate/10000).quantize(Decimal('1'), rounding=ROUND_HALF_UP)),
                               terms=text(value.get('terms'),1000), quote_version=job['quote_version']+1,
                               client_approved=0, provider_approved=0, phase='provider_review')
                elif action == 'release':
                    if not job['client_approved'] or not job['provider_approved'] or job['phase'] != 'proposal' or not job['provider']:
                        raise ValueError('client_approval_required')
                    job.update(released=1, phase='assigned')
                elif action == 'approve_refusal':
                    if job['phase'] != 'refusal_requested':
                        raise ValueError('no_refusal_request')
                    job.update(phase='cancelled', published=0)
                elif action == 'reject_refusal':
                    if job['phase'] != 'refusal_requested':
                        raise ValueError('no_refusal_request')
                    job['phase'] = job['resume_phase'] or ('assigned' if job['released'] else 'proposal')
                elif action == 'complete':
                    if job['phase'] != 'completion_requested':
                        raise ValueError('completion_not_requested')
                    job.update(phase='completed', published=0)
                elif action == 'cancel':
                    if job['phase'] == 'completed':
                        raise ValueError('already_completed')
                    job.update(phase='cancelled', published=0)
                else:
                    raise ValueError('invalid_action')
            elif role == 'client':
                if action not in {'approve_quote','reject_quote'} or job['phase'] != 'proposal' or job['released'] or value.get('quote_version') != job['quote_version']:
                    raise ValueError('invalid_quote')
                if action == 'approve_quote':
                    if job['client_approved']:
                        raise ValueError('already_approved')
                    if value.get('consent') is not True:
                        raise ValueError('consent_required')
                    job['client_approved'] = 1
                    db.execute('INSERT OR IGNORE INTO wf_ledger VALUES(?,?,?,?,?,?,?)',
                               (lead_id,job['quote_version'],job['amount'],job['rate'],job['fee'],job['provider'],int(time.time())))
                else:
                    job.update(client_approved=0, phase='clarifying')
            elif role == 'provider':
                if action == 'approve_terms':
                    if job['provider'] != principal or job['phase'] != 'provider_review' or value.get('quote_version') != job['quote_version'] or value.get('consent') is not True:
                        raise ValueError('invalid_provider_approval')
                    job.update(provider_approved=1,phase='proposal')
                elif action == 'interest':
                    if job['provider'] or job['phase'] != 'searching':
                        raise ValueError('not_available')
                    body = text(value.get('note',''),700,False)
                    if CONTACT.search(body):
                        raise ValueError('contact_not_allowed')
                    db.execute("INSERT INTO wf_bids VALUES(?,?,'interested',?) ON CONFLICT(lead_id,principal) DO UPDATE SET state='interested',note=excluded.note", (lead_id,principal,body))
                elif action in {'start','finish','request_refusal'}:
                    if job['provider'] != principal or job['phase'] in {'completed','cancelled','refusal_requested'}:
                        raise ValueError('not_assigned')
                    if action == 'start' and (not job['released'] or job['phase'] != 'assigned'):
                        raise ValueError('contacts_not_released')
                    if action == 'finish' and job['phase'] != 'working':
                        raise ValueError('not_working')
                    if action == 'request_refusal':
                        body = text(value.get('note'),700)
                        if CONTACT.search(body):
                            raise ValueError('contact_not_allowed')
                        job['resume_phase'] = job['phase']
                    job['phase'] = {'start':'working','finish':'completion_requested','request_refusal':'refusal_requested'}[action]
                else:
                    raise ValueError('invalid_action')
            else:
                raise ValueError('invalid_role')
            job['version'] += 1
            columns = [k for k in job if k != 'lead_id']
            db.execute('UPDATE wf_jobs SET '+','.join(k+'=?' for k in columns)+' WHERE lead_id=?', [job[k] for k in columns]+[lead_id])
            if notify_publication:self.queue.publication(db,lead_id,job,json.loads(lead['payload']))
            elif action=='publish':self.queue.refresh_publication(db,lead_id,job)
            self.event(db, lead_id, principal, role, action, body)
            db.execute('INSERT INTO wf_mutations VALUES(?,?,?)', (principal,mutation,fingerprint))


def password_record(username, password):
    salt = secrets.token_hex(16)
    hashed = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return {'username': username, 'salt': salt, 'hash': hashed}


class WorkflowRuntime:
    def __init__(self, leads, settings, require_admin):
        self.store = WorkflowStore(leads)
        self.store.admin_chats = settings.recipients() if not settings.estate_demo else []
        self.leads, self.settings, self.old_admin = leads, settings, require_admin
        self.store.queue.email_available=bool(settings.estate_smtp_host and settings.estate_smtp_from)
        self.store.queue.manager_email_enabled=settings.estate_manager_email_enabled
        self.store.queue.manager_email=settings.estate_manager_email.strip().lower()
        self.portal = leads.portal
        self.cookie = LOCAL_COOKIE if settings.estate_demo else COOKIE
        self.admin_cookie = 'vezdom_office_local' if settings.estate_demo else '__Host-vezdom_office'
        self.attempts = {}

    def current(self, request):
        return self.portal.session(request.cookies.get(self.cookie, ''))

    def manager(self, request):
        token = request.cookies.get(self.admin_cookie, '')
        if re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            with self.leads.connect() as db:
                if db.execute('SELECT 1 FROM wf_admin_sessions WHERE token_hash=? AND expires_at>?', (digest(token),int(time.time()))).fetchone():
                    return True
        try:
            self.old_admin(request)
            return True
        except (web.HTTPUnauthorized, web.HTTPForbidden):
            return False

    def guard(self, request):
        from urllib.parse import urlparse
        public = urlparse(self.settings.estate_public_url)
        origin = public.scheme+'://'+public.netloc
        if request.headers.get('X-VEZDOM-Request') != '1' or request.headers.get('Origin') not in {None,origin}:
            raise web.HTTPForbidden()
        if request.content_length and request.content_length > 16000:
            raise web.HTTPRequestEntityTooLarge(max_size=16000, actual_size=request.content_length)

    def limit(self, request, kind, count=20):
        now = time.monotonic()
        ip = request.remote or ''
        if self.settings.estate_trust_local_proxy and ip in {'127.0.0.1','::1'}:
            ip = request.headers.get('X-Real-IP',ip)[:64]
        if len(self.attempts) > 10000:
            self.attempts = {k:v for k,v in self.attempts.items() if v[0] > now-600}
        key = (ip,kind)
        start, n = self.attempts.get(key,(now,0))
        if start < now-600:
            start,n = now,0
        self.attempts[key] = (start,n+1)
        if n >= count:
            raise web.HTTPTooManyRequests(headers={'Retry-After':'600'})

    async def body(self, request):
        self.guard(request)
        try:
            body = await request.json()
            if not isinstance(body,dict):
                raise ValueError()
            return body
        except (ValueError,TypeError):
            raise web.HTTPBadRequest() from None

    def actor(self, request):
        role = request.query.get('role','client')
        if role not in {'client','provider','admin'}:
            raise web.HTTPBadRequest()
        session = self.current(request)
        if role == 'admin':
            if not self.manager(request):
                raise web.HTTPNotFound()
            return session,'office','admin'
        principal = self.store.principal(session)
        if role == 'provider' and (not session or session['telegram_id'] is None):
            raise web.HTTPUnauthorized()
        return session,principal,role

    async def session(self, request):
        user = self.current(request)
        principal = self.store.principal(user)
        profile = self.store.provider(principal)
        prefill={}
        if user and user['telegram_id'] is not None:
            customer=self.portal.customers.profile(user)
            prefill={key:customer.get(key,'') for key in ('name','contact','city')}
        return web.json_response({'signed':bool(user and user['telegram_id'] is not None),
            'identity':principal, 'name':self.portal.display_name(user),
            'manager':self.manager(request), 'provider':{'state':profile['state'],'profile':json.loads(profile['profile']),'version':profile['version']} if profile else None,
            'email_available':bool(self.settings.estate_smtp_host and self.settings.estate_smtp_from),
            'profile_defaults':prefill,
            'demo':self.settings.estate_demo})

    async def admin_login(self, request):
        import asyncio
        value = await self.body(request)
        self.limit(request,'admin',10)
        password = text(value.get('password'),256)
        username = text(value.get('username'),100)
        path = self.settings.estate_manager_credentials or self.settings.estate_database_path.parent/'manager-credentials.json'
        try:
            record = json.loads(Path(path).read_text())
            def verify():
                candidate = hashlib.scrypt(password.encode(),salt=bytes.fromhex(record['salt']),n=16384,r=8,p=1).hex()
                return hmac.compare_digest(candidate,record['hash']) and hmac.compare_digest(username,record['username'])
            valid = await asyncio.to_thread(verify)
        except (OSError,ValueError,KeyError):
            valid = False
        if not valid:
            raise web.HTTPUnauthorized()
        token = secrets.token_urlsafe(32)
        with self.leads.connect() as db:
            db.execute('DELETE FROM wf_admin_sessions WHERE expires_at<?',(int(time.time()),))
            db.execute('INSERT INTO wf_admin_sessions VALUES(?,?)',(digest(token),int(time.time())+8*3600))
        response = web.json_response({'ok':True})
        response.set_cookie(self.admin_cookie,token,max_age=8*3600,secure=not self.settings.estate_demo,httponly=True,samesite='Strict',path='/')
        return response

    async def admin_logout(self, request):
        await self.body(request)
        with self.leads.connect() as db:
            db.execute('DELETE FROM wf_admin_sessions WHERE token_hash=?',(digest(request.cookies.get(self.admin_cookie,'')),))
        response = web.json_response({'ok':True})
        response.del_cookie(self.admin_cookie,path='/',secure=not self.settings.estate_demo,httponly=True,samesite='Strict')
        return response

    async def provider_save(self, request):
        value = await self.body(request)
        self.limit(request,'provider_profile',30)
        session,principal,role = self.actor(request)
        if role != 'provider' or value.get('consent') is not True:
            raise web.HTTPForbidden()
        categories = value.get('categories')
        errors={}
        if not isinstance(categories,list) or not categories or len(categories)>12 or any(not isinstance(c,str) or c not in CATEGORIES for c in categories):
            errors['categories']='required_or_invalid'
        profile={}
        for key,maximum in [('name',100),('contact',180),('city',100),('description',1500)]:
            try:profile[key]=text(value.get(key),maximum)
            except ValueError:errors[key]='required_or_too_long'
        from app.site_config import country
        try:country(value.get('country',DEFAULT_COUNTRY))
        except ValueError:errors['country']='invalid_country'
        if errors:
            return web.json_response({'error':'invalid_profile','fields':errors},status=400)
        profile['categories'] = sorted(set(categories))
        profile['country']=value.get('country',DEFAULT_COUNTRY)
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT profile,state FROM wf_providers WHERE principal=?',(principal,)).fetchone()
            old=json.loads(previous['profile']) if previous else {}
            normalized={**old,'country':old.get('country',DEFAULT_COUNTRY),'categories':sorted(set(old.get('categories',[])))}
            if previous and all(normalized.get(key)==val for key,val in profile.items()):
                return web.json_response({'ok':True,'changed':False,'state':previous['state']})
            profile={**old,**profile}
            # Profile changes require a new review. Existing assignment access is suspended until reviewed.
            db.execute("INSERT INTO wf_providers VALUES(?,?,'pending',?) ON CONFLICT(principal) DO UPDATE SET profile=excluded.profile,state='pending'", (principal,json.dumps(profile,ensure_ascii=False),int(time.time())))
            db.execute('INSERT INTO wf_provider_versions VALUES(?,1) ON CONFLICT(principal) DO UPDATE SET version=version+1',(principal,))
            revision=db.execute('SELECT version FROM wf_provider_versions WHERE principal=?',(principal,)).fetchone()[0]
            self.store.queue.enqueue(db,f'profile:{principal}:{revision}:review',principal,'review')
            self.store.queue.manager_notice(db,f'profile:{principal}:{revision}:review','review')
            for chat in self.store.admin_chats:
                db.execute('INSERT INTO wf_notifications(chat_id,body) VALUES(?,?)',(chat,'VEZDOM · Новый профиль исполнителя на проверке\nhttps://vezdom.com/_office'))
        return web.json_response({'ok':True,'changed':True,'state':'pending'})

    async def profiles(self, request):
        self.actor(request)
        if request.query.get('role') != 'admin':
            raise web.HTTPNotFound()
        with self.leads.connect() as db:
            values=[{**dict(r),'profile':json.loads(r['profile'])} for r in db.execute('SELECT p.*,COALESCE(v.version,1) AS version FROM wf_providers p LEFT JOIN wf_provider_versions v ON v.principal=p.principal ORDER BY created_at DESC LIMIT 200')]
        return web.json_response({'providers':values})

    async def profile_review(self, request):
        value = await self.body(request)
        self.actor(request)
        if request.query.get('role') != 'admin' or value.get('state') not in {'approved','suspended'}:
            raise web.HTTPNotFound()
        principal = text(value.get('principal'),100)
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT p.state,COALESCE(v.version,1) AS version FROM wf_providers p LEFT JOIN wf_provider_versions v ON v.principal=p.principal WHERE p.principal=?',(principal,)).fetchone()
            if not previous:raise web.HTTPNotFound()
            if 'version' in value and (type(value['version']) is not int or value['version']!=previous['version']):raise RuntimeError('profile_changed')
            if previous['state']!=value['state']:
                db.execute('UPDATE wf_providers SET state=? WHERE principal=?',(value['state'],principal))
                revision=previous['version']+1
                db.execute('INSERT OR REPLACE INTO wf_provider_versions VALUES(?,?)',(principal,revision))
                kind='approved' if value['state']=='approved' else 'suspended'
                self.store.queue.enqueue(db,f'profile:{principal}:{revision}:{kind}',principal,kind)
        return web.json_response({'ok':True})

    async def jobs(self, request):
        session,principal,role = self.actor(request)
        return web.json_response({'jobs':self.store.jobs(session,role,principal)})

    async def action(self, request):
        value = await self.body(request)
        self.limit(request,'action',100)
        session,principal,role = self.actor(request)
        self.store.action(session,principal,role,request.match_info['id'],value)
        return web.json_response({'ok':True})

    def thread(self, db, session, principal, role, identifier, provider):
        if not self.store.visible(db,session,identifier,role,principal):
            raise web.HTTPNotFound()
        if role == 'provider':
            provider = principal
        if not provider:
            raise ValueError('choose_provider')
        if not db.execute("SELECT 1 FROM wf_providers WHERE principal=? AND state='approved'",(provider,)).fetchone():
            raise web.HTTPNotFound()
        if not db.execute('SELECT 1 FROM wf_bids WHERE lead_id=? AND principal=?',(identifier,provider)).fetchone():
            raise web.HTTPNotFound()
        return provider

    async def chats(self, request):
        session,principal,role = self.actor(request)
        identifier = request.match_info['id']
        with self.leads.connect() as db:
            if not self.store.visible(db,session,identifier,role,principal):
                raise web.HTTPNotFound()
            if role == 'provider':
                providers=[{'principal':principal,'name':'Исполнитель / Provider'}]
            else:
                providers=[{'principal':r['principal'],'name':redact(json.loads(r['profile'])['name'])} for r in db.execute("SELECT b.principal,p.profile FROM wf_bids b JOIN wf_providers p ON p.principal=b.principal WHERE lead_id=? AND p.state='approved'",(identifier,))]
        # Public thread keys are stable random identifiers derived from the provider ID, not session tokens.
        return web.json_response({'threads':providers})

    async def messages(self, request):
        session,principal,role = self.actor(request)
        identifier=request.match_info['id']
        with self.leads.connect() as db:
            provider=self.thread(db,session,principal,role,identifier,request.query.get('provider'))
            values=[]
            for row in db.execute('SELECT * FROM wf_messages WHERE lead_id=? AND provider=? ORDER BY id DESC LIMIT 200',(identifier,provider)):
                if role != 'admin' and row['state'] != 'delivered' and row['sender'] != principal:
                    continue
                item={k:row[k] for k in ('id','role','body','state','created_at')}
                values.append(item)
        return web.json_response({'messages':list(reversed(values)),'notice':'Переписка доступна администратору / Administrators can read this conversation.'})

    async def message(self, request):
        value=await self.body(request)
        self.limit(request,'message',60)
        session,principal,role=self.actor(request)
        identifier=request.match_info['id']
        mutation=str(uuid.UUID(value.get('mutation_id','')))
        action=value.get('action','send')
        fingerprint=digest(json.dumps(value,sort_keys=True,ensure_ascii=False))
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            provider=self.thread(db,session,principal,role,identifier,value.get('provider'))
            old=db.execute('SELECT payload_hash FROM wf_mutations WHERE principal=? AND mutation=?',(principal,mutation)).fetchone()
            if old:
                if old[0]!=fingerprint:
                    raise ValueError('mutation_reused')
                return web.json_response({'ok':True})
            job=db.execute('SELECT * FROM wf_jobs WHERE lead_id=?',(identifier,)).fetchone()
            released=bool(job and job['released'] and job['provider']==provider)
            if action == 'join' and role == 'admin':
                until=db.execute('SELECT until_at FROM wf_presence WHERE lead_id=? AND provider=?',(identifier,provider)).fetchone()
                if not until or until[0]<time.time():
                    db.execute("INSERT INTO wf_messages(lead_id,provider,sender,role,body,state,created_at) VALUES(?,?,?,'system',?,'delivered',?)",(identifier,provider,principal,'Администратор подключился к чату / Administrator joined the conversation.',int(time.time())))
                    db.execute('INSERT OR REPLACE INTO wf_presence VALUES(?,?,?)',(identifier,provider,int(time.time())+900))
            elif action in {'approve','reject'} and role == 'admin':
                row=db.execute("SELECT * FROM wf_messages WHERE id=? AND lead_id=? AND provider=? AND state='pending'",(value.get('message_id'),identifier,provider)).fetchone()
                if not row:
                    raise LookupError('not_found')
                if action=='approve' and not released and CONTACT.search(row['body']):
                    raise ValueError('contacts_not_released')
                db.execute('UPDATE wf_messages SET state=? WHERE id=?',('delivered' if action=='approve' else 'rejected',row['id']))
                self.store.event(db,identifier,principal,role,'message_'+action)
            elif action == 'send':
                body=text(value.get('body'))
                state='pending' if not released and CONTACT.search(body) else 'delivered'
                db.execute('INSERT INTO wf_messages(lead_id,provider,sender,role,body,state,created_at) VALUES(?,?,?,?,?,?,?)',(identifier,provider,principal,role,body,state,int(time.time())))
                self.store.event(db,identifier,principal,role,'message_pending' if state=='pending' else 'message')
            else:
                raise ValueError('invalid_action')
            db.execute('INSERT INTO wf_mutations VALUES(?,?,?)',(principal,mutation,fingerprint))
        return web.json_response({'ok':True})

    async def photo(self, request):
        session,principal,role=self.actor(request)
        identifier=request.match_info['id']
        with self.leads.connect() as db:
            if not self.store.visible(db,session,identifier,role,principal):
                raise web.HTTPNotFound()
            job=db.execute('SELECT photo_approved FROM wf_jobs WHERE lead_id=?',(identifier,)).fetchone()
            if role=='provider' and (not job or not job[0]):
                raise web.HTTPNotFound()
        data=self.leads.attachment(identifier)
        if data is None:
            raise web.HTTPNotFound()
        return web.Response(body=data,content_type='image/jpeg',headers={'Content-Disposition':'inline; filename="request-photo.jpg"'})

    async def page(self, request):
        if not self.settings.estate_services_enabled:
            raise web.HTTPNotFound()
        office=request.path.startswith('/_office')
        signin=request.path=='/_office/sign-in'
        if office and not signin and not self.manager(request):
            raise web.HTTPNotFound()
        language=request.query.get('lang',request.match_info.get('lang','ru')) if office else request.match_info.get('lang','ru')
        if language not in {'ru','en','me'}:
            raise web.HTTPNotFound()
        role='admin-login' if signin else 'admin' if office else 'provider-profile' if request.path.endswith('/provider/profile') else 'provider'
        source=(Path(__file__).parent/'web/redesign/workspace.html').read_text(encoding='utf-8')
        from app.site_shell import apply_shell
        doc=source.replace('{{LANG}}',language).replace('{{ROLE}}',role)
        return web.Response(text=apply_shell(doc,language,request.path),content_type='text/html')

    async def email_code(self, request):
        return await self.issue_email_code(request, await self.body(request))

    async def issue_email_code(self, request, value):
        """One delivery operation shared by JSON and guarded HTML forms."""
        import asyncio
        self.limit(request,'email_send',5)
        if not self.settings.estate_smtp_host or not self.settings.estate_smtp_from:
            return web.json_response({'error':'email_not_configured'},status=503)
        address=text(value.get('email'),180).lower()
        if not re.fullmatch(r'[a-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,}',address):
            raise ValueError('invalid_email')
        old_token=request.cookies.get(self.cookie,'')
        if not self.portal.session(old_token):
            old_token=self.portal.create_session()
        key=digest(old_token)
        code=f'{secrets.randbelow(1000000):06d}'
        hashed=hmac.new(self.settings.bot_token.get_secret_value().encode(),(address+':'+key+':'+code).encode(),hashlib.sha256).hexdigest()
        now=int(time.time())
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT expires_at FROM wf_email_codes WHERE email=?',(address,)).fetchone()
            if old and old[0]>now+540:
                raise web.HTTPTooManyRequests(headers={'Retry-After':'60'})
            db.execute('DELETE FROM wf_email_codes WHERE session_hash=? AND email!=?',(key,address))
            db.execute('INSERT OR REPLACE INTO wf_email_codes VALUES(?,?,?,?,0)',(address,hashed,key,now+600))
        from app.mail_delivery import send_email
        def send():
            send_email(self.settings,address,'VEZDOM — код входа / sign-in code',f'Код входа / Sign-in code: {code}\nДействует 10 минут. / Valid for 10 minutes.\nЕсли вы не запрашивали код, проигнорируйте письмо. / Ignore if not requested.')
        try:
            await asyncio.to_thread(send)
        except Exception:
            with self.leads.connect() as db:
                db.execute('DELETE FROM wf_email_codes WHERE email=? AND code_hash=?',(address,hashed))
            return web.json_response({'error':'email_delivery_failed'},status=503)
        response=web.json_response({'ok':True})
        response.set_cookie(self.cookie,old_token,max_age=60*86400,secure=not self.settings.estate_demo,httponly=True,samesite='Lax',path='/')
        return response

    async def email_verify(self, request):
        return await self.verify_email_code(request, await self.body(request))

    async def verify_email_code(self, request, value):
        self.limit(request,'email_verify',20)
        address=text(value.get('email'),180).lower()
        code=text(value.get('code'),6)
        token=request.cookies.get(self.cookie,'')
        session=self.portal.session(token)
        if not session or not re.fullmatch(r'\d{6}',code):
            raise web.HTTPUnauthorized()
        key=digest(token)
        candidate=hmac.new(self.settings.bot_token.get_secret_value().encode(),(address+':'+key+':'+code).encode(),hashlib.sha256).hexdigest()
        valid=False
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM wf_email_codes WHERE email=?',(address,)).fetchone()
            if row and row['attempts']<6 and row['expires_at']>time.time() and row['session_hash']==key:
                db.execute('UPDATE wf_email_codes SET attempts=attempts+1 WHERE email=?',(address,))
                valid=hmac.compare_digest(row['code_hash'],candidate)
            if valid:
                db.execute('DELETE FROM wf_email_codes WHERE email=?',(address,))
                db.execute('INSERT OR IGNORE INTO wf_email_accounts(email,user_id) VALUES(?,?)',(address,session['telegram_id'] if value.get('link') is True else None))
                account=db.execute('SELECT id,user_id FROM wf_email_accounts WHERE email=?',(address,)).fetchone()
                user_id=account['user_id'] if account['user_id'] is not None else -account['id']
        if not valid:
            raise web.HTTPUnauthorized()
        nonce=self.portal.challenge(token)
        fresh=self.portal.login(token,nonce,{'id':user_id,'name':address},method='email')
        response=web.json_response({'ok':True})
        response.set_cookie(self.cookie,fresh,max_age=60*86400,secure=not self.settings.estate_demo,httponly=True,samesite='Lax',path='/')
        return response

    async def deliver_notifications(self, http):
        if self.settings.estate_demo:
            return
        await self.store.queue.deliver(http,self.settings)
        with self.leads.connect() as db:
            pending=[dict(r) for r in db.execute('SELECT * FROM wf_notifications WHERE delivered=0 ORDER BY id LIMIT 10')]
        for item in pending:
            try:
                async with http.post('https://api.telegram.org/bot'+self.settings.bot_token.get_secret_value()+'/sendMessage',json={'chat_id':item['chat_id'],'text':item['body']}) as response:
                    result=await response.json()
                    if not result.get('ok'):
                        continue
                with self.leads.connect() as db:
                    db.execute('UPDATE wf_notifications SET delivered=1 WHERE id=?',(item['id'],))
            except Exception:
                # Durable notice remains queued; never put credentials or messages in logs.
                break


def register_workflow(app,leads,settings,require_admin):
    runtime=WorkflowRuntime(leads,settings,require_admin)
    from app.account_entry import register_account_entry
    register_account_entry(app, runtime)
    from app.workflow_notification_api import register_notification_api
    register_notification_api(app,runtime)

    @web.middleware
    async def errors(request,handler):
        if not request.path.startswith('/api/workflow/'):
            return await handler(request)
        if not settings.estate_services_enabled:
            raise web.HTTPNotFound()
        try:
            return await handler(request)
        except LookupError:
            raise web.HTTPNotFound() from None
        except RuntimeError:
            return web.json_response({'error':'version_conflict'},status=409)
        except (ValueError,TypeError,AttributeError,InvalidOperation) as exc:
            return web.json_response({'error':str(exc)[:80] or 'invalid_request'},status=400)
    app.middlewares.append(errors)
    for method,path,handler in [
        ('GET','/api/workflow/session',runtime.session),
        ('POST','/api/workflow/admin/login',runtime.admin_login),
        ('POST','/api/workflow/admin/logout',runtime.admin_logout),
        ('POST','/api/workflow/email/code',runtime.email_code),
        ('POST','/api/workflow/email/verify',runtime.email_verify),
        ('POST','/api/workflow/provider',runtime.provider_save),
        ('GET','/api/workflow/providers',runtime.profiles),
        ('POST','/api/workflow/providers/review',runtime.profile_review),
        ('GET','/api/workflow/jobs',runtime.jobs),
        ('POST','/api/workflow/jobs/{id}/action',runtime.action),
        ('GET','/api/workflow/jobs/{id}/threads',runtime.chats),
        ('GET','/api/workflow/jobs/{id}/messages',runtime.messages),
        ('POST','/api/workflow/jobs/{id}/messages',runtime.message),
        ('GET','/api/workflow/jobs/{id}/photo',runtime.photo),
        ('GET','/_office',runtime.page),
        ('GET','/_office/sign-in',runtime.page),
        ('GET','/{lang}/provider',runtime.page),
        ('GET','/{lang}/provider/profile',runtime.page),
    ]:
        app.router.add_route(method,path,handler)
    return runtime


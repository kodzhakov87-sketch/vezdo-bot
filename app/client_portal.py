"""Private browser/Telegram sessions, request ownership and audited workflow."""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import re
import secrets
import time
from pathlib import Path

from aiohttp import web
from app.estate import validate_telegram_data
from app.customer_accounts import CustomerStore
from app.site_config import DEFAULT_COUNTRY

COOKIE = '__Host-vezdom_client'
LOCAL_COOKIE = 'vezdom_client_local'
SESSION_SECONDS = 60 * 86400
STATUSES = ('received', 'clarifying', 'searching', 'proposal', 'working', 'completed', 'waiting', 'cancelled')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def verify_telegram_login(value, bot_token, now=None):
    """Validate the official domain-linked Login Widget payload, not browser claims."""
    if not isinstance(value, dict) or not bot_token:
        raise ValueError('invalid_login')
    allowed = {'id', 'first_name', 'last_name', 'username', 'photo_url', 'auth_date', 'hash'}
    if set(value) - allowed or not {'id', 'auth_date', 'hash'} <= set(value):
        raise ValueError('invalid_login')
    if any(isinstance(v, (dict, list, bool)) or len(str(v)) > 2048 for v in value.values()):
        raise ValueError('invalid_login')
    check = '\n'.join(f'{key}={value[key]}' for key in sorted(value) if key != 'hash')
    expected = hmac.new(hashlib.sha256(bot_token.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(value['hash'])):
        raise ValueError('invalid_login')
    age = (time.time() if now is None else now) - int(value['auth_date'])
    identifier = int(value['id'])
    if age < -30 or age > 600 or identifier <= 0:
        raise ValueError('expired_login')
    return {'id': identifier, 'name': str(value.get('first_name', ''))[:100]}


class PortalStore:
    def __init__(self, leads):
        self.leads = leads
        with leads.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS portal_sessions (
                    token_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL,
                    telegram_id INTEGER, display_name TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS portal_owners (
                    lead_id TEXT PRIMARY KEY REFERENCES estate_leads(id) ON DELETE CASCADE,
                    session_hash TEXT NOT NULL, telegram_id INTEGER);
                CREATE INDEX IF NOT EXISTS portal_owners_telegram ON portal_owners(telegram_id);
                CREATE INDEX IF NOT EXISTS portal_owners_session ON portal_owners(session_hash);
                CREATE TABLE IF NOT EXISTS portal_states (
                    lead_id TEXT PRIMARY KEY REFERENCES estate_leads(id) ON DELETE CASCADE,
                    status TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS portal_events (
                    lead_id TEXT NOT NULL REFERENCES estate_leads(id) ON DELETE CASCADE,
                    version INTEGER NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL,
                    created_at INTEGER NOT NULL, actor TEXT NOT NULL,
                    mutation_id TEXT NOT NULL, PRIMARY KEY(lead_id,version),
                    UNIQUE(lead_id,mutation_id));
                CREATE TABLE IF NOT EXISTS portal_challenges (
                    nonce_hash TEXT PRIMARY KEY, session_hash TEXT NOT NULL,
                    expires_at INTEGER NOT NULL);
            ''')
        self.customers=CustomerStore(leads)
        with leads.connect() as db:
            if 'auth_method' not in {row['name'] for row in db.execute('PRAGMA table_info(portal_sessions)')}:
                db.execute("ALTER TABLE portal_sessions ADD COLUMN auth_method TEXT NOT NULL DEFAULT ''")

    @staticmethod
    def auth_method(session):
        if not session or session['telegram_id'] is None:
            return None
        return session.get('auth_method') or ('email' if session['telegram_id'] < 0 else 'telegram')

    @staticmethod
    def display_name(session):
        # Headers must not expose a full verified email as a display name.
        if not session or session['telegram_id'] is None:
            return ''
        name = session.get('display_name', '')
        return name.split('@', 1)[0][:80] if '@' in name else name[:80]

    def session(self, token):
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            return None
        with self.leads.connect() as db:
            row = db.execute('SELECT * FROM portal_sessions WHERE token_hash=? AND expires_at>?',
                             (digest(token), int(time.time()))).fetchone()
        return dict(row) if row else None

    def create_session(self):
        token = secrets.token_urlsafe(32)
        with self.leads.connect() as db:
            db.execute('DELETE FROM portal_challenges WHERE expires_at<?', (int(time.time()),))
            db.execute('DELETE FROM portal_sessions WHERE expires_at<?', (int(time.time()),))
            db.execute('INSERT INTO portal_sessions(token_hash,expires_at) VALUES(?,?)',
                       (digest(token), int(time.time()) + SESSION_SECONDS))
            self.customers.ensure(db,digest(token))
        return token

    @staticmethod
    def own(db, lead_id, owner):
        """Called in the lead INSERT transaction, never on an idempotent replay."""
        if owner:
            db.execute('INSERT INTO portal_owners VALUES(?,?,?)',
                       (lead_id, owner['token_hash'], owner['telegram_id']))
        now = int(time.time())
        db.execute('INSERT INTO portal_states(lead_id,status) VALUES(?,?)', (lead_id, 'received'))
        db.execute('INSERT INTO portal_events VALUES(?,0,?,?,?, ?,?)',
                   (lead_id, 'received', '', now, 'system', 'created'))

    def challenge(self, token):
        nonce = secrets.token_urlsafe(32)
        with self.leads.connect() as db:
            db.execute('INSERT INTO portal_challenges VALUES(?,?,?)',
                       (digest(nonce), digest(token), int(time.time()) + 600))
        return nonce

    def login(self, old_token, nonce, user, method='telegram'):
        if method not in {'telegram', 'email'}:
            raise ValueError('invalid_login_method')
        new_token = secrets.token_urlsafe(32)
        old_hash, new_hash = digest(old_token), digest(new_token)
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            challenge = db.execute('SELECT 1 FROM portal_challenges WHERE nonce_hash=? AND session_hash=? AND expires_at>?',
                                   (digest(nonce), old_hash, int(time.time()))).fetchone()
            session = db.execute('SELECT * FROM portal_sessions WHERE token_hash=? AND expires_at>?',
                                 (old_hash, int(time.time()))).fetchone()
            if not challenge or not session:
                raise ValueError('expired_challenge')
            db.execute('DELETE FROM portal_challenges WHERE session_hash=?', (old_hash,))
            db.execute('INSERT INTO portal_sessions(token_hash,expires_at,telegram_id,display_name,auth_method) VALUES(?,?,?,?,?)',
                       (new_hash, int(time.time()) + SESSION_SECONDS, user['id'], user.get('name', '')[:100], method))
            self.customers.claim(db,old_hash,new_hash,user['id'],session['telegram_id'] is None)
            # Only this browser's anonymous requests can be claimed. A different
            # signed-in person's requests are never moved to the new identity.
            if session['telegram_id'] is None:
                db.execute('UPDATE portal_owners SET session_hash=?,telegram_id=? WHERE session_hash=? AND telegram_id IS NULL',
                           (new_hash, user['id'], old_hash))
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rental_bookings'").fetchone():
                    db.execute('UPDATE rental_bookings SET session_hash=?,user_id=? WHERE session_hash=? AND user_id IS NULL',
                               (new_hash,user['id'],old_hash))
            db.execute('DELETE FROM portal_sessions WHERE token_hash=?', (old_hash,))
        return new_token

    def logout(self, token):
        with self.leads.connect() as db:
            db.execute('DELETE FROM portal_sessions WHERE token_hash=?', (digest(token),))
            db.execute('DELETE FROM portal_challenges WHERE session_hash=?', (digest(token),))

    def requests(self, session=None, manager=False):
        if not manager and not session:
            return []
        where = '' if manager else 'AND (o.session_hash=? OR (o.telegram_id IS NOT NULL AND o.telegram_id=?))'
        args = [] if manager else [session['token_hash'], session['telegram_id']]
        with self.leads.connect() as db:
            rows = db.execute('''SELECT l.id,l.created_at,l.payload,s.status,s.version
                FROM estate_leads l LEFT JOIN portal_owners o ON o.lead_id=l.id
                LEFT JOIN portal_states s ON s.lead_id=l.id
                WHERE json_extract(l.payload,'$.platform')='services' ''' + where +
                ' ORDER BY l.created_at DESC,l.id DESC LIMIT 100', args).fetchall()
            result = []
            for row in rows:
                data = json.loads(row['payload'])
                events = [dict(e) for e in db.execute('SELECT version,status,note,created_at FROM portal_events WHERE lead_id=? ORDER BY version', (row['id'],))]
                if not events:
                    events = [dict(version=0, status='received', note='', created_at=row['created_at'])]
                item = dict(id=row['id'], created_at=row['created_at'], status=row['status'] or 'received',
                            version=row['version'] or 0, category=data['category'], role=data['role'],
                            city=data['answers']['city'], message=data['answers']['message'], country=data.get('country',DEFAULT_COUNTRY),
                            events=events, photo=bool(data.get('attachment')))
                if manager:
                    item['answers'] = data['answers']
                    item['language'] = data['language']
                result.append(item)
        return result

    def owns(self, session, lead_id):
        if not session:
            return False
        with self.leads.connect() as db:
            return db.execute('SELECT 1 FROM portal_owners WHERE lead_id=? AND (session_hash=? OR (telegram_id IS NOT NULL AND telegram_id=?))',
                              (lead_id, session['token_hash'], session['telegram_id'])).fetchone() is not None

    def update(self, lead_id, value, actor):
        import uuid
        status, note, version, mutation = (value.get(k) for k in ['status', 'note', 'version', 'mutation_id'])
        if status not in STATUSES or not isinstance(note, str) or len(note) > 1000 or '\x00' in note:
            raise ValueError('invalid_status_or_note')
        if type(version) is not int or version < 0:
            raise ValueError('invalid_version')
        uuid.UUID(mutation)
        note = note.strip()
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            lead = db.execute("SELECT created_at FROM estate_leads WHERE id=? AND json_extract(payload,'$.platform')='services'", (lead_id,)).fetchone()
            if not lead:
                raise LookupError('not_found')
            state = db.execute('SELECT * FROM portal_states WHERE lead_id=?', (lead_id,)).fetchone()
            if not state:
                db.execute('INSERT INTO portal_states(lead_id,status) VALUES(?,?)', (lead_id, 'received'))
                db.execute('INSERT INTO portal_events VALUES(?,0,?,?,?,?,?)', (lead_id, 'received', '', lead['created_at'], 'system', 'created'))
                state = {'status': 'received', 'version': 0}
            previous = db.execute('SELECT status,note,version FROM portal_events WHERE lead_id=? AND mutation_id=?', (lead_id, mutation)).fetchone()
            if previous:
                if previous['status'] != status or previous['note'] != note:
                    raise ValueError('mutation_reused')
                return previous['version']
            if state['version'] != version:
                raise RuntimeError('version_conflict')
            version += 1
            db.execute('UPDATE portal_states SET status=?,version=? WHERE lead_id=?', (status, version, lead_id))
            db.execute('INSERT INTO portal_events VALUES(?,?,?,?,?,?,?)', (lead_id, version, status, note, int(time.time()), actor, mutation))
        return version


def register_portal(app, leads, settings, require_admin, portal, workflow=None):
    original_admin = require_admin
    def require_admin(request):
        if workflow and workflow.manager(request):
            return
        original_admin(request)
    cookie_name = LOCAL_COOKIE if settings.estate_demo else COOKIE
    def current(request):
        return portal.session(request.cookies.get(cookie_name, ''))

    def write_guard(request):
        if request.headers.get('X-VEZDOM-Request') != '1':
            raise web.HTTPForbidden()
        from urllib.parse import urlparse
        parsed = urlparse(settings.estate_public_url)
        origin = parsed.scheme + '://' + parsed.netloc if parsed.netloc else f'{request.scheme}://{request.host}'
        if request.headers.get('Origin') not in {None, origin}:
            raise web.HTTPForbidden()

    def set_cookie(response, token):
        response.set_cookie(cookie_name, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=not settings.estate_demo, samesite='Lax', path='/')

    attempts = {}
    def login_limit(request):
        # Authentication attempts are bounded even without a browser session.
        now = time.monotonic()
        key = request.remote or ''
        if settings.estate_trust_local_proxy and key in {'127.0.0.1', '::1'}:
            key = request.headers.get('X-Real-IP', key)[:64]
        if len(attempts) > 5000:
            for ip in list(attempts):
                if attempts[ip][0] < now - 600:
                    del attempts[ip]
        start, count = attempts.get(key, (now, 0))
        if start < now - 600:
            start, count = now, 0
        attempts[key] = (start, count + 1)
        if count >= 20:
            raise web.HTTPTooManyRequests(headers={'Retry-After': '600'})

    async def session(request):
        user = current(request)
        admins = {int(x.strip()) for x in settings.admin_ids.split(',') if x.strip()}
        return web.json_response({'authenticated': bool(user and user['telegram_id'] is not None),
                                  'auth_method': portal.auth_method(user),
                                  'browser_session': bool(user),
                                  'name': portal.display_name(user),
                                  'manager': workflow.manager(request) if workflow else bool(user and user['telegram_id'] in admins),
                                  'demo': settings.estate_demo,
                                  'bot_id': int(settings.bot_token.get_secret_value().split(':')[0]) if settings.bot_token.get_secret_value() else 0})

    async def challenge(request):
        write_guard(request)
        login_limit(request)
        token = request.cookies.get(cookie_name, '')
        if not portal.session(token):
            token = portal.create_session()
        response = web.json_response({'nonce': portal.challenge(token)})
        set_cookie(response, token)
        return response

    async def login(request):
        write_guard(request)
        login_limit(request)
        if request.content_length and request.content_length > 16000:
            raise web.HTTPRequestEntityTooLarge(max_size=16000, actual_size=request.content_length)
        try:
            data = await request.json()
            if data.get('init_data'):
                raw = data['init_data']
                if not isinstance(raw, str) or len(raw) > 12000:
                    raise ValueError()
                verified = validate_telegram_data(raw, settings.bot_token.get_secret_value())
                user = {'id': verified['id'], 'name': verified.get('first_name', '')}
            else:
                user = verify_telegram_login(data.get('user'), settings.bot_token.get_secret_value())
            nonce = data.get('nonce')
            if not isinstance(nonce, str) or len(nonce) > 100:
                raise ValueError()
            token = portal.login(request.cookies.get(cookie_name, ''), nonce, user)
        except (ValueError, KeyError, TypeError, AttributeError):
            return web.json_response({'error': 'invalid_login'}, status=401)
        response = web.json_response({'ok': True})
        set_cookie(response, token)
        return response

    async def logout(request):
        write_guard(request)
        portal.logout(request.cookies.get(cookie_name, ''))
        response = web.json_response({'ok': True})
        response.del_cookie(cookie_name, path='/', secure=not settings.estate_demo, httponly=True, samesite='Lax')
        return response

    async def requests(request):
        return web.json_response({'requests': portal.requests(current(request))})

    async def manager_requests(request):
        require_admin(request)
        return web.json_response({'requests': portal.requests(manager=True)})

    async def change(request):
        write_guard(request)
        require_admin(request)
        if request.content_length and request.content_length > 8000:
            raise web.HTTPBadRequest()
        try:
            user = current(request)
            actor = str(user['telegram_id']) if user else 'demo'
            if not user and request.headers.get('Authorization', '').startswith('Telegram '):
                actor = str(validate_telegram_data(request.headers['Authorization'][len('Telegram '):], settings.bot_token.get_secret_value())['id'])
            version = portal.update(request.match_info['id'], await request.json(), actor)
        except LookupError:
            raise web.HTTPNotFound()
        except (ValueError, TypeError, AttributeError):
            return web.json_response({'error': 'invalid_update'}, status=400)
        except RuntimeError:
            return web.json_response({'error': 'version_conflict'}, status=409)
        return web.json_response({'version': version})

    async def photo(request):
        identifier = request.match_info['id']
        if not portal.owns(current(request), identifier):
            try:
                require_admin(request)
            except (web.HTTPUnauthorized, web.HTTPForbidden):
                raise web.HTTPNotFound()
        data = leads.attachment(identifier)
        if data is None:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type='image/jpeg', headers={'Content-Disposition': 'inline; filename="request-photo.jpg"'})

    async def page(request):
        language = request.match_info['lang']
        if language not in {'ru', 'en', 'me'} or not settings.estate_services_enabled:
            raise web.HTTPNotFound()
        manager = request.match_info['section'] == 'manager'
        if manager and workflow and not workflow.manager(request):
            raise web.HTTPNotFound()
        labels = {'ru': ['Мой кабинет', 'Заявки клиентов', 'На главную', 'Загружаем заявки…'],
                  'en': ['My account', 'Customer requests', 'Home', 'Loading requests…'],
                  'me': ['Moj nalog', 'Zahtjevi klijenata', 'Početna', 'Učitavanje zahtjeva…']}[language]
        title = labels[1 if manager else 0]
        doc = (Path(__file__).parent/'web/redesign/portal.html').read_text(encoding='utf-8')
        for key, value in {'LANG': language, 'HTML_LANG': 'cnr-Latn' if language == 'me' else language,
                           'TITLE': title, 'HOME': labels[2], 'LOADING': labels[3],
                           'MODE': 'manager' if manager else 'client', 'SECTION': 'manager' if manager else 'requests'}.items():
            doc = doc.replace('{{'+key+'}}', html.escape(value, quote=True))
        from app.site_shell import apply_shell
        doc=apply_shell(doc,language,request.path)
        return web.Response(text=doc, content_type='text/html', headers={
            'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Robots-Tag': 'noindex, nofollow, noarchive'})

    app.router.add_get('/api/portal/session', session)
    app.router.add_post('/api/portal/challenge', challenge)
    app.router.add_post('/api/portal/login', login)
    app.router.add_post('/api/portal/logout', logout)
    app.router.add_get('/api/portal/requests', requests)
    app.router.add_get('/api/portal/requests/{id}/photo', photo)
    app.router.add_get('/api/admin/requests', manager_requests)
    app.router.add_post('/api/admin/requests/{id}/status', change)
    app.router.add_get('/{lang}/{section:requests|manager}', page)

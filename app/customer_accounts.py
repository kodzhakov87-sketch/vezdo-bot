"""Stable customer numbers, verified account links and private CRM records.

Names, phone numbers and email strings supplied in a request are never identity
proof. Only the existing verified login flow can merge a browser's own requests.
"""
import html
import json
import time
from pathlib import Path
from aiohttp import web
from app.site_config import DEFAULT_COUNTRY


class CustomerStore:
    def __init__(self, leads):
        self.leads=leads
        with leads.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS customers (
              id INTEGER PRIMARY KEY AUTOINCREMENT, created_at INTEGER NOT NULL,
              name TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '',
              reminder_consent INTEGER NOT NULL DEFAULT 0, consent_at INTEGER,
              profile_updated_at INTEGER,
              merged_into INTEGER REFERENCES customers(id));
            CREATE TABLE IF NOT EXISTS customer_links (
              identity TEXT PRIMARY KEY, customer INTEGER NOT NULL REFERENCES customers(id));
            CREATE TABLE IF NOT EXISTS customer_sources (
              kind TEXT NOT NULL, source_id TEXT NOT NULL, customer INTEGER NOT NULL REFERENCES customers(id),
              PRIMARY KEY(kind,source_id));
            CREATE INDEX IF NOT EXISTS customer_sources_customer ON customer_sources(customer);
            CREATE TABLE IF NOT EXISTS customer_consents (
              id INTEGER PRIMARY KEY AUTOINCREMENT, customer INTEGER NOT NULL REFERENCES customers(id),
              accepted INTEGER NOT NULL, created_at INTEGER NOT NULL, actor TEXT NOT NULL);
            ''')
            db.execute('BEGIN IMMEDIATE')
            # Existing owners are authoritative even if their browser session expired.
            for r in db.execute('SELECT o.*,l.payload FROM portal_owners o JOIN estate_leads l ON l.id=o.lead_id').fetchall():
                payload=json.loads(r['payload'])
                if payload.get('role')=='client':self.capture(db,'service',r['lead_id'],dict(r),payload.get('answers',{}))
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rental_bookings'").fetchone():
                for r in db.execute("SELECT * FROM rental_bookings WHERE state!='blocked'").fetchall():
                    self.capture(db,'rental',r['id'],{'token_hash':r['session_hash'],'telegram_id':r['user_id']},dict(r))

    @staticmethod
    def number(identifier):return f'VZ-C{identifier:06d}'

    def ensure(self,db,session_hash,user_id=None):
        browser='s:'+session_hash
        identity='u:'+str(user_id) if user_id is not None else browser
        row=db.execute('SELECT customer FROM customer_links WHERE identity=?',(identity,)).fetchone()
        if row:
            customer=row[0]
        else:
            old=db.execute('SELECT customer FROM customer_links WHERE identity=?',(browser,)).fetchone()
            # Reuse a guest number only when it has never been linked to another account.
            available=old and not db.execute("SELECT 1 FROM customer_links WHERE customer=? AND identity LIKE 'u:%'",(old[0],)).fetchone()
            customer=old[0] if available else db.execute('INSERT INTO customers(created_at) VALUES(?)',(int(time.time()),)).lastrowid
            db.execute('INSERT INTO customer_links VALUES(?,?)',(identity,customer))
        db.execute('INSERT OR IGNORE INTO customer_links VALUES(?,?)',(browser,customer))
        return customer

    def claim(self,db,old_hash,new_hash,user_id,was_anonymous):
        old=self.ensure(db,old_hash) if was_anonymous else None
        existing=db.execute('SELECT customer FROM customer_links WHERE identity=?',('u:'+str(user_id),)).fetchone()
        if existing:target=existing[0]
        elif was_anonymous:
            target=old;db.execute('INSERT INTO customer_links VALUES(?,?)',('u:'+str(user_id),target))
        else:target=self.ensure(db,new_hash,user_id)
        if was_anonymous and old!=target:self.merge(db,old,target)
        db.execute('INSERT OR REPLACE INTO customer_links VALUES(?,?)',('s:'+new_hash,target))
        return target

    def merge(self,db,source,target):
        if source==target:return
        db.execute('UPDATE customer_sources SET customer=? WHERE customer=?',(target,source))
        db.execute('UPDATE customer_links SET customer=? WHERE customer=?',(target,source))
        # Never silently opt an existing account into reminders during a merge.
        row=db.execute('SELECT name,contact,city FROM customers WHERE id=?',(source,)).fetchone()
        for index,column in enumerate(('name','contact','city')):
            db.execute('UPDATE customers SET '+column+'=CASE WHEN '+column+"='' AND profile_updated_at IS NULL THEN ? ELSE "+column+' END WHERE id=?',(row[index],target))
        db.execute('UPDATE customers SET merged_into=? WHERE id=?',(target,source))

    def capture(self,db,kind,source_id,owner,answers):
        if not owner:return None
        token=owner.get('token_hash',owner.get('session_hash'))
        if not token:return None
        user_id=owner.get('telegram_id')
        customer=self.ensure(db,token,user_id)
        db.execute('INSERT OR IGNORE INTO customer_sources VALUES(?,?,?)',(kind,source_id,customer))
        for column in ('name','contact','city'):
            value=str(answers.get(column,'') or '')[:180]
            db.execute('UPDATE customers SET '+column+'=CASE WHEN '+column+"='' AND profile_updated_at IS NULL THEN ? ELSE "+column+' END WHERE id=?',(value,customer))
        return self.number(customer)

    def for_source(self,db,kind,source_id):
        r=db.execute('SELECT customer FROM customer_sources WHERE kind=? AND source_id=?',(kind,source_id)).fetchone()
        return self.number(r[0]) if r else None

    def record(self,db,identifier,details=False):
        row=db.execute('SELECT * FROM customers WHERE id=?',(identifier,)).fetchone()
        if not row:raise LookupError()
        if row['merged_into'] is not None:return self.record(db,row['merged_into'],details)
        profile=dict(row);profile['number']=self.number(identifier);profile.pop('merged_into',None)
        sources=[dict(r) for r in db.execute('SELECT kind,source_id FROM customer_sources WHERE customer=?',(identifier,))]
        profile['service_count']=sum(s['kind']=='service' for s in sources)
        profile['rental_count']=sum(s['kind']=='rental' for s in sources)
        profile['aliases']=[self.number(r[0]) for r in db.execute('SELECT id FROM customers WHERE merged_into=?',(identifier,))]
        if details:
            services=[];rentals=[];contacts={profile['contact']} if profile['contact'] else set()
            for s in sources:
                if s['kind']=='service':
                    r=db.execute('SELECT l.id,l.created_at,l.payload,COALESCE(j.phase,p.status,\'received\') AS status FROM estate_leads l LEFT JOIN wf_jobs j ON j.lead_id=l.id LEFT JOIN portal_states p ON p.lead_id=l.id WHERE l.id=?',(s['source_id'],)).fetchone()
                    if r:
                        entry=dict(r);entry['request']=json.loads(entry.pop('payload'));entry['request'].setdefault('country',DEFAULT_COUNTRY);services.append(entry)
                        contact=entry['request'].get('answers',{}).get('contact')
                        if contact:contacts.add(contact)
                else:
                    r=db.execute('SELECT b.id,b.created_at,b.start,b.end,b.state,b.name,b.contact,b.note,b.total,c.title,p.name AS company FROM rental_bookings b JOIN rental_cars c ON c.id=b.car JOIN rental_companies p ON p.id=b.company WHERE b.id=?',(s['source_id'],)).fetchone()
                    if r:rentals.append(dict(r));contacts.add(r['contact'])
            profile.update(services=services,rentals=rentals,contacts=sorted(c for c in contacts if c),aliases=[self.number(r[0]) for r in db.execute('SELECT id FROM customers WHERE merged_into=?',(identifier,))])
        return profile

    def profile(self,session):
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            identifier=self.ensure(db,session['token_hash'],session['telegram_id'])
            return self.record(db,identifier)


def register_customers(app,leads,settings,workflow,rentals):
    store=leads.portal.customers
    @web.middleware
    async def errors(request,handler):
        if not request.path.startswith('/api/customer/'):return await handler(request)
        try:return await handler(request)
        except (ValueError,TypeError,AttributeError):return web.json_response({'error':'invalid_profile'},status=400)
    app.middlewares.append(errors)
    async def profile(request):
        session=workflow.current(request)
        if not session:raise web.HTTPUnauthorized()
        result=store.profile(session);result['signed']=session['telegram_id'] is not None
        return web.json_response(result)

    async def save(request):
        value=await workflow.body(request);workflow.limit(request,'customer_profile',30)
        session=workflow.current(request)
        if not session or session['telegram_id'] is None:raise web.HTTPUnauthorized()
        from app.service_workflow import text
        clean={key:text(value.get(key,''),180,False) for key in ('name','contact','city')}
        consent=value.get('reminder_consent')
        if not isinstance(consent,bool):raise web.HTTPBadRequest()
        with leads.connect() as db:
            db.execute('BEGIN IMMEDIATE');identifier=store.ensure(db,session['token_hash'],session['telegram_id'])
            before=db.execute('SELECT reminder_consent FROM customers WHERE id=?',(identifier,)).fetchone()[0]
            now=int(time.time())
            db.execute('UPDATE customers SET name=?,contact=?,city=?,reminder_consent=?,consent_at=?,profile_updated_at=? WHERE id=?',(clean['name'],clean['contact'],clean['city'],int(consent),now,now,identifier))
            if before!=consent:db.execute('INSERT INTO customer_consents(customer,accepted,created_at,actor) VALUES(?,?,?,?)',(identifier,int(consent),now,'u:'+str(session['telegram_id'])))
        return web.json_response({'ok':True})

    async def registry(request):
        if not workflow.manager(request):raise web.HTTPNotFound()
        with leads.connect() as db:
            rows=db.execute("SELECT id FROM customers WHERE merged_into IS NULL AND (name!='' OR contact!='' OR EXISTS(SELECT 1 FROM customer_sources WHERE customer=customers.id)) ORDER BY id DESC LIMIT 500").fetchall()
            return web.json_response({'customers':[store.record(db,r['id']) for r in rows]})

    async def detail(request):
        if not workflow.manager(request):raise web.HTTPNotFound()
        number=request.match_info['number']
        import re
        if not re.fullmatch(r'VZ-C\d{6,}',number):raise web.HTTPNotFound()
        try:
            with leads.connect() as db:return web.json_response(store.record(db,int(number[4:]),True))
        except LookupError:raise web.HTTPNotFound() from None

    async def roles(request):
        session=workflow.current(request);company=rentals.company(request)
        provider=workflow.store.provider(workflow.store.principal(session)) if session and session['telegram_id'] is not None else None
        allowed={'client':True,'provider':bool(provider),'company':bool(company),'admin':workflow.manager(request)}
        if request.query.get('version') != '2':
            return web.json_response(allowed)
        from app.site_config import route, LANGUAGES
        language=request.query.get('lang','ru')
        if language not in LANGUAGES:raise web.HTTPBadRequest()
        signed=bool(session and session['telegram_id'] is not None)
        return web.json_response({**allowed,'authenticated':signed,
            'auth_method':workflow.portal.auth_method(session),
            'display_name':workflow.portal.display_name(session),
            'roles':[key for key,value in allowed.items() if value],
            'provider_state':provider['state'] if provider else None,
            'destinations':{key:route({'client':'customer','provider':'provider','company':'rental_company','admin':'office'}[key],language) for key,value in allowed.items() if value},
            'email_available':bool(settings.estate_smtp_host and settings.estate_smtp_from)})

    async def page(request):
        if not workflow.manager(request):raise web.HTTPNotFound()
        doc=(Path(__file__).parent/'web/redesign/customers.html').read_text(encoding='utf-8')
        from app.site_shell import apply_shell
        language=request.query.get('lang','ru')
        if language not in {'ru','en','me'}:raise web.HTTPNotFound()
        return web.Response(text=apply_shell(doc,language,request.path),content_type='text/html',headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex,nofollow,noarchive'})

    app.router.add_get('/api/customer/profile',profile)
    app.router.add_post('/api/customer/profile',save)
    app.router.add_get('/api/customer/registry',registry)
    app.router.add_get('/api/customer/registry/{number}',detail)
    app.router.add_get('/api/cabinets',roles)
    app.router.add_get('/_office/customers',page)

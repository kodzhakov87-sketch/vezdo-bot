"""Durable, bounded operational delivery. Enqueue within the business transaction."""
import asyncio
import json
import time
import uuid

from app.site_config import DEFAULT_COUNTRY, LANGUAGES, country_copy, route
from app.mail_delivery import send_email

TITLES={
 'ru':{'publication':'Новая подходящая заявка','update':'В заявке есть обновление','approved':'Профиль исполнителя одобрен','suspended':'Доступ исполнителя приостановлен','review':'Профиль отправлен на проверку'},
 'en':{'publication':'New matching request','update':'Your request has an update','approved':'Provider profile approved','suspended':'Provider access suspended','review':'Profile submitted for review'},
 'me':{'publication':'Novi odgovarajući zahtjev','update':'Zahtjev je ažuriran','approved':'Profil izvođača je odobren','suspended':'Pristup izvođača je obustavljen','review':'Profil je poslat na provjeru'},
}


class NotificationQueue:
    def __init__(self,workflow):
        self.workflow=workflow
        self.leads=workflow.leads
        self.email_available=False
        self.manager_email_enabled=False
        self.manager_email=''
        with self.leads.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS wf_notice_preferences (
                    principal TEXT PRIMARY KEY, telegram INTEGER NOT NULL DEFAULT 0,
                    email INTEGER NOT NULL DEFAULT 0, address TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'ru', updated_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_notice_telegram (
                    principal TEXT PRIMARY KEY, user_id INTEGER UNIQUE NOT NULL, confirmed_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_notice_links (
                    token_hash TEXT PRIMARY KEY, principal TEXT NOT NULL, expires_at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS wf_provider_versions (
                    principal TEXT PRIMARY KEY REFERENCES wf_providers(principal), version INTEGER NOT NULL);
                INSERT OR IGNORE INTO wf_provider_versions SELECT principal,1 FROM wf_providers;
                CREATE TABLE IF NOT EXISTS wf_delivery (
                    id TEXT PRIMARY KEY, event_key TEXT NOT NULL, principal TEXT NOT NULL, channel TEXT NOT NULL,
                    kind TEXT NOT NULL, lead_id TEXT, payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0, next_at INTEGER NOT NULL, lease_until INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL,
                    UNIQUE(event_key,principal,channel));
                CREATE INDEX IF NOT EXISTS wf_delivery_due ON wf_delivery(state,next_at,lease_until);
                CREATE TABLE IF NOT EXISTS wf_bid_origins (
                    lead_id TEXT NOT NULL, principal TEXT NOT NULL, source TEXT NOT NULL,
                    created_at INTEGER NOT NULL, PRIMARY KEY(lead_id,principal));
            ''')

    def channels(self,db,principal):
        identity=db.execute('SELECT telegram_id FROM wf_identities WHERE principal=?',(principal,)).fetchone()
        if not identity:return {'telegram':None,'emails':[]}
        user=identity[0]
        telegram=db.execute('SELECT user_id FROM wf_notice_telegram WHERE principal=? AND user_id=?',(principal,user)).fetchone()
        emails=[r[0] for r in db.execute('SELECT email FROM wf_email_accounts WHERE user_id=? OR (id=? AND user_id IS NULL) ORDER BY id DESC',(user,-user if user<0 else 0))]
        return {'telegram':telegram[0] if telegram else None,'emails':emails}

    def preferences(self,db,principal):
        row=db.execute('SELECT * FROM wf_notice_preferences WHERE principal=?',(principal,)).fetchone()
        return dict(row) if row else dict(principal=principal,telegram=0,email=0,address='',language='ru')

    def principal_for_user(self,db,user):
        db.execute('INSERT OR IGNORE INTO wf_identities VALUES(?,?)',(user,'u:'+uuid.uuid4().hex))
        return db.execute('SELECT principal FROM wf_identities WHERE telegram_id=?',(user,)).fetchone()[0]

    def enqueue(self,db,event_key,principal,kind,lead_id=None,payload=None):
        prefs=self.preferences(db,principal);channels=self.channels(db,principal)
        data={**(payload or {}),'language':prefs['language']}
        for channel in ['telegram','email']:
            if not prefs[channel]:continue
            if channel=='telegram' and not channels['telegram']:continue
            if channel=='email' and (not self.email_available or prefs['address'] not in channels['emails']):continue
            now=int(time.time())
            db.execute('INSERT OR IGNORE INTO wf_delivery(id,event_key,principal,channel,kind,lead_id,payload,next_at,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                (uuid.uuid4().hex,event_key,principal,channel,kind,lead_id,json.dumps(data,ensure_ascii=False),now,now))

    def matches(self,db,principal,lead_id,payload):
        row=db.execute('SELECT profile,state FROM wf_providers WHERE principal=?',(principal,)).fetchone()
        if not row or row['state']!='approved' or self.workflow.provider_owns(db,principal,lead_id):return False
        profile=json.loads(row['profile'])
        return payload['category'] in profile.get('categories',[]) and payload.get('country',DEFAULT_COUNTRY)==profile.get('country',DEFAULT_COUNTRY)

    def manager_recipient(self,db):
        if not self.manager_email_enabled or not self.email_available or not self.manager_email:return None
        row=db.execute('SELECT 1 FROM wf_email_accounts WHERE email=?',(self.manager_email,)).fetchone()
        return self.manager_email if row else None

    def manager_notice(self,db,event_key,kind,lead_id=None):
        if not self.manager_recipient(db):return
        now=int(time.time())
        db.execute('INSERT OR IGNORE INTO wf_delivery(id,event_key,principal,channel,kind,lead_id,payload,next_at,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
            (uuid.uuid4().hex,event_key,'office-email','email',kind,lead_id,json.dumps({'audience':'admin','language':'ru'}),now,now))

    def publication(self,db,lead_id,job,payload):
        if payload['category']=='other':return
        # Snapshot only reviewed fields. No original answers, addresses or attachments.
        data={key:job[key] for key in ['public_summary','public_city','public_timing','publication_version']}
        data['country']=payload.get('country',DEFAULT_COUNTRY)
        for row in db.execute("SELECT principal FROM wf_providers WHERE state='approved'").fetchall():
            if self.matches(db,row[0],lead_id,payload):
                self.enqueue(db,f'publication:{lead_id}:{job["publication_version"]}',row[0],'publication',lead_id,data)

    def refresh_publication(self,db,lead_id,job):
        for row in db.execute("SELECT id,payload FROM wf_delivery WHERE lead_id=? AND kind='publication' AND state='pending'",(lead_id,)).fetchall():
            data=json.loads(row['payload'])
            data.update({key:job[key] for key in ['public_summary','public_city','public_timing','publication_version']})
            db.execute('UPDATE wf_delivery SET payload=? WHERE id=?',(json.dumps(data,ensure_ascii=False),row['id']))

    def updates(self,db,lead_id,action):
        event=db.execute('SELECT max(id) FROM wf_events WHERE lead_id=?',(lead_id,)).fetchone()[0]
        key=f'update:{lead_id}:{event}'
        self.manager_notice(db,key,'update',lead_id)
        owner=db.execute('SELECT telegram_id FROM portal_owners WHERE lead_id=?',(lead_id,)).fetchone()
        owner_principal=self.principal_for_user(db,owner[0]) if owner and owner[0] is not None else None
        if owner_principal:
            prefs=db.execute('SELECT 1 FROM wf_notice_preferences WHERE principal=?',(owner_principal,)).fetchone()
            if prefs:self.enqueue(db,key,owner_principal,'update',lead_id,{'audience':'client'})
            elif owner[0]>0:
                # Preserve the previously existing owner Telegram notice until preferences are chosen.
                db.execute('INSERT INTO wf_notifications(chat_id,body) VALUES(?,?)',(owner[0],f'VEZDOM · {lead_id}\n{TITLES["ru"]["update"]} / {TITLES["en"]["update"]}\nhttps://vezdom.com'+route('customer','ru')+'#wf-request-'+lead_id))
        for row in db.execute('SELECT DISTINCT principal FROM wf_bids WHERE lead_id=?',(lead_id,)).fetchall():
            if row[0]!=owner_principal:self.enqueue(db,key,row[0],'update',lead_id,{'audience':'provider'})

    def allowed(self,db,item):
        if item['principal']=='office-email':return self.manager_recipient(db)
        principal=item['principal'];prefs=self.preferences(db,principal);channels=self.channels(db,principal)
        if not prefs[item['channel']]:return None
        recipient=channels['telegram'] if item['channel']=='telegram' else prefs['address'] if prefs['address'] in channels['emails'] else None
        if not recipient:return None
        if item['channel']=='email' and not self.email_available:return None
        if item['kind'] in {'approved','suspended','review'}:
            row=db.execute('SELECT state FROM wf_providers WHERE principal=?',(principal,)).fetchone()
            expected={'approved':'approved','suspended':'suspended','review':'pending'}[item['kind']]
            return recipient if row and row[0]==expected else None
        lead=db.execute('SELECT payload FROM estate_leads WHERE id=?',(item['lead_id'],)).fetchone()
        if not lead:return None
        payload=json.loads(lead[0]);job=db.execute('SELECT * FROM wf_jobs WHERE lead_id=?',(item['lead_id'],)).fetchone()
        data=json.loads(item['payload'])
        if item['kind']=='publication':
            if not job or not job['published'] or job['phase']!='searching' or payload['category']=='other' or not self.matches(db,principal,item['lead_id'],payload):return None
        elif data.get('audience')=='provider':
            if not self.matches(db,principal,item['lead_id'],payload):return None
            if not db.execute('SELECT 1 FROM wf_bids WHERE lead_id=? AND principal=?',(item['lead_id'],principal)).fetchone():return None
        else:
            identity=db.execute('SELECT telegram_id FROM wf_identities WHERE principal=?',(principal,)).fetchone()
            if not identity or not db.execute('SELECT 1 FROM portal_owners WHERE lead_id=? AND telegram_id=?',(item['lead_id'],identity[0])).fetchone():return None
        return recipient

    def render(self,item):
        data=json.loads(item['payload']);language=data.get('language','ru')
        if language not in LANGUAGES:language='ru'
        title=TITLES[language][item['kind']]
        body='VEZDOM · '+title
        if item['lead_id']:
            body+='\n#'+item['lead_id']
        if item['kind']=='publication':
            body+='\n'+country_copy(language,data['country'])['name']+' · '+data['public_city']+'\n'+data['public_summary']
            if data['public_timing']:body+='\n'+data['public_timing']
        destination='office' if data.get('audience')=='admin' else 'provider' if item['kind']!='update' or data.get('audience')=='provider' else 'customer'
        body+='\nhttps://vezdom.com'+route(destination,language)
        if item['lead_id']:body+='#wf-request-'+item['lead_id']
        return title,body

    async def deliver(self,http,settings):
        now=int(time.time());claimed=[]
        with self.leads.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("SELECT * FROM wf_delivery WHERE (state='pending' AND next_at<=?) OR (state='sending' AND lease_until<=?) ORDER BY created_at,id LIMIT 3",(now,now)).fetchall()
            for row in rows:
                item=dict(row)
                if item['attempts']>=5:
                    db.execute("UPDATE wf_delivery SET state='failed',last_error='delivery_unknown_after_restart' WHERE id=?",(item['id'],));continue
                recipient=self.allowed(db,item)
                if not recipient:
                    db.execute("UPDATE wf_delivery SET state='skipped',last_error='access_or_preference_changed' WHERE id=?",(item['id'],));continue
                db.execute("UPDATE wf_delivery SET state='sending',attempts=attempts+1,lease_until=? WHERE id=?",(now+120,item['id']))
                item['attempts']+=1;item['recipient']=recipient;claimed.append(item)
        async def send(item):
            error=''
            try:
                # Recheck immediately before transport, including a changed preference/profile.
                with self.leads.connect() as db:recipient=self.allowed(db,item)
                if not recipient:
                    with self.leads.connect() as db:db.execute("UPDATE wf_delivery SET state='skipped',last_error='access_or_preference_changed' WHERE id=?",(item['id'],))
                    return
                subject,body=self.render(item)
                if item['channel']=='email':
                    await asyncio.to_thread(send_email,settings,recipient,'VEZDOM · '+subject,body)
                else:
                    async with http.post('https://api.telegram.org/bot'+settings.bot_token.get_secret_value()+'/sendMessage',json={'chat_id':recipient,'text':body,'disable_web_page_preview':True}) as response:
                        result=await response.json()
                        if not result.get('ok'):raise ValueError('telegram_rejected')
            except Exception:
                error='smtp_error' if item['channel']=='email' else 'telegram_error'
            with self.leads.connect() as db:
                state='sent' if not error else 'failed' if item['attempts']>=5 else 'pending'
                db.execute('UPDATE wf_delivery SET state=?,last_error=?,lease_until=0,next_at=? WHERE id=?',(state,error,int(time.time())+min(3600,30*2**item['attempts']),item['id']))
        await asyncio.gather(*(send(item) for item in claimed))

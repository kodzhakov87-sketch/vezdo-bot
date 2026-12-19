import asyncio
import hashlib
import hmac
import json
import time

import pytest
from app.service_photos import ServiceLeadStore
from test_client_portal import TOKEN,clients,login,lead_body
from test_provider_profile import PROFILE
from test_service_workflow import call,act,jobs


def runtime(client):
    return next(r.handler.__self__ for r in client.server.app.router.routes() if r.resource.canonical=='/api/workflow/session')


async def bot_link(client,token,user):
    raw=json.dumps({'token':token,'user':user},separators=(',',':')).encode()
    stamp=str(int(time.time()));signature=hmac.new(TOKEN.encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    return await client.post('/api/workflow/notifications/telegram',data=raw,headers={'X-Rental-Time':stamp,'X-Rental-Signature':signature,'Content-Type':'application/json'})


async def confirm(client,user):
    response=await call(client,'notifications/telegram-link',{})
    assert response.status==200,await response.text()
    token=(await response.json())['url'].split('notify_')[1]
    assert (await bot_link(client,token,user+1)).status==400
    assert (await bot_link(client,token,user)).status==200
    assert (await bot_link(client,token,user)).status==400


async def prefs(client,**values):
    return await call(client,'notifications/preferences',{**dict(telegram=True,email=False,address='',language='en',consent=True),**values})


class Http:
    def __init__(self,ok=True):self.ok=ok;self.sent=[]
    def post(self,url,json):
        self.sent.append(json)
        class Response:
            async def __aenter__(inner):return inner
            async def __aexit__(inner,*args):pass
            async def json(inner):
                await asyncio.sleep(.01)
                return {'ok':self.ok}
        return Response()


async def published(tmp_path,client,manager,provider,defer=False):
    rt=runtime(client)
    identifier=(await (await client.post('/api/service-requests',json={**lead_body(),'category':'climate','message':'PRIVATE ORIGINAL name street 123 +38267123456'})).json())['id']
    await login(client,500);await login(manager,42);await login(provider,600)
    await call(provider,'provider?role=provider',{**PROFILE,'country':'ME'})
    profile=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'][0]
    await call(manager,'providers/review?role=admin',dict(principal=profile['principal'],state='approved',version=profile['version']))
    await confirm(provider,600)
    assert (await prefs(provider)).status==200
    if not defer:await act(manager,'admin',identifier,'publish',reviewed=True)
    return rt,identifier,profile['principal']


@pytest.mark.asyncio
async def test_preferences_require_verified_channels_and_do_not_change_profile_review(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        assert (await prefs(client)).status==401
        await login(provider,600)
        await call(provider,'provider?role=provider',PROFILE)
        assert (await prefs(provider)).status==400
        await confirm(provider,600)
        assert (await prefs(provider)).status==200
        data=await (await provider.get('/api/workflow/notifications/preferences')).json()
        assert data['channels']['telegram']==600 and data['channels']['emails']==[]
        assert (await prefs(provider,email=True,address=PROFILE['contact'])).status==400
        assert (await (await provider.get('/api/workflow/session')).json())['provider']['state']=='pending'
        assert (await prefs(provider,telegram=False,consent=False)).status==200
        assert (await client.get('/api/workflow/notifications?role=admin')).status==404


@pytest.mark.asyncio
async def test_publication_matrix_no_private_data_no_rebroadcast_and_no_archive(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        rt,identifier,principal=await published(tmp_path,client,manager,provider,True)
        # An approved owner, wrong country/category, suspended profile, opt-out and
        # an unconfirmed channel must never receive a publication.
        with rt.leads.connect() as db:
            for user,category,country,state,enabled,confirmed in [(500,'climate','ME','approved',1,1),(700,'cleaning','ME','approved',1,1),(701,'climate','XX','approved',1,1),(702,'climate','ME','suspended',1,1),(703,'climate','ME','approved',0,1),(704,'climate','ME','approved',1,0)]:
                p=rt.store.queue.principal_for_user(db,user)
                db.execute('INSERT INTO wf_providers VALUES(?,?,?,?)',(p,json.dumps({**PROFILE,'categories':[category],'country':country}),state,int(time.time())))
                db.execute('INSERT INTO wf_notice_preferences VALUES(?,?,0,?,?,?)',(p,enabled,'','ru',int(time.time())))
                if confirmed:db.execute('INSERT INTO wf_notice_telegram VALUES(?,?,?)',(p,user,int(time.time())))
        await act(manager,'admin',identifier,'publish',reviewed=True)
        with rt.leads.connect() as db:
            rows=[dict(row) for row in db.execute("SELECT * FROM wf_delivery WHERE kind='publication'")]
            assert len(rows)==1 and rows[0]['principal']==principal
        await act(manager,'admin',identifier,'publish',reviewed=True,summary='Обновлённая проверенная суть работы')
        with rt.leads.connect() as db:
            rows=[dict(row) for row in db.execute("SELECT * FROM wf_delivery WHERE kind='publication'")]
            assert len(rows)==1 and 'Обновлённая' in rows[0]['payload']
            assert 'PRIVATE' not in str(rows) and '+382' not in str(rows) and 'street' not in str(rows)
            assert not db.execute("SELECT 1 FROM wf_delivery WHERE principal='office-email'").fetchone()
        http=Http()
        await asyncio.gather(rt.store.queue.deliver(http,rt.settings),rt.store.queue.deliver(http,rt.settings))
        notices=[item for item in http.sent if item['chat_id']==600]
        assert len(notices)==1
        assert 'New matching request' in notices[0]['text'] and '/en/provider#wf-request-'+identifier in notices[0]['text']
        assert 'PRIVATE' not in notices[0]['text']
        await act(manager,'admin',identifier,'publish',reviewed=True)
        await rt.store.queue.deliver(http,rt.settings)
        assert len([item for item in http.sent if item['chat_id']==600])==1


@pytest.mark.asyncio
async def test_access_recheck_optout_and_bounded_failures_visible_to_manager(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        rt,identifier,principal=await published(tmp_path,client,manager,provider)
        bad=Http(ok=False)
        await rt.store.queue.deliver(bad,rt.settings)
        assert len(bad.sent)==1
        await rt.store.queue.deliver(bad,rt.settings)
        assert len(bad.sent)==1  # Backoff is real, not an immediate hot retry.
        for _ in range(4):
            with rt.leads.connect() as db:db.execute("UPDATE wf_delivery SET next_at=0 WHERE state='pending'")
            await rt.store.queue.deliver(bad,rt.settings)
        response=await (await manager.get('/api/workflow/notifications?role=admin')).json()
        assert response['counts']['failed']==1 and response['deliveries'][0]['attempts']==5
        assert response['deliveries'][0]['last_error']=='telegram_error'
        assert TOKEN not in str(response)
        with rt.leads.connect() as db:
            db.execute("UPDATE wf_delivery SET state='pending',attempts=0,next_at=0")
        assert (await prefs(provider,telegram=False,consent=False)).status==200
        await rt.store.queue.deliver(bad,rt.settings)
        assert len(bad.sent)==5
        with rt.leads.connect() as db:assert db.execute('SELECT state FROM wf_delivery').fetchone()[0]=='skipped'


@pytest.mark.asyncio
async def test_other_has_no_broadcast_and_profile_review_version_is_checked(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        await login(manager,42);await login(provider,600)
        await call(provider,'provider?role=provider',{**PROFILE,'categories':['other']})
        first=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'][0]
        await call(provider,'provider?role=provider',{**PROFILE,'categories':['other'],'city':'Tivat'})
        assert (await call(manager,'providers/review?role=admin',dict(principal=first['principal'],state='approved',version=first['version']))).status==409
        current=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'][0]
        await call(manager,'providers/review?role=admin',dict(principal=current['principal'],state='approved',version=current['version']))
        await confirm(provider,600);await prefs(provider)
        identifier=(await (await client.post('/api/service-requests',json=lead_body())).json())['id']
        await act(manager,'admin',identifier,'publish',reviewed=True)
        with runtime(client).leads.connect() as db:assert not db.execute("SELECT 1 FROM wf_delivery WHERE kind='publication'").fetchone()


@pytest.mark.asyncio
async def test_external_response_requires_actual_provider_and_client_commercial_approval(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        rt,identifier,principal=await published(tmp_path,client,manager,provider)
        await act(manager,'admin',identifier,'external_interest',provider=principal,source='phone',note='Manager recorded phone response')
        await act(manager,'admin',identifier,'quote',provider=principal,amount='100',rate='10',terms='Agreed scope')
        job=(await jobs(manager,'admin'))[0]
        import uuid
        assert (await call(manager,'jobs/'+identifier+'/action?role=admin',dict(action='release',version=job['version'],mutation_id=str(uuid.uuid4())))).status==400
        assert not job['provider_approved'] and not job['client_approved'] and not job['released']


@pytest.mark.asyncio
async def test_email_notices_use_verified_identity_and_shared_transport(tmp_path,monkeypatch):
    from test_account_entry import account_clients,code
    async with account_clients(tmp_path,monkeypatch) as ((provider,manager),sent,app):
        await call(provider,'email/code',dict(email='verified@example.test'))
        await call(provider,'email/verify',dict(email='verified@example.test',code=code(sent)))
        await call(provider,'provider?role=provider',PROFILE)
        assert (await prefs(provider,telegram=False,email=True,address='verified@example.test',language='me')).status==200
        await login(manager,42)
        p=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'][0]
        await call(manager,'providers/review?role=admin',dict(principal=p['principal'],state='approved',version=p['version']))
        rt=runtime(provider);await rt.store.queue.deliver(Http(),rt.settings)
        assert len(sent)==2 and sent[-1]['To']=='verified@example.test'
        assert 'Profil izvođača je odobren' in sent[-1].get_content()
        assert '/me/provider' in sent[-1].get_content()
        assert not rt.settings.estate_manager_email_enabled

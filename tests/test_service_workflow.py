import json
import re
import uuid

import pytest
from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from app.estate_web import EstateSettings, create_app
from app.service_workflow import password_record
from test_client_portal import TOKEN, clients, lead_body, login

HEADERS = {'X-VEZDOM-Request': '1', 'Origin': 'https://vezdom.com'}


async def call(client,path,body):
    return await client.post('/api/workflow/'+path,json=body,headers=HEADERS)


async def jobs(client,role):
    response=await client.get('/api/workflow/jobs?role='+role)
    assert response.status==200,await response.text()
    return (await response.json())['jobs']


async def act(client,role,identifier,name,**values):
    job=next(j for j in await jobs(client,role) if j['id']==identifier)
    if name=='publish':
        values={'summary':'Проверенная краткая суть работы','public_city':'Budva','public_timing':job['answers'].get('timing',''),**values}
    body=dict(action=name,version=job['version'],mutation_id=str(uuid.uuid4()),**values)
    response=await call(client,'jobs/'+identifier+'/action?role='+role,body)
    assert response.status==200,await response.text()
    return body


@pytest.mark.asyncio
async def test_end_to_end_approval_contact_gate_and_chat_isolation(tmp_path):
    async with clients(tmp_path) as (customer,manager,provider):
        body=lead_body();body.update(message='Почистить кондиционер. Мой номер +382 67 123456',timing='До 20 декабря',details='Две комнаты',budget='120')
        identifier=(await (await customer.post('/api/service-requests',json=body)).json())['id']
        await login(customer,500);await login(manager,42);await login(provider,600)
        profile=dict(name='Мастер',contact='+38267123456',city='Budva',description='Ремонт техники',categories=['other'],consent=True)
        assert (await call(provider,'provider?role=provider',profile)).status==200
        assert await jobs(provider,'provider')==[]
        profiles=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers']
        principal=profiles[0]['principal'];assert '600' not in principal
        assert (await call(customer,'providers/review?role=admin',dict(principal=principal,state='approved'))).status==404
        assert (await call(manager,'providers/review?role=admin',dict(principal=principal,state='approved'))).status==200
        await act(manager,'admin',identifier,'publish',reviewed=True,photo_approved=False)
        visible=(await jobs(provider,'provider'))[0]
        assert 'contact' not in visible['answers'] and '+382' not in json.dumps(visible)
        assert visible['answers']['timing']=='До 20 декабря' and visible['created_at']>0
        interest=await act(provider,'provider',identifier,'interest',note='Готов рассчитать')
        # Repeating exactly the same successful mutation must not duplicate events.
        assert (await call(provider,'jobs/'+identifier+'/action?role=provider',interest)).status==200
        assert len((await jobs(manager,'admin'))[0]['bids'])==1
        path='jobs/'+identifier+'/messages'
        message=dict(provider=principal,body='Когда удобно приехать?',mutation_id=str(uuid.uuid4()))
        for _ in range(2):assert (await call(provider,path+'?role=provider',message)).status==200
        received=(await (await customer.get('/api/workflow/'+path+'?role=client&provider='+principal)).json())['messages']
        assert len(received)==1 and received[0]['body']==message['body']
        assert (await call(manager,path+'?role=admin',dict(action='join',provider=principal,mutation_id=str(uuid.uuid4())))).status==200
        contact=dict(provider=principal,body='Позвоните +38267123456',mutation_id=str(uuid.uuid4()))
        assert (await call(customer,path+'?role=client',contact)).status==200
        received=(await (await provider.get('/api/workflow/'+path+'?role=provider')).json())['messages']
        assert any(m['role']=='system' for m in received) and not any('+382' in m['body'] for m in received)
        admin_messages=(await (await manager.get('/api/workflow/'+path+'?role=admin&provider='+principal)).json())['messages']
        pending=next(m for m in admin_messages if m['state']=='pending')
        approve=dict(action='approve',provider=principal,message_id=pending['id'],mutation_id=str(uuid.uuid4()))
        assert (await call(manager,path+'?role=admin',approve)).status==400
        await act(manager,'admin',identifier,'quote',provider=principal,amount='100.01',rate='12.5',terms='Два кондиционера; выезд 18 декабря, 10:00')
        provider_quote=(await jobs(provider,'provider'))[0]
        assert not (await jobs(customer,'client'))[0].get('amount')
        await act(provider,'provider',identifier,'approve_terms',quote_version=provider_quote['quote_version'],consent=True)
        quote=(await jobs(customer,'client'))[0]
        assert not quote.get('provider_contact') and quote['fee']==1250
        response=await call(manager,'jobs/'+identifier+'/action?role=admin',dict(action='release',version=quote['version'],mutation_id=str(uuid.uuid4())))
        assert response.status==400
        await act(customer,'client',identifier,'approve_quote',quote_version=quote['quote_version'],consent=True)
        assert 'contact' not in (await jobs(provider,'provider'))[0]['answers']
        await act(manager,'admin',identifier,'release')
        assert (await jobs(provider,'provider'))[0]['answers']['contact']=='test@example.com'
        assert (await jobs(customer,'client'))[0]['provider_contact']['contact']==profile['contact']
        assert (await call(manager,path+'?role=admin',approve)).status==200
        await act(provider,'provider',identifier,'start')
        await act(provider,'provider',identifier,'finish')
        await act(manager,'admin',identifier,'complete')
        final=(await jobs(manager,'admin'))[0]
        assert final['phase']=='completed' and len(final['ledger'])==1 and final['ledger'][0]['rate']==1250
        await login(provider,601)
        assert await jobs(provider,'provider')==[]
        assert (await provider.get('/api/workflow/'+path+'?role=provider')).status==404
        assert (await provider.get('/api/workflow/jobs/'+identifier+'/photo?role=provider')).status==404


@pytest.mark.asyncio
async def test_admin_password_is_scoped_and_hidden_and_email_disabled(tmp_path):
    credential=tmp_path/'credentials.json'
    credential.write_text(json.dumps(password_record('manager','long-test-password-not-real')))
    settings=EstateSettings(estate_demo=False,bot_token=TOKEN,admin_ids='42',estate_public_url='https://vezdom.com',estate_services_enabled=True,estate_database_path=tmp_path/'leads.db',estate_manager_credentials=credential)
    app=create_app(settings);app.cleanup_ctx.clear()
    server=TestServer(app);await server.start_server()
    async with TestClient(server,cookie_jar=CookieJar(unsafe=True,treat_as_secure_origin=server.make_url('/'))) as client:
        for path in ['/_office','/ru/manager']:
            response=await client.get(path);assert response.status==404 and 'noindex' in response.headers['X-Robots-Tag']
        assert (await client.get('/_office/sign-in')).status==200
        assert (await call(client,'admin/login',dict(username='manager',password='wrong'))).status==401
        assert (await client.post('/api/workflow/admin/login',json=dict(username='manager',password='long-test-password-not-real'))).status==403
        assert (await call(client,'admin/login',dict(username='manager',password='long-test-password-not-real'))).status==200
        assert (await client.get('/_office')).status==200
        assert (await client.get('/api/admin/requests')).status==200
        # Shared workflow credentials do not grant access to legacy site configuration.
        assert (await client.get('/api/admin/properties')).status==401
        assert (await call(client,'email/code',dict(email='test@example.com'))).status==503
        assert (await call(client,'admin/logout',{})).status==200
        assert (await client.get('/_office')).status==404


@pytest.mark.asyncio
async def test_quote_revisions_refusal_approval_and_private_photo(tmp_path):
    import io
    from aiohttp import FormData
    from PIL import Image
    async with clients(tmp_path) as (customer,manager,provider):
        image=io.BytesIO();Image.new('RGB',(40,40),'green').save(image,format='PNG')
        body=lead_body();form=FormData()
        # The production photo API accepts the same JSON payload plus one private attachment.
        form.add_field('request',json.dumps(body),content_type='application/json')
        form.add_field('photo',image.getvalue(),filename='photo.png',content_type='image/png')
        response=await customer.post('/api/service-requests-with-photo',data=form)
        assert response.status==201,await response.text()
        identifier=(await response.json())['id']
        await login(customer,500);await login(manager,42);await login(provider,600)
        await call(provider,'provider?role=provider',dict(name='Test provider',contact='provider@example.com',city='Budva',description='Local test',categories=['other'],consent=True))
        principal=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'][0]['principal']
        await call(manager,'providers/review?role=admin',dict(principal=principal,state='approved'))
        await act(manager,'admin',identifier,'publish',reviewed=True,photo_approved=False)
        photo='/api/workflow/jobs/'+identifier+'/photo?role=provider'
        assert (await provider.get(photo)).status==404
        await act(manager,'admin',identifier,'publish',reviewed=True,photo_approved=True)
        assert (await provider.get(photo)).status==200
        await act(provider,'provider',identifier,'interest')
        await act(manager,'admin',identifier,'quote',provider=principal,amount='100',rate='10',terms='Test scope and visit')
        first=(await jobs(provider,'provider'))[0]
        await act(provider,'provider',identifier,'approve_terms',quote_version=first['quote_version'],consent=True)
        await act(manager,'admin',identifier,'quote',provider=principal,amount='120',rate='11',terms='Revised scope and visit')
        current=(await jobs(customer,'client'))[0]
        response=await call(customer,'jobs/'+identifier+'/action?role=client',dict(action='approve_quote',version=current['version'],quote_version=first['quote_version'],consent=True,mutation_id=str(uuid.uuid4())))
        assert response.status==400
        current=(await jobs(provider,'provider'))[0]
        await act(provider,'provider',identifier,'approve_terms',quote_version=current['quote_version'],consent=True)
        await act(customer,'client',identifier,'approve_quote',quote_version=current['quote_version'],consent=True)
        await act(manager,'admin',identifier,'release')
        await act(provider,'provider',identifier,'request_refusal',note='Нет доступа к оборудованию')
        assert (await jobs(customer,'client'))[0]['phase']=='refusal_requested'
        # Provider cannot self-authorize cancellation, nor bypass approval by restarting.
        for action in ['approve_refusal','cancel','start']:
            job=(await jobs(provider,'provider'))[0]
            response=await call(provider,'jobs/'+identifier+'/action?role=provider',dict(action=action,version=job['version'],mutation_id=str(uuid.uuid4())))
            assert response.status==400
        await act(manager,'admin',identifier,'reject_refusal')
        assert (await jobs(provider,'provider'))[0]['phase']=='assigned'
        await act(provider,'provider',identifier,'request_refusal',note='Не могу выполнить работу')
        await act(manager,'admin',identifier,'approve_refusal')
        assert (await jobs(customer,'client'))[0]['phase']=='cancelled'


@pytest.mark.asyncio
async def test_email_codes_are_delivered_bound_single_use_and_preserve_ownership(tmp_path,monkeypatch):
    import smtplib
    captured=[]
    class SMTP:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def starttls(self,**kwargs):pass
        def login(self,*args):pass
        def send_message(self,message):captured.append(message)
    monkeypatch.setattr(smtplib,'SMTP',SMTP)
    settings=EstateSettings(estate_demo=False,bot_token=TOKEN,admin_ids='42',estate_public_url='https://vezdom.com',estate_services_enabled=True,estate_database_path=tmp_path/'leads.db',estate_smtp_host='smtp.test.invalid',estate_smtp_from='VEZDOM <no-reply@vezdom.com>')
    app=create_app(settings);app.cleanup_ctx.clear();server=TestServer(app);await server.start_server()
    jar=CookieJar(unsafe=True,treat_as_secure_origin=server.make_url('/'))
    async with TestClient(server,cookie_jar=jar) as client:
        identifier=(await (await client.post('/api/service-requests',json=lead_body())).json())['id']
        response=await call(client,'email/code',dict(email='client@example.com'));assert response.status==200
        assert len(captured)==1 and 'client@example.com' in captured[0]['To']
        assert 'code' not in await response.json()
        code=re.search(r'\b\d{6}\b',captured[0].get_content()).group()
        assert (await call(client,'email/verify',dict(email='client@example.com',code='000000' if code!='000000' else '111111'))).status==401
        assert (await call(client,'email/verify',dict(email='client@example.com',code=code))).status==200
        meta=await (await client.get('/api/portal/session')).json()
        assert meta['authenticated'] and meta['auth_method']=='email' and not meta['manager']
        assert (await jobs(client,'client'))[0]['id']==identifier
        assert (await call(client,'email/verify',dict(email='client@example.com',code=code))).status==401

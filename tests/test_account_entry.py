import html
import re
import smtplib
from contextlib import asynccontextmanager

import pytest
from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer
from app.account_entry import safe_return
from app.client_portal import COOKIE
from app.estate_web import EstateSettings, create_app
from test_client_portal import TOKEN, login, lead_body
from test_service_workflow import call, jobs


@asynccontextmanager
async def account_clients(tmp_path, monkeypatch):
    sent=[]
    class SMTP:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def starttls(self,**kwargs):pass
        def send_message(self,message):sent.append(message)
    monkeypatch.setattr(smtplib,'SMTP',SMTP)
    settings=EstateSettings(estate_demo=False,bot_token=TOKEN,admin_ids='42',estate_public_url='https://vezdom.com',estate_services_enabled=True,estate_database_path=tmp_path/'leads.db',estate_smtp_host='smtp.test.invalid',estate_smtp_from='VEZDOM <no-reply@vezdom.com>')
    app=create_app(settings);app.cleanup_ctx.clear();server=TestServer(app);await server.start_server()
    clients=[TestClient(server,cookie_jar=CookieJar(unsafe=True,treat_as_secure_origin=server.make_url('/'))) for _ in range(2)]
    for client in clients:await client.start_server()
    try:yield clients,sent,app
    finally:
        for client in clients:await client.close()


def inputs(document):
    return {key:html.unescape(value) for key,value in re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">',document)}


def code(sent):
    return re.search(r'\b\d{6}\b',sent[-1].get_content()).group()


def test_return_targets_are_local_known_and_not_encoded_redirects():
    valid='/en/requests#wf-request-ABCD1234'
    assert safe_return(valid,'en')==valid
    for target in ['https://evil.test','//evil.test','/%2fevil.test','/%255cevil.test','/ru/requests?return=https://evil.test','/ru/sign-in','/ru/requests#<script>','/ru/requests\r\nLocation: https://evil.test']:
        assert safe_return(target,'ru')=='/ru/requests'
    assert safe_return('', 'me','provider')=='/me/provider/profile'


@pytest.mark.asyncio
async def test_no_js_email_signin_uses_core_claims_only_browser_requests_and_rotates_cookie(tmp_path,monkeypatch):
    async with account_clients(tmp_path,monkeypatch) as ((client,other),sent,app):
        identifier=(await (await client.post('/api/service-requests',json=lead_body())).json())['id']
        foreign=(await (await other.post('/api/service-requests',json=lead_body())).json())['id']
        page=await client.get('/ru/sign-in?intent=provider&return=/ru/requests%23request-'+identifier)
        assert page.status==200 and page.headers['Cache-Control']=='no-store'
        assert 'noindex' in page.headers['X-Robots-Tag']
        data=inputs(await page.text())
        # Intent is navigation, not role creation or approval.
        data.update(email='client@example.com',action='send')
        response=await client.post('/ru/sign-in',data=data,headers={'Origin':'https://vezdom.com'})
        assert response.status==200 and len(sent)==1
        data=inputs(await response.text());
        translated=await (await client.get('/en/sign-in?intent=provider')).text()
        assert 'value="client@example.com"' in translated and 'name="code"' in translated
        data.update(email='client@example.com',action='verify',code=code(sent))
        before=client.session.cookie_jar.filter_cookies(client.make_url('/'))[COOKIE].value
        response=await client.post('/ru/sign-in',data=data,allow_redirects=False)
        assert response.status==303 and response.headers['Location']=='/ru/requests#request-'+identifier
        after=client.session.cookie_jar.filter_cookies(client.make_url('/'))[COOKIE].value
        assert before!=after
        meta=await (await client.get('/api/cabinets?version=2&lang=en')).json()
        assert meta['authenticated'] and meta['auth_method']=='email' and meta['display_name']=='client'
        assert 'client@example.com' not in str(meta) and not meta['provider']
        assert meta['destinations']=={'client':'/en/requests'}
        assert [j['id'] for j in await jobs(client,'client')]==[identifier]
        assert [j['id'] for j in await jobs(other,'client')]==[foreign]
        assert (await client.post('/ru/sign-in',data=data)).status==403
        assert (await call(client,'email/verify',dict(email='client@example.com',code=code(sent)))).status==401


@pytest.mark.asyncio
async def test_html_csrf_retry_and_email_method_for_linked_telegram_account(tmp_path,monkeypatch):
    async with account_clients(tmp_path,monkeypatch) as ((client,other),sent,app):
        page=await client.get('/me/sign-in');data=inputs(await page.text())
        assert (await other.post('/me/sign-in',data={**data,'email':'x@example.com','action':'send'})).status==403
        assert (await client.post('/me/sign-in',data={**data,'email':'x@example.com','action':'send'},headers={'Origin':'https://evil.test'})).status==403
        response=await client.post('/me/sign-in',data={**data,'email':'x@example.com','action':'send'})
        data=inputs(await response.text())
        bad='000000' if code(sent)!='000000' else '111111'
        response=await client.post('/me/sign-in',data={**data,'email':'x@example.com','action':'verify','code':bad})
        assert response.status==400 and 'value="x@example.com"' in await response.text()
        retry=inputs(await response.text())
        assert (await client.post('/me/sign-in',data={**retry,'email':'x@example.com','action':'verify','code':code(sent)},allow_redirects=False)).status==303
        await login(client,500)
        assert (await call(client,'email/code',dict(email='linked@example.com'))).status==200
        assert (await call(client,'email/verify',dict(email='linked@example.com',code=code(sent),link=True))).status==200
        meta=await (await client.get('/api/cabinets?version=2')).json()
        assert meta['auth_method']=='email' and meta['authenticated']
        assert (await (await client.get('/api/portal/session')).json())['auth_method']=='email'
        assert (await client.get('/en/sign-in')).headers['Referrer-Policy']=='no-referrer'
        assert (await client.get('/en/privacy')).status==200


@pytest.mark.asyncio
async def test_html_codes_expire_and_rate_limit_is_shared_with_api(tmp_path,monkeypatch):
    async with account_clients(tmp_path,monkeypatch) as ((client,other),sent,app):
        response=await client.get('/en/sign-in')
        data=inputs(await response.text())
        response=await client.post('/en/sign-in',data={**data,'email':'x@example.com','action':'send'})
        data=inputs(await response.text())
        # Durable store is the same one used by JSON operations.
        from app.service_photos import ServiceLeadStore
        with ServiceLeadStore(tmp_path/'leads.db').connect() as db:
            db.execute('UPDATE wf_email_codes SET expires_at=0')
        response=await client.post('/en/sign-in',data={**data,'email':'x@example.com','action':'verify','code':code(sent)})
        assert response.status==400
        for number in range(4):
            assert (await call(client,'email/code',dict(email=f'test{number}@example.com'))).status==200
        response=await client.get('/en/sign-in');data=inputs(await response.text())
        assert (await client.post('/en/sign-in',data={**data,'email':'limit@example.com','action':'send'})).status==429

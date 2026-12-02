import hashlib
import hmac
import time
import uuid
from contextlib import asynccontextmanager

import pytest
from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer
from app.estate_web import EstateSettings, create_app
from app.client_portal import COOKIE, verify_telegram_login

TOKEN = '123456789:TEST_ONLY_NOT_A_REAL_TOKEN'


def signed_user(identifier=42):
    value = dict(id=identifier, first_name='Portal test', auth_date=int(time.time()))
    check = '\n'.join(f'{k}={value[k]}' for k in sorted(value))
    value['hash'] = hmac.new(hashlib.sha256(TOKEN.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
    return value


def lead_body():
    return dict(language='ru', role='client', category='other', name='Test', city='Budva',
                contact='test@example.com', message='Тест: купить продукты.', consent=True,
                payment='cash', request_key=str(uuid.uuid4()))


@asynccontextmanager
async def clients(tmp_path):
    settings = EstateSettings(estate_demo=False, bot_token=TOKEN, admin_ids='42',
                              estate_services_enabled=True, estate_service_attachments_ready=True,
                              estate_public_url='https://vezdom.com', estate_database_path=tmp_path/'leads.db')
    app = create_app(settings)
    # Isolate authentication/storage tests from the live Telegram network/outbox.
    app.cleanup_ctx.clear()
    server = TestServer(app)
    await server.start_server()
    jars = [CookieJar(unsafe=True, treat_as_secure_origin=server.make_url('/')) for _ in range(3)]
    sessions = [TestClient(server, cookie_jar=jar) for jar in jars]
    for session in sessions:
        await session.start_server()
    try:
        yield sessions
    finally:
        for session in sessions:
            await session.close()


async def login(client, identifier=42):
    headers = {'X-VEZDOM-Request': '1', 'Origin': 'https://vezdom.com'}
    response = await client.post('/api/portal/challenge', json={}, headers=headers)
    nonce = (await response.json())['nonce']
    response = await client.post('/api/portal/login', json={'nonce': nonce, 'user': signed_user(identifier)}, headers=headers)
    assert response.status == 200, await response.text()
    return headers


def test_telegram_login_requires_signature_freshness_and_valid_id():
    user = signed_user()
    assert verify_telegram_login(user, TOKEN)['id'] == 42
    for value in [{**user, 'id': 43}, {**user, 'first_name': 'forged'}, {**user, 'hash': 'x'}]:
        with pytest.raises(ValueError):
            verify_telegram_login(value, TOKEN)
    with pytest.raises(ValueError):
        verify_telegram_login(user, TOKEN, now=time.time()+601)


@pytest.mark.asyncio
async def test_browser_ownership_login_cross_device_and_logout(tmp_path):
    async with clients(tmp_path) as (one, two, other):
        body = lead_body()
        response = await one.post('/api/service-requests', json=body)
        assert response.status == 201
        cookie = response.cookies[COOKIE]
        assert cookie['httponly'] and cookie['secure'] and cookie['samesite'] == 'Lax' and cookie['path'] == '/'
        identifier = (await response.json())['id']
        assert (await (await one.get('/api/portal/requests')).json())['requests'][0]['id'] == identifier
        assert (await (await two.get('/api/portal/requests')).json())['requests'] == []
        # Even a replay with a known idempotency key must not steal ownership.
        assert (await two.post('/api/service-requests', json=body)).status == 201
        assert (await (await two.get('/api/portal/requests')).json())['requests'] == []
        await login(one, 500)
        await login(two, 500)
        data = (await (await two.get('/api/portal/requests')).json())['requests']
        assert data[0]['id'] == identifier and data[0]['category'] == 'other'
        assert 'answers' not in data[0] and 'test@example.com' not in str(data)
        await login(other, 501)
        assert (await (await other.get('/api/portal/requests')).json())['requests'] == []
        assert (await two.post('/api/portal/logout', json={}, headers={'X-VEZDOM-Request':'1'})).status == 200
        assert (await (await two.get('/api/portal/requests')).json())['requests'] == []


@pytest.mark.asyncio
async def test_manager_updates_are_authenticated_audited_idempotent_and_private(tmp_path):
    async with clients(tmp_path) as (customer, manager, stranger):
        identifier = (await (await customer.post('/api/service-requests', json=lead_body())).json())['id']
        path = '/api/admin/requests/'+identifier+'/status'
        update = dict(status='searching', note='<script>alert(1)</script>', version=0, mutation_id=str(uuid.uuid4()))
        assert (await stranger.get('/api/admin/requests')).status == 401
        assert (await stranger.post(path, json=update, headers={'X-VEZDOM-Request':'1'})).status == 401
        await login(stranger, 501)
        assert (await stranger.get('/api/admin/requests')).status == 401
        headers = await login(manager, 42)
        assert (await manager.post(path, json=update)).status == 403
        assert (await manager.post(path, json=update, headers={**headers,'Origin':'https://evil.example'})).status == 403
        for _ in range(2):
            response = await manager.post(path, json=update, headers=headers)
            assert response.status == 200
            assert (await response.json())['version'] == 1
        conflict = await manager.post(path, json={**update,'mutation_id':str(uuid.uuid4())}, headers=headers)
        assert conflict.status == 409
        data = (await (await customer.get('/api/portal/requests')).json())['requests'][0]
        assert data['status'] == 'searching' and len(data['events']) == 2
        assert data['events'][1]['note'] == update['note']
        assert 'actor' not in str(data)
        assert (await stranger.get('/api/portal/requests/'+identifier+'/photo')).status == 404
        for url in ['/ru/requests','/en/requests','/me/requests','/ru/manager','/api/portal/requests']:
            response = await customer.get(url)
            assert response.headers['Cache-Control'] == 'no-store'
            assert 'noindex' in response.headers['X-Robots-Tag']


@pytest.mark.asyncio
async def test_login_challenge_is_bound_to_browser_and_single_use(tmp_path):
    async with clients(tmp_path) as (one, two, _):
        headers = {'X-VEZDOM-Request':'1'}
        assert (await one.post('/api/portal/challenge', json={})).status == 403
        nonce = (await (await one.post('/api/portal/challenge', json={}, headers=headers)).json())['nonce']
        payload = {'nonce':nonce,'user':signed_user()}
        assert (await two.post('/api/portal/login', json=payload, headers=headers)).status == 401
        assert (await one.post('/api/portal/login', json=payload, headers=headers)).status == 200
        assert (await one.post('/api/portal/login', json=payload, headers=headers)).status == 401


@pytest.mark.asyncio
async def test_photo_only_owner_and_manager_can_read_and_login_does_not_merge_accounts(tmp_path):
    import io
    import json
    from aiohttp import FormData
    from PIL import Image
    async with clients(tmp_path) as (one, manager, stranger):
        image = io.BytesIO()
        Image.new('RGB', (20, 20), '#507050').save(image, 'JPEG')
        form = FormData()
        form.add_field('request', json.dumps(lead_body()), content_type='application/json')
        form.add_field('photo', image.getvalue(), filename='photo.jpg', content_type='image/jpeg')
        identifier = (await (await one.post('/api/service-requests-with-photo', data=form)).json())['id']
        url = '/api/portal/requests/'+identifier+'/photo'
        response = await one.get(url)
        assert response.status == 200 and response.content_type == 'image/jpeg'
        assert response.headers['Cache-Control'] == 'no-store'
        assert response.headers['Referrer-Policy'] == 'no-referrer'
        assert (await stranger.get(url)).status == 404
        await login(manager, 42)
        assert (await manager.get(url)).status == 200
        await login(one, 500)
        await login(one, 501)
        assert (await (await one.get('/api/portal/requests')).json())['requests'] == []
        await login(stranger, 500)
        assert (await stranger.get(url)).status == 200

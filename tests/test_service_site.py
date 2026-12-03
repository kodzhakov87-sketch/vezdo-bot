from pathlib import Path
import json
import re
import uuid
import pytest
from aiohttp.test_utils import TestClient, TestServer
from app.estate_web import EstateSettings, create_app
from app.estate import LeadStore
from app.service_site import validate_service_request, notification_messages


def sample(**changes):
    return dict(category='climate',role='client',language='ru',name='Александр',contact='+38268414264',city='Будва',message='Почистить два кондиционера в квартире',details='',timing='На следующей неделе',budget='100',payment='invoice',consent=True,request_key=str(uuid.uuid4()),**changes)


def test_request_validation_and_complete_notifications():
    value=sample();value['message']='Длинная задача < > & '+('Подробности ремонта. '*95)
    clean=validate_service_request(value)
    assert clean['answers']['payment']=='По счёту / банковским переводом'
    chunks=notification_messages('TEST',clean)
    assert all(len(text)<=3500 for text in chunks)
    import html
    assert value['message'] in '\n'.join(html.unescape(text) for text in chunks) or all(piece in '\n'.join(html.unescape(text) for text in chunks) for piece in ['Длинная задача','Подробности ремонта.'])
    for field,bad in [('consent',False),('payment','crypto'),('category','fake'),('contact','invalid'),('message','short'),('role','admin'),('name',True)]:
        with pytest.raises(ValueError):validate_service_request({**value,field:bad})


@pytest.mark.asyncio
async def test_service_site_submission_and_legacy_catalog(tmp_path):
    settings=EstateSettings(estate_demo=True,estate_services_enabled=True,estate_public_url="https://vezdom.com",estate_database_path=tmp_path/'leads.db',estate_catalog_path=tmp_path/'catalog.json',estate_preview_catalog_path=tmp_path/'preview.json')
    async with TestClient(TestServer(create_app(settings))) as client:
        response=await client.get('/ru');text=await response.text()
        visible_text = ' '.join(re.sub(r'<[^>]+>', ' ', text).split())
        assert response.status==200 and 'Найдём специалиста в Черногории' in visible_text and '{{' not in text
        assert 'Наличными' in text and 'По счёту / банковским переводом' in text
        assert 'Комиссию VEZDOM платит исполнитель' in text and 'action="/api/service-requests"' in text
        response=await client.get('/en');assert 'Montenegro' in await response.text()
        response=await client.get('/sitemap.xml');assert '/ru' in await response.text()
        response=await client.get('/estate');assert response.status==200
        body=sample();first=await client.post('/api/service-requests',json=body);assert first.status==201
        identifier=(await first.json())['id']
        repeat=await client.post('/api/service-requests',json=body);assert (await repeat.json())['id']==identifier
        store=LeadStore(settings.estate_database_path);assert len(store.recent())==1 and store.pending()==[]
        saved=json.loads(store.recent()[0]['payload']);assert saved['platform']=='services' and saved['answers']['payment'].startswith('По счёту')
        invalid=await client.post('/api/service-requests',json={**body,'consent':False});assert invalid.status==400
        foreign=await client.post('/api/service-requests',json=body,headers={'Origin':'https://bad.example'});
        # Preview has no configured public origin; production origin handling is shared with tested /api/leads.
        assert foreign.status==403


@pytest.mark.asyncio
async def test_script_and_sql_are_literal_text(tmp_path):
    settings=EstateSettings(estate_demo=True,estate_services_enabled=True,estate_database_path=tmp_path/'safe.db',estate_catalog_path=tmp_path/'c.json',estate_preview_catalog_path=tmp_path/'p.json')
    attack='<script>alert(1)</script><img src=x onerror=alert(2)>; DROP TABLE estate_leads; --'
    body=sample();body['message']=attack;body['name']='<b>Test</b>'
    async with TestClient(TestServer(create_app(settings))) as client:
        response=await client.post('/api/service-requests',json=body)
        assert response.status==201
        identifier=(await response.json())['id']
        store=LeadStore(settings.estate_database_path)
        saved=json.loads(store.recent()[0]['payload'])
        assert saved['answers']['message']==attack
        notification='\n'.join(notification_messages(identifier,saved))
        assert '<script>' not in notification and '<img ' not in notification
        assert '&lt;script&gt;' in notification and '&lt;b&gt;Test&lt;/b&gt;' in notification
        # SQL remains data; subsequent writes and reads still work.
        response=await client.post('/api/service-requests',json=sample())
        assert response.status==201 and len(store.recent())==2

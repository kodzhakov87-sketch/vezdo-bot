import asyncio
import io
import json
import uuid
import pytest
from aiohttp import FormData,ClientSession,web
from aiohttp.test_utils import TestClient,TestServer
from PIL import Image
from app.estate_web import EstateSettings,create_app
from app.service_site import validate_service_request
from app.service_photos import ServiceLeadStore,sanitise_photo,deliver_service_request,MAX_PHOTO_BYTES
from site_contract import public_urls
from xml.etree import ElementTree as ET


def image_bytes():
    image=Image.new('RGB',(120,90),'#557755');out=io.BytesIO();exif=Image.Exif();exif[270]='PRIVATE METADATA';image.save(out,'JPEG',exif=exif);return out.getvalue()


def request_data():
    return dict(language='ru',role='client',category='home',name='Тест',contact='test@example.com',city='Будва',message='ТЕСТ: ремонт дверной ручки в квартире.',consent=True,payment='cash',request_key=str(uuid.uuid4()))


def multipart(body,data=None,mime='image/jpeg',extra=False):
    form=FormData();form.add_field('request',json.dumps(body),content_type='application/json')
    form.add_field('photo',image_bytes() if data is None else data,filename='test.jpg',content_type=mime)
    if extra:form.add_field('photo',image_bytes(),filename='second.jpg',content_type=mime)
    return form


def test_photo_decode_metadata_and_limits():
    photo=sanitise_photo(image_bytes(),'image/jpeg')
    with Image.open(io.BytesIO(photo)) as image:assert not image.getexif() and image.format=='JPEG'
    for data,mime in [(b'not an image','image/jpeg'),(image_bytes(),'image/png'),(b'x'*(MAX_PHOTO_BYTES+1),'image/jpeg')]:
        with pytest.raises(ValueError):sanitise_photo(data,mime)


@pytest.mark.asyncio
async def test_four_routes_private_photo_idempotency_and_validation(tmp_path):
    settings=EstateSettings(estate_demo=True,estate_services_enabled=True,estate_service_attachments_ready=True,estate_public_url='https://vezdom.com',estate_database_path=tmp_path/'leads.db')
    async with TestClient(TestServer(create_app(settings))) as client:
        for language in ['ru','en']:
            for suffix in ['','/partners']:
                route='/'+language+suffix;response=await client.get(route);text=await response.text()
                assert response.status==200 and 'data-attachments="ready"' in text
                assert 'href="https://vezdom.com'+route+'"' in text
                assert ('intent=provider' if suffix else 'value="client"') in text
                assert '<script type="application/ld+json">' in text
                assert (await client.get(route+'/',allow_redirects=False)).status==308
        sitemap=ET.fromstring(await (await client.get('/sitemap.xml')).text())
        assert {item.find('{http://www.sitemaps.org/schemas/sitemap/0.9}loc').text for item in sitemap} == public_urls()
        body=request_data();first=await client.post('/api/service-requests-with-photo',data=multipart(body));assert first.status==201
        identifier=(await first.json())['id']
        again=await client.post('/api/service-requests-with-photo',data=multipart(body));assert (await again.json())['id']==identifier
        store=ServiceLeadStore(settings.estate_database_path);assert len(store.recent())==1
        assert store.attachment(identifier) and store.pending()==[]
        for path in ['/assets/'+identifier+'.jpg','/static/'+identifier+'.jpg','/api/attachments/'+identifier]:assert (await client.get(path)).status==404
        for data,mime,extra in [(b'fake','image/jpeg',False),(image_bytes(),'text/plain',False),(image_bytes(),'image/jpeg',True)]:
            assert (await client.post('/api/service-requests-with-photo',data=multipart({**body,'request_key':str(uuid.uuid4())},data,mime,extra))).status==400
        assert (await client.post('/api/service-requests-with-photo',data=multipart({**body,'consent':False}))).status==400
        assert (await client.post('/api/service-requests-with-photo',data=multipart(body),headers={'Origin':'https://evil.example'})).status==403
        assert len(store.recent())==1
        store.delete(identifier);assert store.attachment(identifier) is None


@pytest.mark.asyncio
async def test_parallel_text_requests_create_one_record(tmp_path):
    store=ServiceLeadStore(tmp_path/'leads.db');body=request_data();payload=validate_service_request(body)
    ids=await asyncio.gather(*[asyncio.to_thread(store.save,payload,body['request_key'],[42]) for _ in range(6)])
    assert len(set(ids))==1 and len(store.pending())==1


@pytest.mark.asyncio
async def test_telegram_text_and_photo_resume_without_duplicate(tmp_path):
    store=ServiceLeadStore(tmp_path/'leads.db');body=request_data();payload=validate_service_request(body)
    identifier=store.save_photo_request(payload,body['request_key'],[42],sanitise_photo(image_bytes(),'image/jpeg'))
    counts={'text':0,'photo':0};fail_photo=True
    async def message(request):
        counts['text']+=1;value=await request.json();assert identifier in value['text']
        return web.json_response({'ok':True,'result':{'message_id':101}})
    async def photo(request):
        nonlocal fail_photo
        counts['photo']+=1;reader=await request.multipart();found=False
        while (part:=await reader.next()) is not None:
            if part.name=='photo':
                data=await part.read();assert Image.open(io.BytesIO(data)).format=='JPEG';found=True
        assert found
        if fail_photo:fail_photo=False;return web.json_response({'ok':False})
        return web.json_response({'ok':True,'result':{'message_id':102}})
    app=web.Application();app.router.add_post('/sendMessage',message);app.router.add_post('/sendPhoto',photo)
    async with TestServer(app) as server,ClientSession() as session:
        item=store.pending()[0]
        with pytest.raises(RuntimeError):await deliver_service_request(session,store,item,'test',api_base=str(server.make_url('')).rstrip('/'))
        await deliver_service_request(session,store,item,'test',api_base=str(server.make_url('')).rstrip('/'))
        assert counts=={'text':1,'photo':2} and store.pending()==[]
        assert store.delivery_parts(identifier,42)=={'text:0','photo'}


def test_partner_notification_keeps_specialisation():
    from app.service_site import notification_messages
    body=request_data();body.update(role='partner',category='climate')
    text='\n'.join(notification_messages('TEST',validate_service_request(body)))
    assert 'Партнёрство' in text and 'Кондиционеры и техника' in text

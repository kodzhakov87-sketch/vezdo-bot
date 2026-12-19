import asyncio
import hashlib
import hmac
import io
import json
import time
import uuid
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image
from app.car_rentals import RentalStore
from app.service_photos import ServiceLeadStore
from test_client_portal import clients,login,TOKEN

HEADERS={'X-VEZDOM-Request':'1','Origin':'https://vezdom.com'}
DESC={'ru':'Автомобиль с кондиционером','en':'Car with air conditioning','me':'Automobil sa klimom'}

async def post(client,path,payload):return await client.post('/api/rentals/'+path,json=payload,headers=HEADERS)

async def company(client,username='rental_one'):
    payload=dict(username=username,password='a long test password',name='Test fleet',city='Budva',contact='test@example.com',language='en',description=DESC,consent=True)
    assert (await post(client,'register',payload)).status==201
    assert (await post(client,'login',dict(username=username,password=payload['password']))).status==200
    return (await (await client.get('/api/rentals/session')).json())['company']['id']

async def car(client):
    out=io.BytesIO();Image.new('RGB',(60,40),'green').save(out,format='PNG')
    result=await client.post('/api/rentals/upload',data=out.getvalue(),headers={**HEADERS,'Content-Type':'image/png'})
    assert result.status==201,await result.text()
    photo=(await result.json())['id']
    response=await post(client,'cars',dict(title='Test car',price='35.50',description=DESC,photos=[photo]))
    assert response.status==200,await response.text()
    return (await response.json())['id'],photo

def booking(car_id):
    start=date.today()+timedelta(days=5);end=start+timedelta(days=3)
    return dict(car=car_id,start=start.isoformat(),end=end.isoformat(),name='Test client',contact='test@example.com',note='One child seat',language='ru',consent=True,expected_price=3550,mutation_id=str(uuid.uuid4()))

async def tg(client,payload,forged=False):
    raw=json.dumps(payload,separators=(',',':')).encode();stamp=str(int(time.time()))
    signature=hmac.new(TOKEN.encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    return await client.post('/api/rentals/telegram',data=raw,headers={'X-Rental-Time':stamp,'X-Rental-Signature':'bad' if forged else signature,'Content-Type':'application/json'})

@pytest.mark.asyncio
async def test_company_isolation_booking_expiry_telegram_and_client_ownership(tmp_path):
    async with clients(tmp_path) as (customer,manager,provider):
        company_id=await company(provider);car_id,photo=await car(provider)
        assert (await customer.get('/api/rentals/images/'+photo)).status==404
        assert not (await (await customer.get('/api/rentals/companies')).json())['companies']
        await login(manager,42)
        assert (await post(customer,'review',dict(company=company_id,approved=True))).status==404
        assert (await post(manager,'review',dict(company=company_id,approved=True))).status==200
        assert (await customer.get('/api/rentals/images/'+photo)).status==200
        request=booking(car_id)
        response=await post(customer,'bookings',request)
        assert response.status==201,await response.text()
        result=await response.json();assert result['total']==10650
        assert 1790<=result['expires_at']-time.time()<=1800
        assert (await (await post(customer,'bookings',request)).json())['id']==result['id']
        # An unrelated company sees no private booking data and cannot mutate another fleet.
        await company(customer,'rental_two')
        assert not (await (await customer.get('/api/rentals/dashboard')).json())['bookings']
        assert (await post(customer,'bookings/'+result['id']+'/action',{'action':'confirm'})).status==404
        assert (await post(customer,'cars',dict(id=car_id,title='stolen',price='1',description=DESC,photos=[photo]))).status==404
        await post(customer,'logout',{})
        inventory=await (await customer.get('/api/rentals/companies/'+company_id+'/cars?start='+request['start']+'&end='+request['end'])).json()
        assert not inventory['cars'][0]['available']
        assert 'contact' not in json.dumps(inventory) and 'Test client' not in json.dumps(inventory)
        assert (await post(manager,'bookings',{**request,'mutation_id':str(uuid.uuid4())})).status==409
        # Linking is single-use and callback signatures and company Telegram identity are checked.
        token=(await (await post(provider,'telegram-link',{})).json())['url'].split('rental_')[1]
        assert (await tg(manager,dict(action='link',token=token,user=900),True)).status==403
        assert (await tg(manager,dict(action='link',token=token,user=900))).status==200
        assert (await tg(manager,dict(action='link',token=token,user=901))).status==400
        assert (await tg(manager,dict(action='confirm',id=result['id'],user=901))).status==404
        assert (await tg(manager,dict(action='confirm',id=result['id'],user=900))).status==200
        assert (await tg(manager,dict(action='confirm',id=result['id'],user=900))).status==200
        mine=(await (await customer.get('/api/rentals/mine')).json())['bookings'];assert mine[0]['state']=='confirmed'
        assert (await post(customer,'bookings/'+result['id']+'/action?client=1',dict(action='cancel'))).status==400
        assert (await post(provider,'bookings/'+result['id']+'/action',dict(action='cancel'))).status==200
        # Expired holds can never be confirmed; the time is free again.
        next_request={**request,'mutation_id':str(uuid.uuid4())}
        next_id=(await (await post(customer,'bookings',next_request)).json())['id']
        store=ServiceLeadStore(tmp_path/'leads.db')
        with store.connect() as db:db.execute('UPDATE rental_bookings SET expires_at=? WHERE id=?',(int(time.time())-1,next_id))
        assert (await post(provider,'bookings/'+next_id+'/action',dict(action='confirm'))).status==409
        assert (await post(manager,'bookings',{**request,'mutation_id':str(uuid.uuid4())})).status==201
        assert (await customer.get('/_office/rentals')).status==404
        assert (await manager.get('/_office/rentals')).status==200
        for lang in ('ru','en','me'):
            assert (await customer.get('/'+lang+'/car-rental')).status==200
            assert 'noindex' in (await customer.get('/'+lang+'/car-rental/company')).headers.get('X-Robots-Tag','')


def test_overlapping_holds_are_atomic_and_adjacent_dates_are_allowed(tmp_path):
    leads=ServiceLeadStore(tmp_path/'race.db');store=RentalStore(leads)
    with leads.connect() as db:
        db.execute("INSERT INTO rental_companies(id,username,credentials,name,description,city,contact,language,approved,created_at) VALUES('c','test','{}','test','{}','Budva','test','en',1,1)")
        db.execute("INSERT INTO rental_cars VALUES('car','c','car','{}',1000,'[]',1)")
    request={**booking('car'),'expected_price':1000}
    def reserve(index):
        owner={'token_hash':str(index),'telegram_id':None}
        try:return store.reserve(owner,{**request,'mutation_id':str(uuid.uuid4())})['id']
        except RuntimeError:return 'unavailable'
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(reserve,(1,2)))
    assert results.count('unavailable')==1
    adjacent={**request,'start':request['end'],'end':(date.fromisoformat(request['end'])+timedelta(days=2)).isoformat(),'mutation_id':str(uuid.uuid4())}
    assert store.reserve({'token_hash':'3','telegram_id':None},adjacent)['state']=='pending'


@pytest.mark.asyncio
async def test_validation_csrf_photo_privacy_and_login_account_claim(tmp_path):
    async with clients(tmp_path) as (customer,manager,provider):
        c=await company(provider);car_id,photo=await car(provider);await login(manager,42)
        await post(manager,'review',dict(company=c,approved=True))
        bad=booking(car_id)
        assert (await customer.post('/api/rentals/bookings',json=bad)).status==403
        assert (await post(customer,'bookings',{**bad,'consent':False})).status==400
        assert (await post(customer,'bookings',{**bad,'end':bad['start']})).status==400
        assert (await post(customer,'bookings',{**bad,'expected_price':1})).status==409
        assert (await post(customer,'login',dict(username='rental_one',password='wrong'))).status==401
        assert (await provider.post('/api/rentals/upload',data=b'<svg onload=alert(1)>',headers={**HEADERS,'Content-Type':'image/svg+xml'})).status==400
        identifier=(await (await post(customer,'bookings',bad)).json())['id']
        await login(customer,500)
        assert (await (await customer.get('/api/rentals/mine')).json())['bookings'][0]['id']==identifier
        await login(provider,500)
        assert (await (await provider.get('/api/rentals/mine')).json())['bookings'][0]['id']==identifier
        await login(provider,501)
        assert not (await (await provider.get('/api/rentals/mine')).json())['bookings']
        assert (await post(provider,'bookings/'+identifier+'/action?client=1',dict(action='cancel'))).status==404

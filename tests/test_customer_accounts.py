import uuid
import pytest
from app.service_photos import ServiceLeadStore
from test_client_portal import clients,login,lead_body
from test_car_rentals import company,car,booking,post,HEADERS

async def profile(client):
    response=await client.get('/api/customer/profile')
    assert response.status==200,await response.text()
    return await response.json()

@pytest.mark.asyncio
async def test_one_number_for_services_rentals_verified_login_and_private_registry(tmp_path):
    async with clients(tmp_path) as (customer,manager,provider):
        service=(await (await customer.post('/api/service-requests',json=lead_body())).json())['id']
        first=await profile(customer)
        assert first['number'].startswith('VZ-C') and first['service_count']==1 and not first['reminder_consent']
        company_id=await company(provider);car_id,_=await car(provider)
        await login(manager,42);await post(manager,'review',{'company':company_id,'approved':True})
        rental=(await (await post(customer,'bookings',booking(car_id))).json())['id']
        second=await profile(customer)
        assert second['number']==first['number'] and second['rental_count']==1
        payload=dict(name='Verified client',contact='preferred@example.test',city='Budva',reminder_consent=True)
        assert (await customer.post('/api/customer/profile',json=payload,headers=HEADERS)).status==401
        await login(customer,500)
        assert (await profile(customer))['number']==first['number']
        assert (await customer.post('/api/customer/profile',json=payload,headers=HEADERS)).status==200
        await login(provider,500)
        again=await profile(provider)
        assert again['number']==first['number'] and again['reminder_consent']==1 and again['contact']==payload['contact']
        assert (await provider.get('/api/customer/registry')).status==404
        assert (await provider.get('/api/customer/registry/'+first['number'])).status==404
        assert (await provider.get('/_office/customers')).status==404
        detail=await (await manager.get('/api/customer/registry/'+first['number'])).json()
        assert detail['services'][0]['id']==service and detail['rentals'][0]['id']==rental
        assert set(detail['contacts'])=={'test@example.com','preferred@example.test'}
        assert (await manager.get('/_office/customers')).status==200
        assert (await customer.post('/api/customer/profile',json={**payload,'reminder_consent':False},headers=HEADERS)).status==200
        assert not (await profile(provider))['reminder_consent']
        assert (await customer.post('/api/customer/profile',json={**payload,'name':{}},headers=HEADERS)).status==400
        with ServiceLeadStore(tmp_path/'leads.db').connect() as db:
            assert [r[0] for r in db.execute('SELECT accepted FROM customer_consents ORDER BY id')]==[1,0]

@pytest.mark.asyncio
async def test_contacts_never_merge_people_and_guest_claim_preserves_verified_number(tmp_path):
    async with clients(tmp_path) as (one,two,manager):
        for client in (one,two):
            assert (await client.post('/api/service-requests',json=lead_body())).status==201
        guest_one=(await profile(one))['number'];guest_two=(await profile(two))['number']
        assert guest_one!=guest_two
        await login(one,500)
        assert (await profile(one))['number']==guest_one
        await login(two,501)
        assert (await profile(two))['number']==guest_two
        await login(manager,500)
        # A new device receives the same established number, never merges with another person.
        assert (await profile(manager))['number']==guest_one
        assert (await profile(manager))['service_count']==1
        # A signed-in identity change must not transfer the previous account's history.
        await login(two,500)
        assert (await profile(two))['number']==guest_one
        assert (await profile(two))['service_count']==1
        await login(two,501)
        assert (await profile(two))['number']==guest_two

@pytest.mark.asyncio
async def test_guest_claim_merge_role_capabilities_and_profile_survives_migration(tmp_path):
    async with clients(tmp_path) as (customer,other,manager):
        await customer.post('/api/service-requests',json=lead_body());await login(customer,500)
        first=await profile(customer)
        settings=dict(name='Client',contact='',city='',reminder_consent=True)
        assert (await customer.post('/api/customer/profile',json=settings,headers=HEADERS)).status==200
        await other.post('/api/service-requests',json=lead_body())
        temporary=(await profile(other))['number']
        await login(other,500)
        merged=await profile(other)
        assert merged['number']==first['number'] and merged['service_count']==2 and merged['reminder_consent']==1
        assert merged['contact']==''
        # Reopening the database/backfill does not overwrite deliberately edited profile data.
        ServiceLeadStore(tmp_path/'leads.db')
        assert (await profile(other))['contact']==''
        roles=await (await other.get('/api/cabinets')).json()
        assert roles==dict(client=True,company=False,provider=False,admin=False)
        await company(other)
        assert (await (await other.get('/api/cabinets')).json())['company']
        await post(other,'logout',{})
        assert not (await (await other.get('/api/cabinets')).json())['company']
        await login(manager,42)
        assert (await (await manager.get('/api/cabinets')).json())['admin']
        record=await (await manager.get('/api/customer/registry/'+first['number'])).json()
        assert temporary in record['aliases']
        assert len(record['services'])==2
        old=await (await manager.get('/api/customer/registry/'+temporary)).json()
        assert old['number']==first['number']

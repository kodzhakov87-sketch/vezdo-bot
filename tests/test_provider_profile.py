import json

import pytest
from app.service_photos import ServiceLeadStore
from test_client_portal import clients, login, lead_body
from test_service_workflow import call, jobs, act


PROFILE=dict(name='Provider test',contact='provider@example.test',city='Budva',description='Air conditioning services',categories=['climate'],country='ME',consent=True)


@pytest.mark.asyncio
async def test_profile_limits_idempotent_review_and_private_page(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        assert (await call(provider,'provider?role=provider',PROFILE)).status==401
        for language in ['ru','en','me']:
            response=await provider.get('/'+language+'/provider/profile')
            assert response.status==200 and 'noindex' in response.headers['X-Robots-Tag']
            assert 'provider-profile' in await response.text()
        await login(provider,600);await login(manager,42)
        # User data is a prefill only. Saving a provider profile does not rewrite it.
        headers={'X-VEZDOM-Request':'1','Origin':'https://vezdom.com'}
        customer=dict(name='Preferred name',contact='own@example.test',city='Tivat',reminder_consent=False)
        assert (await provider.post('/api/customer/profile',json=customer,headers=headers)).status==200
        meta=await (await provider.get('/api/workflow/session')).json()
        assert meta['profile_defaults']=={key:customer[key] for key in ['name','contact','city']}
        for payload,fields in [({**PROFILE,'name':'x'*101},['name']),({**PROFILE,'city':''},['city']),({**PROFILE,'contact':'x'*181},['contact']),({**PROFILE,'description':'x'*1501},['description']),({**PROFILE,'categories':[]},['categories']),({**PROFILE,'categories':[{}]},['categories']),({**PROFILE,'country':'XX'},['country'])]:
            response=await call(provider,'provider?role=provider',payload)
            assert response.status==400
            assert list((await response.json())['fields'])==fields
        assert (await call(provider,'provider?role=provider',PROFILE)).status==200
        profiles=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'];principal=profiles[0]['principal']
        assert len(profiles)==1
        assert (await call(manager,'providers/review?role=admin',dict(principal=principal,state='approved'))).status==200
        with ServiceLeadStore(tmp_path/'leads.db').connect() as db:before=db.execute('SELECT count(*) FROM wf_notifications').fetchone()[0]
        for _ in range(2):
            response=await call(provider,'provider?role=provider',PROFILE)
            assert (await response.json())==dict(ok=True,changed=False,state='approved')
        with ServiceLeadStore(tmp_path/'leads.db').connect() as db:assert db.execute('SELECT count(*) FROM wf_notifications').fetchone()[0]==before
        actual=await (await provider.get('/api/customer/profile')).json()
        assert actual['name']==customer['name'] and actual['contact']==customer['contact']
        assert (await (await provider.get('/api/cabinets?version=2')).json())['provider_state']=='approved'


@pytest.mark.asyncio
async def test_verified_email_account_creates_only_its_own_provider_profile(tmp_path,monkeypatch):
    from test_account_entry import account_clients,code
    async with account_clients(tmp_path,monkeypatch) as ((provider,other),sent,app):
        assert (await call(provider,'email/code',dict(email='provider@example.test'))).status==200
        assert (await call(provider,'email/verify',dict(email='provider@example.test',code=code(sent)))).status==200
        assert (await call(provider,'provider?role=provider',PROFILE)).status==200
        own=await (await provider.get('/api/workflow/session')).json()
        assert own['provider']['state']=='pending' and own['provider']['profile']['name']==PROFILE['name']
        other_meta=await (await other.get('/api/workflow/session')).json()
        assert not other_meta['signed'] and other_meta['provider'] is None
        assert not (await (await other.get('/api/cabinets?version=2')).json())['provider']


@pytest.mark.asyncio
async def test_profile_edit_preserves_assignments_ledger_and_customer_access(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        body={**lead_body(),'category':'climate'}
        identifier=(await (await client.post('/api/service-requests',json=body)).json())['id']
        await login(client,500);await login(manager,42);await login(provider,600)
        await call(provider,'provider?role=provider',PROFILE)
        profile=(await (await manager.get('/api/workflow/providers?role=admin')).json())['providers'][0]
        principal=profile['principal']
        await call(manager,'providers/review?role=admin',dict(principal=principal,state='approved'))
        await act(manager,'admin',identifier,'publish',reviewed=True)
        await act(provider,'provider',identifier,'interest',note='I can help')
        await act(manager,'admin',identifier,'quote',provider=principal,amount='100',rate='12',terms='Agreed work')
        await act(provider,'provider',identifier,'approve_terms',quote_version=1,consent=True)
        await act(client,'client',identifier,'approve_quote',quote_version=1,consent=True)
        await act(manager,'admin',identifier,'release')
        own=(await (await provider.post('/api/service-requests',json=lead_body())).json())['id']
        assert (await call(provider,'provider?role=provider',{**PROFILE,'description':'Changed services'})).status==200
        assert await jobs(provider,'provider')==[]  # Work access is paused as disclosed until reviewed.
        assert [j['id'] for j in await jobs(provider,'client')]==[own]
        with ServiceLeadStore(tmp_path/'leads.db').connect() as db:
            job=dict(db.execute('SELECT * FROM wf_jobs WHERE lead_id=?',(identifier,)).fetchone())
            assert job['provider']==principal and job['phase']=='assigned' and job['released']==1
            assert db.execute('SELECT fee FROM wf_ledger WHERE lead_id=?',(identifier,)).fetchone()[0]==1200
        await call(manager,'providers/review?role=admin',dict(principal=principal,state='approved'))
        assert (await jobs(provider,'provider'))[0]['id']==identifier

import json
import sqlite3
import uuid

import pytest

from app.service_photos import ServiceLeadStore
from app.service_site import validate_service_request
from app.service_workflow import WorkflowStore
from test_client_portal import clients, lead_body, login
from test_service_workflow import call, jobs


async def approve(client, manager, name='LOCAL provider'):
    profile=dict(name=name,contact='provider@example.test',city='Budva',
                 description='LOCAL work only',categories=['other'],consent=True)
    assert (await call(client,'provider?role=provider',profile)).status==200
    principal=(await (await client.get('/api/workflow/session')).json())['identity']
    assert (await call(manager,'providers/review?role=admin',
                       dict(principal=principal,state='approved'))).status==200
    return principal


@pytest.mark.asyncio
async def test_reviewed_summary_and_server_side_self_interest_and_assignment(tmp_path):
    async with clients(tmp_path) as (customer,manager,provider):
        body=lead_body();body.update(message='PRIVATE NAME. Exact address 4 Proleterske. user@example.test',
                                     city='PRIVATE full address',details='PRIVATE family information',timing='PRIVATE timing')
        identifier=(await (await customer.post('/api/service-requests',json=body)).json())['id']
        await login(customer,500);await login(manager,42);await login(provider,600)
        own_principal=await approve(customer,manager,'LOCAL owner')
        await approve(provider,manager)
        assert await jobs(provider,'provider')==[]

        async def publish(**data):
            current=(await jobs(manager,'admin'))[0]
            return await call(manager,'jobs/'+identifier+'/action?role=admin',dict(
                action='publish',version=current['version'],reviewed=True,mutation_id=str(uuid.uuid4()),**data))

        assert (await publish()).status==400
        assert (await publish(summary='Write user@example.test',public_city='Budva')).status==400
        assert (await publish(summary='Assemble furniture',public_city='Contact @somebody')).status==400
        assert (await publish(summary='Assemble two shelves',public_city='Budva',public_timing='This week')).status==200
        visible=(await jobs(provider,'provider'))[0]
        assert visible['answers']==dict(city='Budva',timing='This week',message='Assemble two shelves')
        assert 'PRIVATE' not in json.dumps(visible) and 'Proleterske' not in json.dumps(visible)
        assert visible['publication_version']==1
        assert (await jobs(customer,'client'))[0]['answers']['message']==body['message']
        assert await jobs(customer,'provider')==[]
        current=(await jobs(manager,'admin'))[0]
        action=dict(action='interest',version=current['version'],mutation_id=str(uuid.uuid4()))
        assert (await call(customer,'jobs/'+identifier+'/action?role=provider',action)).status==404
        for suffix in ('photo','messages','threads'):
            assert (await customer.get('/api/workflow/jobs/'+identifier+'/'+suffix+'?role=provider')).status==404
        assert (await call(customer,'jobs/'+identifier+'/messages?role=provider',dict(
            provider=own_principal,body='LOCAL self message',mutation_id=str(uuid.uuid4())))).status==404
        # Even a historic self-bid must not let the manager bypass the assignment guard.
        with sqlite3.connect(tmp_path/'leads.db') as db:
            db.execute("INSERT INTO wf_bids VALUES(?,?,'interested','LOCAL old bid')",(identifier,own_principal))
        quote=dict(action='quote',version=current['version'],mutation_id=str(uuid.uuid4()),
                   provider=own_principal,amount='100',rate='10',terms='LOCAL terms')
        result=await call(manager,'jobs/'+identifier+'/action?role=admin',quote)
        assert result.status==400 and (await result.json())['error']=='cannot_assign_owner'
        assert (await publish(summary='Assemble two shelves',public_city='Budva',public_timing='This week')).status==200
        assert (await jobs(manager,'admin'))[0]['publication_version']==1


@pytest.mark.parametrize('user_id',[500,-1])
def test_ownership_guard_covers_telegram_and_verified_email_identities(tmp_path,user_id):
    store=ServiceLeadStore(tmp_path/'local.db')
    portal=store.portal
    before=portal.create_session()
    token=portal.login(before,portal.challenge(before),{'id':user_id,'name':'LOCAL verified identity'})
    owner=portal.session(token)
    identifier=store.save(validate_service_request(lead_body()),str(uuid.uuid4()),[],owner=owner)
    workflow=WorkflowStore(store)
    principal=workflow.principal(owner)
    with store.connect() as db:
        db.execute("INSERT INTO wf_providers VALUES(?,?,'approved',0)",
                   (principal,json.dumps(dict(categories=['other']))))
        db.execute("INSERT INTO wf_jobs(lead_id,published,public_summary,public_city) VALUES(?,1,'Reviewed shelves','Budva')",(identifier,))
        assert workflow.provider_owns(db,principal,identifier)
        assert not workflow.visible(db,owner,identifier,'provider',principal)
        assert workflow.visible(db,owner,identifier,'client',principal)


@pytest.mark.asyncio
async def test_legacy_publication_without_review_is_not_silently_exposed(tmp_path):
    async with clients(tmp_path) as (customer,manager,provider):
        identifier=(await (await customer.post('/api/service-requests',json=lead_body())).json())['id']
        await login(manager,42);await login(provider,600)
        principal=await approve(provider,manager)
        with sqlite3.connect(tmp_path/'leads.db') as db:
            db.execute("INSERT INTO wf_jobs(lead_id,published,phase,version) VALUES(?,1,'searching',7)",(identifier,))
        assert await jobs(provider,'provider')==[]
        current=(await jobs(manager,'admin'))[0]
        assert current['published']==1 and current['version']==7 and current['answers']['message']
        # A historical selected job remains assigned; only its unreviewed source text is withheld.
        with sqlite3.connect(tmp_path/'leads.db') as db:
            db.execute("UPDATE wf_jobs SET provider=?,phase='provider_review',amount=10000,quote_version=3 WHERE lead_id=?",(principal,identifier))
        selected=(await jobs(provider,'provider'))[0]
        assert selected['selected'] and selected['quote_version']==3 and selected['amount']==10000
        assert selected['answers']==dict(city='',timing='',message='')

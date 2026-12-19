import json

import pytest

from app.service_site import validate_service_request
from app.site_config import DEFAULT_COUNTRY, LANGUAGES, country_copy, route, term
from test_client_portal import clients, lead_body, login


def test_country_locale_routes_and_glossary_contract():
    assert DEFAULT_COUNTRY == 'ME'
    assert LANGUAGES['me']['name'] == 'Crnogorski'
    assert LANGUAGES['me']['html'] == 'cnr-Latn' and LANGUAGES['me']['hreflang'] == 'sr-ME'
    assert country_copy('ru')['in'] == 'в Черногории'
    assert route('customer', 'me') == '/me/requests'
    assert route('rental_provider','en',company='../wrong') == '/en/car-rental/providers/..%2Fwrong'
    assert term('provider.become','ru') == 'Стать исполнителем'
    assert validate_service_request(lead_body())['country'] == 'ME'
    for bad in ('RS', '', None, False, 1, [], {}):
        with pytest.raises(ValueError):
            validate_service_request({**lead_body(),'country':bad})


@pytest.mark.asyncio
async def test_country_is_private_stored_visible_to_manager_and_legacy_replay(tmp_path):
    async with clients(tmp_path) as (customer,manager,_):
        body=lead_body()
        response=await customer.post('/api/service-requests',json=body)
        assert response.status==201
        identifier=(await response.json())['id']
        await login(customer,500)
        await login(manager,42)
        jobs=(await (await manager.get('/api/workflow/jobs?role=admin')).json())['jobs']
        assert next(j for j in jobs if j['id']==identifier)['country']=='ME'
        assert (await customer.get('/api/customer/registry')).status==404
        response=await customer.get('/ru/services/home-repair')
        assert '<input type="hidden" name="country" value="ME"' in await response.text()
        from test_service_photos import multipart
        assert (await customer.post('/api/service-requests',json={**lead_body(),'country':'RS'})).status==400
        assert (await customer.post('/api/service-requests-with-photo',data=multipart({**lead_body(),'country':'RS'}))).status==400
        # Keep compatibility with pending browser retries from the previous release.
        import sqlite3,hashlib
        with sqlite3.connect(tmp_path/'leads.db') as db:
            old=json.loads(db.execute('SELECT payload FROM estate_leads WHERE id=?',(identifier,)).fetchone()[0])
            old.pop('country')
            encoded=json.dumps(old,ensure_ascii=False,sort_keys=True)
            db.execute('UPDATE estate_leads SET payload=?,payload_hash=? WHERE id=?',
                       (encoded,hashlib.sha256(encoded.encode()).hexdigest(),identifier))
        replay=await customer.post('/api/service-requests',json=body)
        assert replay.status in (200,201) and (await replay.json())['id']==identifier

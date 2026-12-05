import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_estate_catalog import demo_settings, property_data

from app.estate_catalog import save_property, validate_property
from app.estate_web import WEB_DIR, create_app


def test_optional_characteristics_and_six_languages():
    data = property_data()
    data.update(beach_distance=250, total_floors=8, year_built=2024, terrace_area=12.5,
                lift=True, furnished=False, property_condition='new', video_url='https://example.com/video',
                floorplan='/media/' + 'a' * 32 + '.jpg')
    data['title']['ar'] = 'شقة'
    clean = validate_property(data)
    assert clean['terrace_area'] == 12.5 and clean['title']['ar'] == 'شقة'
    for key, value in [('lift', 1), ('beach_distance', -1), ('total_floors', 2.5),
                       ('video_url', 'javascript:alert(1)'), ('floorplan', 'http://unsafe.example/plan'),
                       ('property_condition', [])]:
        with pytest.raises(ValueError):
            validate_property({**data, key: value})


@pytest.mark.asyncio
async def test_public_routes_and_site_configuration_persist(tmp_path):
    settings = demo_settings(tmp_path)
    data = property_data()
    data.update(status='available', images=['https://example.com/photo.jpg'], lift=True, beach_distance=100)
    property = save_property(settings, WEB_DIR, data)
    client = TestClient(TestServer(create_app(settings)))
    await client.start_server()
    try:
        response = await client.get('/ru/property/' + property['id'])
        assert response.status == 200 and 'Новая квартира' in await response.text()
        assert (await client.get('/de/city/kotor')).status == 200
        assert (await client.get('/ru/property/missing')).status == 404
        assert (await client.get('/xx')).status == 404
        catalog = await (await client.get('/api/catalog')).json()
        assert catalog['properties'][0]['lift'] is True
        config = await (await client.get('/api/site')).json()
        config['name'] = 'Test advisor'
        assert (await client.put('/api/admin/site', json=config)).status == 200
        assert (await client.put('/api/admin/site', json=config, headers={'Origin': 'https://other.example'})).status == 403
        assert (await (await client.get('/api/site')).json())['name'] == 'Test advisor'
        config['telegram'] = 'bad/link'
        assert (await client.put('/api/admin/site', json=config)).status == 400
        assert 'Disallow: /' in await (await client.get('/robots.txt')).text()
    finally:
        await client.close()
    client = TestClient(TestServer(create_app(settings)))
    await client.start_server()
    try:
        assert (await (await client.get('/api/site')).json())['name'] == 'Test advisor'
    finally:
        await client.close()

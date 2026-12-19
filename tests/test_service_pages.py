import json
import re
import uuid
from html.parser import HTMLParser

import pytest
from aiohttp.test_utils import TestClient, TestServer
from app.estate_web import EstateSettings, create_app
from app.service_pages import SERVICE_PAGES, PAGE_LANGUAGES, HTML_LANGUAGES, HREFLANGS
from app.service_photos import ServiceLeadStore


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


@pytest.mark.asyncio
async def test_all_service_pages_are_crawlable_and_select_the_correct_category(tmp_path):
    settings = EstateSettings(estate_demo=True, estate_services_enabled=True,
                              estate_public_url='https://vezdom.com', estate_database_path=tmp_path/'leads.db')
    async with TestClient(TestServer(create_app(settings))) as client:
        for language in PAGE_LANGUAGES:
            for page in SERVICE_PAGES:
                path = f'/{language}/services/{page["slug"]}'
                response = await client.get(path)
                text = await response.text()
                assert response.status == 200
                doc = Document(text)
                assert sum(tag == 'h1' for tag, _ in doc.tags) == 1
                assert ('html', {'lang': HTML_LANGUAGES[language], 'translate': 'no'}) in doc.tags
                links = [attrs for tag, attrs in doc.tags if tag == 'link']
                assert any(a.get('rel') == 'canonical' and a.get('href') == 'https://vezdom.com'+path for a in links)
                assert {a['hreflang']: a['href'] for a in links if a.get('rel') == 'alternate'} == {
                    HREFLANGS[lang]: f'https://vezdom.com/{lang}/services/{page["slug"]}' for lang in PAGE_LANGUAGES} | {'x-default': 'https://vezdom.com/en/services/'+page['slug']}
                assert any(tag=='select' and a.get('name')=='category' and 'disabled' in a for tag,a in doc.tags)
                selected = [a['value'] for tag, a in doc.tags if tag == 'option' and 'selected' in a]
                assert selected == [page['category']]
                body = next(a for tag, a in doc.tags if tag == 'body')
                assert body['data-service-category'] == page['category']
                assert body['data-service-slug'] == page['slug']
                schema = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)[1])
                nodes = schema if isinstance(schema, list) else schema.get('@graph', [schema])
                faq = next(node for node in nodes if node['@type'] == 'FAQPage')
                assert len(faq['mainEntity']) == 4
                assert (await client.get(path+'/', allow_redirects=False)).status == 308
        assert (await client.get('/me/services/missing')).status == 404
        response = await client.get('/cnr', allow_redirects=False)
        assert response.status == 301 and response.headers['Location'] == '/me'


@pytest.mark.asyncio
async def test_montenegrin_client_and_partner_requests_keep_language_and_deduplicate(tmp_path):
    settings = EstateSettings(estate_demo=True, estate_services_enabled=True, estate_database_path=tmp_path/'leads.db')
    async with TestClient(TestServer(create_app(settings))) as client:
        for role in ['client', 'partner']:
            body = dict(language='me', role=role, category='climate', name='Test',
                        contact='test@example.com', city='Budva', message='Test: čišćenje klima-uređaja.',
                        consent=True, payment='invoice', request_key=str(uuid.uuid4()))
            response = await client.post('/api/service-requests', json=body)
            assert response.status == 201, await response.text()
            identifier = (await response.json())['id']
            assert (await (await client.post('/api/service-requests', json=body)).json())['id'] == identifier
        rows = ServiceLeadStore(settings.estate_database_path).recent()
        assert len(rows) == 2
        payloads = [json.loads(row['payload']) for row in rows]
        assert {p['role'] for p in payloads} == {'client', 'partner'}
        assert all(p['language'] == 'me' and p['category'] == 'climate' for p in payloads)

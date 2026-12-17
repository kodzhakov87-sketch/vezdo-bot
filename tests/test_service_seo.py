import re
import xml.etree.ElementTree as ET
import pytest
from aiohttp.test_utils import TestClient,TestServer
from app.estate_web import EstateSettings,create_app
from app.service_pages import PAGE_LANGUAGES,HREFLANGS
from site_contract import public_urls

@pytest.mark.asyncio
async def test_service_crawl_boundaries_and_verification(tmp_path):
    settings=EstateSettings(estate_demo=False,bot_token='123456789:TEST_ONLY_NOT_A_REAL_TOKEN',admin_ids='123456789',estate_services_enabled=True,estate_public_url='https://vezdom.com',estate_google_site_verification='test-verification-token',estate_database_path=tmp_path/'test.db',estate_catalog_path=tmp_path/'catalog.json',estate_preview_catalog_path=tmp_path/'preview.json')
    async with TestClient(TestServer(create_app(settings))) as client:
        root=await client.get('/?utm_source=test',allow_redirects=False)
        assert root.status==301 and root.headers['Location']=='/ru?utm_source=test'
        for path in ['/ru','/en','/ru/partners','/en/partners']:
            response=await client.get(path);text=await response.text()
            assert response.status==200 and 'X-Robots-Tag' not in response.headers
            assert '<meta name="google-site-verification" content="test-verification-token">' in text
            assert len(re.findall('<h1',text))==1
            assert r'\n</head>' not in text
        for path in ['/not-a-page','/not-a-language/partners']:
            assert (await client.get(path,allow_redirects=False)).status==404
        old=await client.get('/de?utm_source=old',allow_redirects=False)
        assert old.status==301 and old.headers['Location']=='/en?utm_source=old'
        for path in ['/estate','/static/redesign/ru/index.html']:
            response=await client.get(path)
            assert response.status==200 and response.headers['X-Robots-Tag']=='noindex, follow'
        css=await client.get('/assets/design.css')
        assert css.status==200 and 'X-Robots-Tag' not in css.headers
        sitemap=ET.fromstring(await (await client.get('/sitemap.xml')).text())
        ns={'s':'http://www.sitemaps.org/schemas/sitemap/0.9','h':'http://www.w3.org/1999/xhtml'}
        locations=[item.find('s:loc',ns).text for item in sitemap]
        assert set(locations)==public_urls() and len(locations)==len(set(locations))
        assert not any(part in url for url in locations for part in
                       ('/_office','/requests','/provider','/sign-in','/company'))
        for url in sitemap:
            loc=url.find('s:loc',ns).text
            suffix='/'+'/'.join(loc.split('/')[4:]) if len(loc.split('/'))>4 else ''
            assert {link.attrib['hreflang']:link.attrib['href'] for link in url.findall('h:link',ns)}=={HREFLANGS[lang]:'https://vezdom.com/'+lang+suffix for lang in PAGE_LANGUAGES}
        assert 'Disallow: /\n' not in await (await client.get('/robots.txt')).text()

@pytest.mark.asyncio
async def test_preview_cannot_be_indexed(tmp_path):
    settings=EstateSettings(estate_demo=True,estate_services_enabled=True,estate_database_path=tmp_path/'test.db',estate_preview_catalog_path=tmp_path/'preview.json')
    async with TestClient(TestServer(create_app(settings))) as client:
        assert 'noindex' in (await client.get('/ru')).headers['X-Robots-Tag']

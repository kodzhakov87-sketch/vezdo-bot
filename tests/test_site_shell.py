from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from site_contract import public_urls
from test_client_portal import clients, login


class Elements(HTMLParser):
    def __init__(self,source):
        super().__init__();self.nodes=[];self.feed(source)
    def handle_starttag(self,tag,attrs):self.nodes.append((tag,dict(attrs)))


def check_shell(source,public=True):
    nodes=Elements(source).nodes
    assert len([a for tag,a in nodes if tag=='header' and a.get('class')=='site-header'])==1
    assert len([a for tag,a in nodes if tag=='footer' and a.get('class')=='site-footer'])==1
    assert len([a for tag,a in nodes if tag=='svg' and a.get('class')=='brand-logo'])==2
    assert len([a for tag,a in nodes if tag=='a' and a.get('data-site-language')])==6
    for name in ['cookie-accept','cookie-reject']:
        assert len([a for tag,a in nodes if a.get('id')==name])==1
    ids=[a['id'] for _,a in nodes if 'id' in a]
    assert len(ids)==len(set(ids))
    assert any(a.get('data-cookie-settings') is None and 'data-cookie-settings' in a for _,a in nodes)
    assert any(a.get('href')=='mailto:info@vezdom.com' for _,a in nodes)
    if public:
        assert not any(a.get('href','').startswith('/_office') or a.get('href','').endswith('/car-rental/company') for tag,a in nodes if tag=='a')
    assert '4. Proleterske bb' in source


@pytest.mark.asyncio
async def test_one_shell_for_public_and_private_page_families(tmp_path):
    async with clients(tmp_path) as (client,manager,provider):
        for url in public_urls():
            path=urlsplit(url).path
            response=await client.get(path)
            assert response.status==200,path
            check_shell(await response.text())
        for lang in ['ru','en','me']:
            for suffix in ['requests','provider','sign-in','privacy']:
                response=await client.get(f'/{lang}/{suffix}')
                assert response.status==200,(lang,suffix)
                check_shell(await response.text(),public=False)
        await login(manager,42)
        for path in ['/_office','/_office/customers','/_office/rentals']:
            for lang in ['ru','en','me']:
                response=await manager.get(path+'?lang='+lang)
                assert response.status==200,(path,lang)
                check_shell(await response.text(),public=False)


@pytest.mark.asyncio
async def test_shared_auth_scripts_once_and_no_duplicate_hero_primary(tmp_path):
    async with clients(tmp_path) as (client,*_):
        response=await client.get('/en')
        source=await response.text();nodes=Elements(source).nodes
        for name in ['site-config','auth','auth-ui','consent','header']:
            assert len([a for tag,a in nodes if tag=='script' and a.get('src','').startswith('/assets/'+name+'.js')])==1
        hero=source.split('<section class="hero',1)[1].split('</section>',1)[0]
        assert 'class="btn" href="#request"' not in hero
        dock=source.split('<div class="dock"',1)[1].split('</div>',1)[0]
        assert 'instagram' not in dock

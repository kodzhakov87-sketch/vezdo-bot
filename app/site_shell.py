"""One server-rendered header/footer for generated pages and dynamic modules."""
from datetime import datetime
from html import escape as e
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from app.site_config import CONFIG, LANGUAGES, country, country_copy, route

ASSET_VERSION='20261219-release'
LOGO=(Path(__file__).parent/'web/redesign/assets/logo.svg').read_text(encoding='utf-8').replace('role="img" aria-label="VEZDOM"','class="brand-logo" aria-hidden="true" focusable="false"')
ICONS={
 'telegram':'<path d="m2 11 19-8-3 18-6-5-3 3 1-6 7-6-9 6z"/>',
 'whatsapp':'<path d="M3 20l1-4a8 8 0 1 1 3 3zM8 7c0 5 4 9 8 9l1-2-3-2-1 1-2-2 1-1-2-3z"/>',
 'instagram':'<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r=".8"/>',
 'email':'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 6 9 7 9-7"/>',
 'phone':'<path d="M7 3 4 4c-3 5 9 17 14 14l2-3-4-3-2 2-4-4 1-3z"/>',
}


def icon(name):
    return '<svg class="contact-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">'+ICONS[name]+'</svg>'


def brand(language):
    return f'<a class="brand" href="{route("home",language)}" aria-label="VEZDOM">{LOGO}</a>'


def language_target(path, language):
    if path.startswith('/_office'):
        return path+'?lang='+language
    return re.sub(r'^/(ru|en|me)(?=/|$)','/'+language,path)


def languages(language,path,footer=False,targets=None):
    copy=CONFIG['shell'][language]
    links=''.join(f'<a href="{e(targets[lang] if targets else language_target(path,lang),quote=True)}" lang="{LANGUAGES[lang]["html"]}" data-site-language="{lang}"'+(' aria-current="page"' if lang==language else '')+'>'+e(LANGUAGES[lang]['name'])+'</a>' for lang in LANGUAGES)
    if footer:return '<nav class="langs footer-languages" aria-label="'+e(copy['language'])+'">'+links+'</nav>'
    return f'<details class="language-menu langs"><summary aria-label="{e(copy["language"])}"><span class="language-name" data-shell-current-language>{e(LANGUAGES[language]["name"])}</span><span class="language-code" aria-hidden="true">{language.upper()}</span></summary><div class="language-options">{links}</div></details>'


def header(language,path,targets=None):
    copy=CONFIG['shell'][language];home=route('home',language)
    provider=path.endswith('/partners') or '/provider' in path
    nav=''.join(f'<a data-shell-nav="{key}" href="{href}"'+(' aria-current="page"' if key==('providers' if provider else 'customers') else '')+'>'+e(copy[key])+'</a>' for key,href in [('services',home+'#services'),('how',home+'#how'),('customers',home),('providers',route('partners',language))])
    primary=route('sign_in',language)+'?intent=provider' if provider else home+'#request'
    return f'''<header class="site-header"><div class="wrap bar">{brand(language)}
<details class="site-menu" open><summary aria-label="{e(copy['menu'])}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg><span data-shell-label="menu">{e(copy['menu'])}</span></summary><nav class="site-nav" aria-label="{e(copy['menu'])}">{nav}<a class="mobile-request-link" data-shell-label="requests" href="{route('customer',language)}">{e(copy['requests'])}</a><a class="mobile-register" data-menu-register data-shell-label="register" href="{route('sign_in',language)}?intent=register">{e(copy['register'])}</a></nav></details>
<a class="btn header-primary" data-shell-primary href="{primary}">{e(copy['profile' if provider else 'task'])}</a>
<div class="cabinet-control" data-account-control><a class="btn btn-outline" data-shell-sign-in href="{route('sign_in',language)}">{e(copy['sign_in'])}</a><a class="account-register" data-shell-register href="{route('sign_in',language)}?intent=register">{e(copy['register'])}</a></div>{languages(language,path,targets=targets)}</div></header>'''


def footer(language,path,targets=None):
    copy=CONFIG['shell'][language];market=country();home=route('home',language)
    links=''.join(f'<a data-shell-label="{key}" href="{href}">{e(copy[key])}</a>' for key,href in [('customers',home),('providers',route('partners',language)),('requests',route('customer',language)),('privacy',route('privacy',language))])
    contacts=''.join(f'<a href="{e(href,quote=True)}"'+(' target="_blank" rel="noopener noreferrer"' if key in {'whatsapp','telegram','instagram'} else '')+f'>{icon(key)}<span>{e(label)}</span></a>' for key,href,label in [('phone','tel:'+market['phone'],market['phone_display']),('email','mailto:'+market['email'],market['email']),('whatsapp',market['whatsapp'],'WhatsApp'),('telegram',market['telegram'],'Telegram'),('instagram',market['instagram'],'Instagram')])
    year=datetime.now(ZoneInfo(market['time_zone'])).year
    return f'''<footer class="site-footer"><div class="wrap foot"><div>{brand(language)}<p data-shell-label="tagline">{e(copy['tagline'])}</p>{languages(language,path,True,targets)}</div><nav class="footer-nav">{links}<button type="button" data-cookie-settings data-shell-label="cookies">{e(copy['cookies'])}</button></nav><div class="contacts">{contacts}<address>{e(country_copy(language)['address'])}</address></div></div><div class="wrap footer-meta">© {year} VEZDOM</div></footer>'''


def consent(language):
    copy=CONFIG['shell'][language]
    return f'''<aside class="cookies" aria-label="{e(copy['cookies'])}" hidden><p data-shell-label="cookie_text">{e(copy['cookie_text'])}</p><div><button type="button" class="btn btn-outline" id="cookie-reject" data-shell-label="reject">{e(copy['reject'])}</button><button type="button" class="btn" id="cookie-accept" data-shell-label="accept">{e(copy['accept'])}</button></div></aside>'''


def apply_shell(document,language,path,targets=None):
    copy=CONFIG['shell'][language]
    document=re.sub(r'(<html\b[^>]*\blang=")[^"]*',lambda m:m[1]+LANGUAGES[language]['html'],document,count=1)
    def body_language(match):
        tag=re.sub(r'\sdata-language="[^"]*"','',match[0])
        return tag[:-1]+f' data-language="{language}">'
    document=re.sub(r'<body\b[^>]*>',body_language,document,count=1)
    if re.search(r'/(requests|provider(?:/profile)?|car-rental/company)$',path) or path.startswith('/_office'):
        document=re.sub(r'<a class="workspace-back"[^>]*>.*?</a>','',document,flags=re.S)
        back=f'<a class="workspace-back" data-shell-label="home" href="{route("home",language)}">{e(copy["home"])}</a>'
        document=re.sub(r'(<main\b[^>]*>)',lambda m:m[1]+back,document,count=1)
    privacy=f'<dialog id="privacy"><div class="dialog-inner"><button type="button" class="dialog-close">{e(copy["close"])}</button><h2>{e(copy["privacy"])}</h2><p>{e(copy["privacy_note"])}</p><p><a href="{route("privacy",language)}">{e(copy["privacy"])}</a></p></div></dialog>'
    document=re.sub(r'<dialog\b[^>]*id="privacy"[^>]*>.*?</dialog>',lambda _:privacy,document,flags=re.S)
    # The persistent header/dock supplies the primary; keep the manager action in hero.
    def simplify_hero(match):
        return re.sub(r'<a\b(?=[^>]*class="btn")(?=[^>]*href="#request")[^>]*>.*?</a>','',match[0],count=1,flags=re.S)
    document=re.sub(r'<section\b[^>]*class="[^"]*hero[^"]*"[^>]*>.*?</section>',simplify_hero,document,flags=re.S)
    def simplify_dock(match):
        return re.sub(r'<a\b[^>]*href="[^"]*instagram[^>]*>.*?</a>','',match[0],flags=re.S)
    document=re.sub(r'<div class="dock"[^>]*>.*?</div>',simplify_dock,document,flags=re.S)
    def simplify_about(match):
        return re.sub(r'<div class="contacts"[^>]*>.*?</div>','',match[0],flags=re.S)
    document=re.sub(r'<section\b[^>]*id="about"[^>]*>.*?</section>',simplify_about,document,flags=re.S)
    document=re.sub(r'<header\b[^>]*>.*?</header>',lambda _:header(language,path,targets),document,count=1,flags=re.S)
    if re.search(r'<footer\b',document):
        document=re.sub(r'<footer\b[^>]*>.*?</footer>',lambda _:footer(language,path,targets),document,count=1,flags=re.S)
    else:document=document.replace('</body>',footer(language,path,targets)+'</body>')
    document=re.sub(r'<aside class="cookies"[^>]*>.*?</aside>','',document,flags=re.S)
    document=document.replace('</body>',consent(language)+'</body>')
    for filename in ['site-config.js','auth.js','analytics.js','consent.js','auth-ui.js','header.js']:
        document=re.sub(r'<script defer src="/assets/'+re.escape(filename)+r'[^\"]*"></script>','',document)
    scripts=''.join(f'<script defer src="/assets/{filename}?v={ASSET_VERSION}"></script>' for filename in ['site-config.js','auth.js','analytics.js','consent.js','auth-ui.js','header.js'])
    # Shared controllers must run before their page adapters.
    document=document.replace('</title>','</title>'+scripts,1)
    document=re.sub(r'<link rel="stylesheet" href="/assets/auth-ui\.css[^\"]*">','',document)
    document=re.sub(r'<link rel="stylesheet" href="/assets/shell\.css[^\"]*">','',document)
    document=document.replace('</head>',f'<link rel="stylesheet" href="/assets/shell.css?v={ASSET_VERSION}"><link rel="stylesheet" href="/assets/auth-ui.css?v={ASSET_VERSION}"></head>',1)
    document=re.sub(r'(/assets/[\w./-]+\.(?:css|js))(?:\?v=[\w.-]+)?(?=")',lambda m:m[1]+'?v='+ASSET_VERSION,document)
    document=document.replace('/static/assets/apple-touch-icon.png','/assets/apple-touch-icon.png')
    image='https://vezdom.com/assets/og-vezdom-'+language+'.png?v='+ASSET_VERSION
    document=re.sub(r'https://vezdom.com/assets/og-vezdom-[\w-]+\.png(?:\?v=[\w-]+)?',image,document)
    if path.endswith('/privacy') or path.endswith('/car-rental'):
        base='https://vezdom.com'
        suffix=path[3:]
        url=base+path
        extra='<link rel="alternate" hreflang="x-default" href="'+base+'/en'+suffix+'">'
        title=re.search(r'<title>(.*?)</title>',document,re.S)[1]
        if path.endswith('/privacy'):
            extra+='<link rel="canonical" href="'+url+'">'+''.join('<link rel="alternate" hreflang="'+item['hreflang']+'" href="'+base+'/'+code+suffix+'">' for code,item in LANGUAGES.items())
            extra+=f'<meta name="description" content="{title}"><meta property="og:title" content="{title}"><meta property="og:description" content="{title}"><meta property="og:image" content="{image}">'
        extra+=f'<meta property="og:url" content="{url}"><meta property="og:image:alt" content="{title}">'
        document=document.replace('</head>',extra+'</head>',1)
    return document

"""Server-rendered account entry. JSON and HTML share the same email operations."""
import html
import re
import time
from urllib.parse import unquote, urlencode, urlsplit

from aiohttp import web
from app.client_portal import digest
from app.site_config import LANGUAGES, country, route


COPY = {
    'ru': dict(title='Вход в кабинет', register='Создать аккаунт', provider='Вход для исполнителя',
        email='Электронная почта', code='Код из письма', send='Получить код', verify='Войти',
        sent='Код отправлен. Он действует 10 минут.', error='Не удалось войти. Проверьте данные и попробуйте ещё раз.',
        unavailable='Вход по почте временно недоступен. Попробуйте позже.', limit='Слишком много попыток. Повторите позже.',
        home='На главную', privacy='Как мы используем данные', tg='Войти через Telegram',
        help='Без JavaScript можно войти по коду из письма. Вход и регистрация используют один аккаунт.',
        policy='Мы используем контактные данные, сведения заявки и приложенное фото для подбора исполнителя и связи по обращению. Переписка доступна менеджеру. Контакты передаются исполнителю только после согласования. Не отправляйте паспорта и банковские данные. Необязательная аналитика включается с согласия. По вопросам данных напишите на'),
    'en': dict(title='Sign in', register='Create an account', provider='Provider sign-in',
        email='Email', code='Code from your email', send='Send code', verify='Sign in',
        sent='Code sent. It is valid for 10 minutes.', error='Could not sign in. Check your details and try again.',
        unavailable='Email sign-in is temporarily unavailable. Please try later.', limit='Too many attempts. Please try later.',
        home='Home', privacy='How we use your data', tg='Sign in with Telegram',
        help='Without JavaScript, use an email code. Sign-in and registration use the same account.',
        policy='We use your contact details, request information and optional photo to find a provider and respond to your request. Managers can read the conversation. Contacts are shared with the provider only after approval. Do not send passports or bank details. Optional analytics requires consent. For data enquiries contact'),
    'me': dict(title='Prijava na nalog', register='Kreirajte nalog', provider='Prijava za izvođače',
        email='Email', code='Kod iz emaila', send='Pošaljite kod', verify='Prijavite se',
        sent='Kod je poslat. Važi 10 minuta.', error='Prijava nije uspjela. Provjerite podatke i pokušajte ponovo.',
        unavailable='Prijava emailom trenutno nije dostupna. Pokušajte kasnije.', limit='Previše pokušaja. Pokušajte kasnije.',
        home='Početna', privacy='Kako koristimo podatke', tg='Prijavite se putem Telegrama',
        help='Bez JavaScript-a možete koristiti kod iz emaila. Prijava i registracija koriste isti nalog.',
        policy='Koristimo vaše kontakt podatke, informacije iz zahtjeva i neobaveznu fotografiju da pronađemo izvođača i odgovorimo na zahtjev. Menadžer ima pristup prepisci. Kontakti se prosljeđuju izvođaču tek nakon saglasnosti. Ne šaljite pasoše i bankovne podatke. Neobavezna analitika zahtijeva saglasnost. Za pitanja o podacima pišite na'),
}


def safe_return(value, language, intent='login'):
    """Only known local destinations; never navigate to arbitrary client input."""
    fallback = route('provider' if intent == 'provider' else 'customer', language)
    if not isinstance(value, str) or len(value) > 1024:
        return fallback
    decoded = value
    for _ in range(3):
        decoded = unquote(decoded)
    if not decoded.startswith('/') or decoded.startswith('//') or '\\' in decoded or any(ord(c) < 32 for c in decoded):
        return fallback
    parsed = urlsplit(decoded)
    if parsed.netloc or parsed.scheme or parsed.query:
        return fallback
    if not re.fullmatch(r'/(ru|en|me)(?:/(?:requests|provider(?:/profile)?|partners|car-rental(?:/company)?|services/[a-z-]+))?/?', parsed.path):
        return fallback
    if parsed.fragment and not re.fullmatch(r'[A-Za-z0-9_-]{1,180}', parsed.fragment):
        return fallback
    return parsed.path + ('#' + parsed.fragment if parsed.fragment else '')


def document(language, title, body, links, private=True):
    e = html.escape
    langs = ''.join(f'<a href="{e(href, quote=True)}" lang="{lang}"' + (' aria-current="page"' if language == lang else '') + f'>{e(LANGUAGES[lang]["name"])}</a>' for lang, href in links.items())
    # S05 replaces this minimal shell for every module; auth remains a body renderer.
    return f'''<!doctype html><html lang="{LANGUAGES[language]['html']}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="{'noindex,nofollow,noarchive' if private else 'index,follow'}">
<meta name="theme-color" content="#faf8f2"><title>{e(title)} · VEZDOM</title><link rel="icon" href="/assets/favicon.svg">
<link rel="stylesheet" href="/assets/fonts.css"><link rel="stylesheet" href="/assets/design.css"><link rel="stylesheet" href="/assets/account-entry.css">
<script defer src="/assets/auth.js?v=20261218-auth"></script><script defer src="/assets/account-entry.js?v=20261218-auth"></script></head>
<body data-language="{language}"><header><div class="wrap bar"><a class="brand" href="/{language}">VEZDO<span>M</span></a><nav class="langs" aria-label="Language">{langs}</nav></div></header>
<main class="wrap account-entry" id="main"><a href="/{language}">{e(COPY[language]['home'])}</a><h1>{e(title)}</h1>{body}</main></body></html>'''


def register_account_entry(app, runtime):
    async def entry(request):
        language = request.match_info['lang']
        if language not in LANGUAGES or not runtime.settings.estate_services_enabled:
            raise web.HTTPNotFound()
        e, copy = html.escape, COPY[language]
        token = request.cookies.get(runtime.cookie, '')
        if not runtime.portal.session(token):
            token = runtime.portal.create_session()
        intent = request.query.get('intent', 'login')
        target_input = request.query.get('return', '')
        address, stage, feedback, status = '', 'send', '', 200
        if request.method == 'GET':
            with runtime.leads.connect() as db:
                pending=db.execute('SELECT email FROM wf_email_codes WHERE session_hash=? AND expires_at>? ORDER BY expires_at DESC LIMIT 1',(digest(token),int(time.time()))).fetchone()
            if pending:
                address,stage=pending['email'],'verify'
        if request.method == 'POST':
            from urllib.parse import urlparse
            public = urlparse(runtime.settings.estate_public_url)
            origin = public.scheme + '://' + public.netloc
            if request.headers.get('Origin') not in {None, origin}:
                raise web.HTTPForbidden()
            if request.content_length and request.content_length > 8000:
                raise web.HTTPRequestEntityTooLarge(max_size=8000, actual_size=request.content_length)
            value = await request.post()
            if any(not isinstance(v, str) for v in value.values()):
                raise web.HTTPBadRequest()
            nonce = value.get('nonce', '')
            if len(nonce) > 100:
                raise web.HTTPForbidden()
            with runtime.leads.connect() as db:
                found = db.execute('SELECT 1 FROM portal_challenges WHERE nonce_hash=? AND session_hash=? AND expires_at>?', (digest(nonce), digest(token), int(time.time()))).fetchone()
                if found:
                    db.execute('DELETE FROM portal_challenges WHERE nonce_hash=?', (digest(nonce),))
            if not found:
                raise web.HTTPForbidden()
            address = value.get('email', '')[:180]
            intent = value.get('intent', 'login')
            target_input = value.get('return', '')
            stage = 'verify' if value.get('action') == 'verify' else 'send'
            try:
                response = await (runtime.verify_email_code(request, {'email':address, 'code':value.get('code', '')}) if stage == 'verify' else runtime.issue_email_code(request, {'email':address}))
                status = response.status
                if status == 200 and stage == 'verify':
                    redirect = web.HTTPSeeOther(safe_return(target_input, language, intent))
                    redirect.cookies.update(response.cookies)
                    raise redirect
                if status == 200:
                    stage, feedback = 'verify', copy['sent']
                else:
                    feedback = copy['unavailable']
            except (ValueError, TypeError, web.HTTPUnauthorized, web.HTTPTooManyRequests) as exc:
                status = 429 if isinstance(exc, web.HTTPTooManyRequests) else 400
                feedback = copy['limit'] if status == 429 else copy['error']
        if intent not in {'login', 'register', 'provider'}:
            intent = 'login'
        target = safe_return(target_input, language, intent)
        nonce = runtime.portal.challenge(token)
        links = {lang:route('sign_in', lang) + '?' + urlencode({'intent':intent, 'return':re.sub(r'^/(ru|en|me)(?=/|$)', '/'+lang, target)}) for lang in LANGUAGES}
        title = copy['register'] if intent == 'register' else copy['provider'] if intent == 'provider' else copy['title']
        hidden = ''.join(f'<input type="hidden" name="{key}" value="{e(value, quote=True)}">' for key, value in {'nonce':nonce, 'intent':intent, 'return':target}.items())
        code = f'<label>{e(copy["code"])}<input name="code" inputmode="numeric" pattern="[0-9]{{6}}" minlength="6" maxlength="6" autocomplete="one-time-code" required></label>' if stage == 'verify' else ''
        body = f'''<p>{e(copy['help'])}</p><a class="btn" data-account-telegram href="{e(links[language], quote=True)}" data-return="{e(target, quote=True)}">{e(copy['tg'])}</a>
<form method="post" action="{route('sign_in',language)}" class="account-form">{hidden}<label>{e(copy['email'])}<input type="email" name="email" maxlength="180" autocomplete="email" value="{e(address,quote=True)}" required></label>{code}
<p role="status" class="account-feedback">{e(feedback)}</p><button class="btn" name="action" value="{stage}">{e(copy['verify'] if stage == 'verify' else copy['send'])}</button></form><p><a href="{route('privacy',language)}">{e(copy['privacy'])}</a></p>'''
        response = web.Response(text=document(language,title,body,links),content_type='text/html',status=status)
        response.set_cookie(runtime.cookie,token,max_age=60*86400,secure=not runtime.settings.estate_demo,httponly=True,samesite='Lax',path='/')
        return response

    async def privacy(request):
        language=request.match_info['lang']
        if language not in LANGUAGES:raise web.HTTPNotFound()
        e,copy=html.escape,COPY[language]
        address=country()['email']
        body=f'<p>{e(copy["policy"])} <a href="mailto:{e(address,quote=True)}">{e(address)}</a>.</p>'
        return web.Response(text=document(language,copy['privacy'],body,{lang:route('privacy',lang) for lang in LANGUAGES},private=False),content_type='text/html')

    app.router.add_get('/{lang}/sign-in',entry)
    app.router.add_post('/{lang}/sign-in',entry)
    app.router.add_get('/{lang}/privacy',privacy)

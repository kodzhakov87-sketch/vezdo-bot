from __future__ import annotations

import asyncio
import contextlib
import html
import json
import logging
import os
import re
import sqlite3
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import ClientSession, ClientTimeout, web
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.estate import (
    CITIES,
    LANGUAGES,
    LeadStore,
    admin_message,
    validate_lead,
    validate_telegram_data,
)
from app.estate_catalog import (
    MAX_PHOTO_BYTES,
    CatalogConflict,
    read_all,
    save_photo,
    save_property,
)
from app.estate_images import display_photo
from app.service_pages import SERVICE_BY_SLUG, PAGE_LANGUAGES, HREFLANGS
from app.service_site import validate_service_request, render_service_document, notification_messages
from app.service_photos import ServiceLeadStore, sanitise_photo, read_photo_form, deliver_service_request
from app.client_portal import COOKIE, LOCAL_COOKIE, SESSION_SECONDS, register_portal
from app.service_workflow import register_workflow
from app.car_rentals import register_rentals
from app.customer_accounts import register_customers

SERVICES_SEO = web.AppKey("services_seo", bool)
PREVIEW_SEO = web.AppKey("preview_seo", bool)

log = logging.getLogger(__name__)
WEB_DIR = Path(__file__).parent / "web"


class EstateSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    bot_token: SecretStr = SecretStr("")
    admin_ids: str = ""
    admin_chat_id: int | None = None
    estate_public_url: str = ""
    estate_manager_credentials: Path | None = None
    estate_smtp_host: str = ""
    estate_smtp_port: int = 587
    estate_smtp_from: str = ""
    estate_smtp_user: str = ""
    estate_smtp_password: SecretStr = SecretStr("")
    estate_google_site_verification: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,128}$")
    estate_database_path: Path = Path("data/estate.db")
    estate_catalog_path: Path = Path("data/properties.json")
    estate_demo: bool = False
    estate_browser_enabled: bool = True
    estate_services_enabled: bool = False
    estate_service_attachments_ready: bool = False
    estate_services_staging: bool = False
    estate_staging_origin: str = ""
    estate_host: str = "127.0.0.1"
    estate_port: int = 8088
    estate_trust_local_proxy: bool = False
    estate_preview_catalog_path: Path = Path("data/estate-preview-properties.json")
    estate_upload_path: Path = Path("data/estate-images")
    estate_preview_upload_path: Path = Path("data/estate-preview-images")

    def recipients(self) -> list[int]:
        ids = [self.admin_chat_id] if self.admin_chat_id is not None else [int(x.strip()) for x in self.admin_ids.split(",") if x.strip()]
        return list(dict.fromkeys(ids))


def read_catalog(settings: EstateSettings) -> list[dict]:
    items = read_all(settings, WEB_DIR)
    public = []
    identifiers = set()
    fields = {"id", "city", "place", "address", "price", "area", "beds", "floor", "status", "parking", "features", "images", "title", "description", "costs", "updated_at"}
    fields.update({"beach_distance", "total_floors", "year_built", "terrace_area", "lift", "furnished", "property_condition", "floorplan", "video_url"})
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Catalog entries must be objects")
        if item.get("status") != "available":
            continue
        identifier = item.get("id", "")
        if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", identifier) or identifier in identifiers:
            raise ValueError("Catalog identifiers must be unique")
        if item.get("city") not in CITIES - {"any"}:
            raise ValueError("Invalid catalog city")
        for key in ("price", "area", "beds"):
            if isinstance(item.get(key), bool) or not isinstance(item.get(key), (int, float)) or not 0 <= item[key] <= 100_000_000:
                raise ValueError("Invalid property dimensions or price")
        if not item["price"] or not item["area"]:
            raise ValueError("Property price and area must be positive")
        for key in ("title", "description", "costs"):
            value = item.get(key, {})
            if not isinstance(value, dict) or any(not isinstance(v, str) for v in value.values()):
                raise ValueError("Invalid property translations")
        if not isinstance(item.get("images", []), list) or any(not isinstance(x, str) for x in item.get("images", [])):
            raise ValueError("Invalid property images")
        if not isinstance(item.get("features", []), list):
            raise ValueError("Invalid property features")
        identifiers.add(identifier)
        public.append({k: v for k, v in item.items() if k in fields})
    return public


@web.middleware
async def security_headers(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        response = web.Response(status=exc.status, headers=exc.headers, body=exc.body)
        response.cookies.update(exc.cookies)
    response.headers.update({
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin",
        "Cache-Control": "public, max-age=31536000, immutable" if request.path.startswith("/media/") and response.status == 200 else "no-store" if request.path.startswith("/api/") else "no-cache",
        "Content-Security-Policy": "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; img-src 'self' https: data: blob:; connect-src 'self'; font-src 'self'; frame-src https://www.google.com https://maps.google.com; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    })
    legacy = request.path == "/estate" or bool(re.fullmatch(r"/[^/]+/(?:property|city)/[^/]+", request.path))
    raw_html = request.path.startswith("/static/") and request.path.lower().endswith((".html", ".htm"))
    private = request.path.startswith('/api/customer/') or request.path=='/api/cabinets' or request.path.endswith('/car-rental/company') or request.path.startswith('/_office') or request.path.startswith('/api/workflow/') or bool(re.fullmatch(r'/(ru|en|me)/provider',request.path)) or request.path.startswith('/api/portal/') or request.path.startswith('/api/admin/requests') or bool(re.fullmatch(r'/(ru|en|me)/(requests|manager)',request.path))
    private = private or bool(re.fullmatch(r'/(ru|en|me)/(sign-in|provider/profile)',request.path))
    if private:
        response.headers.update({'Cache-Control':'no-store', 'Referrer-Policy':'no-referrer', 'X-Robots-Tag':'noindex, nofollow, noarchive'})
        response.headers['Content-Security-Policy'] = response.headers['Content-Security-Policy'].replace("connect-src 'self'", "connect-src 'self' https://oauth.telegram.org").replace('frame-src https://www.google.com', 'frame-src https://oauth.telegram.org https://www.google.com')
    if request.app.get(PREVIEW_SEO, False) or raw_html or (request.app.get(SERVICES_SEO, False) and legacy):
        response.headers["X-Robots-Tag"] = "noindex, follow"
    return response


def create_app(settings: EstateSettings | None = None) -> web.Application:
    settings = settings or EstateSettings()
    if not settings.estate_demo:
        if not settings.bot_token.get_secret_value() or not settings.recipients():
            raise ValueError("BOT_TOKEN and ADMIN_IDS or ADMIN_CHAT_ID are required")
        if urlparse(settings.estate_public_url).scheme != "https":
            raise ValueError("ESTATE_PUBLIC_URL must use HTTPS")
    store = ServiceLeadStore(settings.estate_database_path)
    portal = store.portal
    portal_cookie = LOCAL_COOKIE if settings.estate_demo else COOKIE
    app = web.Application(middlewares=[security_headers], client_max_size=MAX_PHOTO_BYTES + 32 * 1024)
    app[SERVICES_SEO] = settings.estate_services_enabled
    app[PREVIEW_SEO] = settings.estate_demo or settings.estate_services_staging
    catalog_lock = asyncio.Lock()
    limiter: dict[str, deque] = defaultdict(deque)

    async def catalog(request):
        try:
            items = await asyncio.to_thread(read_catalog, settings)
        except (ValueError, OSError):
            log.error("Cannot read real-estate catalog")
            return web.json_response({"error": "catalog_unavailable"}, status=503)
        return web.json_response({"demo": settings.estate_demo, "properties": items})

    async def lead(request):
        with_photo = request.path == "/api/service-requests-with-photo"
        if with_photo and not settings.estate_service_attachments_ready:
            raise web.HTTPNotFound()
        if request.content_length and request.content_length > ((5*1024*1024+32*1024) if with_photo else 24*1024):
            return web.json_response({"error": "request_too_large"}, status=413)
        if request.content_type != ("multipart/form-data" if with_photo else "application/json"):
            return web.json_response({"error": "invalid_content_type"}, status=415)
        origin = request.headers.get("Origin")
        parsed_public = urlparse(settings.estate_public_url)
        expected_origin = f"{parsed_public.scheme}://{parsed_public.netloc}" if parsed_public.netloc else ""
        preview_origin = urlparse(settings.estate_staging_origin)
        staging_allowed = settings.estate_services_staging and origin == settings.estate_staging_origin and preview_origin.hostname in {"127.0.0.1", "localhost"}
        if origin and expected_origin and origin != expected_origin and not staging_allowed:
            return web.json_response({"error": "invalid_origin"}, status=403)
        # Trust only the TCP peer; never trust an arbitrary forwarded-IP header.
        ip = request.remote or "unknown"
        if settings.estate_trust_local_proxy and ip in {"127.0.0.1", "::1"}:
            ip = request.headers.get("X-Real-IP", ip)[:64]
        now = time.monotonic()
        if len(limiter) > 5000:
            for key in list(limiter):
                if not limiter[key] or now - limiter[key][-1] > 600:
                    del limiter[key]
        recent = limiter[ip]
        while recent and now - recent[0] > 600:
            recent.popleft()
        if len(recent) >= 10:
            return web.json_response({"error": "rate_limited"}, status=429, headers={"Retry-After": "600"})
        recent.append(now)
        try:
            if with_photo:
                payload, raw_photo, photo_mime = await read_photo_form(request)
            else:
                payload = await request.json()
            if not isinstance(payload, dict) or payload.get("website"):
                raise ValueError("Invalid request")
            if request.path in {"/api/service-requests", "/api/service-requests-with-photo"}:
                if not settings.estate_services_enabled:
                    raise web.HTTPNotFound()
                data = validate_service_request(payload)
            else:
                data = validate_lead(payload, {x["id"] for x in await asyncio.to_thread(read_catalog, settings)})
            init_data = payload.get("init_data", "")
            if not isinstance(init_data, str):
                raise ValueError("Invalid authentication")
            if init_data:
                data["telegram"] = validate_telegram_data(init_data, settings.bot_token.get_secret_value())
            elif not settings.estate_browser_enabled and not settings.estate_demo:
                return web.json_response({"error": "telegram_required"}, status=401)
            data["demo"] = settings.estate_demo
            if settings.estate_services_staging:
                data["test"] = True
            recipients = [] if settings.estate_demo else settings.recipients()
            portal_token = request.cookies.get(portal_cookie,'')
            owner = portal.session(portal_token)
            if data.get('platform') == 'services' and not owner:
                portal_token = portal.create_session()
                owner = portal.session(portal_token)
            if with_photo:
                photo_bytes = await asyncio.to_thread(sanitise_photo, raw_photo, photo_mime)
                lead_id = await asyncio.to_thread(store.save_photo_request, data, payload.get("request_key"), recipients, photo_bytes, owner)
            else:
                lead_id = await asyncio.to_thread(store.save, data, payload.get("request_key"), recipients, owner)
        except (ValueError, KeyError, TypeError):
            return web.json_response({"error": "invalid_request"}, status=400)
        except (OSError, sqlite3.Error):
            log.error("Unable to save real-estate request")
            return web.json_response({"error": "temporarily_unavailable"}, status=503)
        response = web.json_response({"id": lead_id, "demo": settings.estate_demo}, status=201)
        if data.get('platform') == 'services':
            response.set_cookie(portal_cookie,portal_token,max_age=SESSION_SECONDS,httponly=True,secure=not settings.estate_demo,samesite='Lax',path='/')
        return response

    async def index(request):
        service_slug=request.match_info.get("service_slug")
        if service_slug and (not settings.estate_services_enabled or service_slug not in SERVICE_BY_SLUG):
            raise web.HTTPNotFound()
        if settings.estate_services_enabled and not request.match_info.get("id") and not request.match_info.get("city") and request.path != "/estate":
            query = ("?" + request.query_string) if request.query_string else ""
            if request.path == "/":
                raise web.HTTPMovedPermanently("/ru" + query)
            language = request.match_info.get("lang", "ru")
            if language not in PAGE_LANGUAGES:
                if language in LANGUAGES:
                    raise web.HTTPMovedPermanently(("/me" if language=="cnr" else "/en") + ("/services/"+service_slug if service_slug else "/partners" if request.match_info.get("partners") else "") + query)
                raise web.HTTPNotFound()
            return web.Response(text=render_service_document(WEB_DIR, language, settings.estate_public_url.rstrip("/"), settings.estate_demo, partners=bool(request.match_info.get("partners")), attachments=settings.estate_service_attachments_ready, staging=settings.estate_services_staging, verification=settings.estate_google_site_verification, service_slug=service_slug), content_type="text/html")
        language = request.match_info.get("lang", "de")
        if language not in LANGUAGES:
            raise web.HTTPNotFound()
        items = read_catalog(settings)
        identifier = request.match_info.get("id")
        city = request.match_info.get("city")
        selected = next((p for p in items if p["id"] == identifier), None) if identifier else None
        if identifier and not selected or city and city not in CITIES - {"any"}:
            raise web.HTTPNotFound()
        def text(value):
            return value.get(language) or value.get("en") or value.get("ru") or next((v for v in value.values() if v), "")
        title = text(selected["title"]) + " · VEZDOM" if selected else (city.title() + " · " if city else "") + "VEZDOM · Montenegro Real Estate"
        description = text(selected["description"])[:300] if selected else "Montenegro real estate · VEZDOM"
        document = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        document = re.sub(r"<title>.*?</title>", lambda _: "<title>" + html.escape(title) + "</title>", document)
        document = re.sub(r'<meta name="description" content="[^"]*">', lambda _: '<meta name="description" content="' + html.escape(description, quote=True) + '">', document)
        suffix = "/property/" + identifier if identifier else "/city/" + city if city else ""
        base = settings.estate_public_url.rstrip("/")
        if base:
            tags = '<link rel="canonical" href="' + html.escape(base + "/" + language + suffix) + '">'
            tags += "".join('<link rel="alternate" hreflang="' + lang + '" href="' + html.escape(base + "/" + lang + suffix) + '">' for lang in sorted(LANGUAGES))
            document = document.replace("</head>", tags + "</head>")
        # Search engines and visitors without JavaScript can read published listings.
        visible = [selected] if selected else [p for p in items if not city or p["city"] == city]
        content = '<section class="seo-preview"><h1>' + html.escape(title) + '</h1>' + "".join('<article><h2><a href="/' + language + '/property/' + p["id"] + '">' + html.escape(text(p["title"])) + '</a></h2><p>' + html.escape(text(p["description"])) + '</p><p>' + str(p["price"]) + ' EUR · ' + str(p["area"]) + ' m²</p></article>' for p in visible) + '</section>'
        document = re.sub(r'(<main\b[^>]*>).*?(</main>)', lambda match: match[1] + content + match[2], document, flags=re.DOTALL)
        document = document.replace('<html lang="de">', '<html lang="' + language + '"' + (' dir="rtl"' if language == 'ar' else '') + '>')
        return web.Response(text=document, content_type="text/html")

    config_path = (settings.estate_preview_catalog_path if settings.estate_demo else settings.estate_catalog_path).with_name("estate-site-preview.json" if settings.estate_demo else "estate-site.json")
    def site_config():
        default = {"name": "Александр", "phone": "+38268414264", "telegram": "kodzha555", "photo": "", "bio": {}, "languages": "", "services": [{"price": "", "timing": ""} for _ in range(3)]}
        return {**default, **json.loads(config_path.read_text(encoding="utf-8"))} if config_path.exists() else default

    async def config_get(request):
        return web.json_response(site_config())

    async def config_put(request):
        require_admin(request)
        value = await request.json()
        if not isinstance(value, dict):
            raise web.HTTPBadRequest()
        clean = {}
        for key, limit in (("name", 150), ("phone", 30), ("telegram", 40), ("photo", 2048), ("languages", 200)):
            field = value.get(key, "")
            if not isinstance(field, str) or len(field) > limit:
                raise web.HTTPBadRequest()
            clean[key] = field.strip()
        if clean["phone"] and not re.fullmatch(r"\+?[0-9 ()-]{6,30}", clean["phone"]) or clean["telegram"] and not re.fullmatch(r"@?[A-Za-z0-9_]{5,32}", clean["telegram"]):
            raise web.HTTPBadRequest()
        if clean["photo"] and not re.fullmatch(r"/media/[a-f0-9]{32}\.jpg", clean["photo"]):
            raise web.HTTPBadRequest()
        clean["bio"] = {}
        if not isinstance(value.get("bio", {}), dict):
            raise web.HTTPBadRequest()
        for lang in LANGUAGES:
            text = value.get("bio", {}).get(lang, "")
            if not isinstance(text, str) or len(text) > 1500:
                raise web.HTTPBadRequest()
            clean["bio"][lang] = text.strip()
        services = value.get("services", [])
        if not isinstance(services, list) or len(services) != 3:
            raise web.HTTPBadRequest()
        clean["services"] = []
        for service in services:
            if not isinstance(service, dict) or any(not isinstance(service.get(k, ""), str) or len(service.get(k, "")) > 200 for k in ("price", "timing")):
                raise web.HTTPBadRequest()
            clean["services"].append({k: service.get(k, "").strip() for k in ("price", "timing")})
        async with catalog_lock:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = config_path.with_name(config_path.name + "." + uuid.uuid4().hex + ".tmp")
            try:
                temporary.write_text(json.dumps(clean, ensure_ascii=False), encoding="utf-8")
                os.replace(temporary, config_path)
            finally:
                temporary.unlink(missing_ok=True)
        return web.json_response(clean)

    async def sitemap(request):
        base = settings.estate_public_url.rstrip("/")
        if not base:
            return web.Response(text='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>', content_type="application/xml")
        if settings.estate_services_enabled:
            entries = []
            for language in PAGE_LANGUAGES:
                for suffix in ("", "/partners", "/car-rental", *("/services/"+slug for slug in SERVICE_BY_SLUG)):
                    alternates = "".join('<xhtml:link rel="alternate" hreflang="' + HREFLANGS[lang] + '" href="' + html.escape(base + "/" + lang + suffix, quote=True) + '"/>' for lang in PAGE_LANGUAGES)
                    entries.append("<url><loc>" + html.escape(base + "/" + language + suffix) + "</loc>" + alternates + "</url>")
            return web.Response(text='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">' + "".join(entries) + '</urlset>', content_type="application/xml")
        items = read_catalog(settings)
        paths = ["/" + lang + suffix for lang in sorted(LANGUAGES) for suffix in ["", *["/property/" + p["id"] for p in items], *["/city/" + city for city in sorted({p["city"] for p in items})]]]
        return web.Response(text='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join('<url><loc>' + html.escape(base + path) + '</loc></url>' for path in paths) + '</urlset>', content_type="application/xml")

    async def robots(request):
        text = "User-agent: *\nDisallow: /api/\n" + ("Disallow: /\n" if settings.estate_demo else "Sitemap: " + settings.estate_public_url.rstrip("/") + "/sitemap.xml\n")
        return web.Response(text=text, content_type="text/plain")

    async def health(request):
        return web.json_response({"status": "ok"})

    def require_admin(request):
        origin = request.headers.get("Origin")
        public = urlparse(settings.estate_public_url)
        expected = f"{public.scheme}://{public.netloc}" if public.netloc else f"{request.scheme}://{request.host}"
        if origin and origin != expected:
            raise web.HTTPForbidden()
        session = portal.session(request.cookies.get(portal_cookie,''))
        admins = {int(x.strip()) for x in settings.admin_ids.split(',') if x.strip()}
        if session and session['telegram_id'] in admins:
            return
        if settings.estate_demo:
            # Demo editing is local only; it never authorizes a public preview visitor.
            host = urlparse("//" + request.host).hostname
            if request.remote in {"127.0.0.1", "::1"} and host in {"127.0.0.1", "localhost", "::1"}:
                return
        raw = request.headers.get("Authorization", "")
        if not raw.startswith("Telegram "):
            raise web.HTTPUnauthorized()
        try:
            user = validate_telegram_data(raw[len("Telegram "):], settings.bot_token.get_secret_value())
        except ValueError as exc:
            raise web.HTTPUnauthorized() from exc
        admins = {int(x.strip()) for x in settings.admin_ids.split(",") if x.strip()}
        if user["id"] not in admins:
            raise web.HTTPForbidden()

    async def admin_session(request):
        try:
            require_admin(request)
        except (web.HTTPUnauthorized, web.HTTPForbidden):
            return web.json_response({"admin": False})
        return web.json_response({"admin": True, "demo": settings.estate_demo})

    async def admin_catalog(request):
        require_admin(request)
        try:
            items = await asyncio.to_thread(read_all, settings, WEB_DIR)
        except (ValueError, OSError):
            return web.json_response({"error": "catalog_unavailable"}, status=503)
        return web.json_response({"properties": items})

    async def admin_save(request):
        require_admin(request)
        if request.content_type != "application/json":
            return web.json_response({"error": "invalid_content_type"}, status=415)
        if request.content_length and request.content_length > 64 * 1024:
            return web.json_response({"error": "request_too_large"}, status=413)
        try:
            value = await request.json()
            async with catalog_lock:
                item = await asyncio.to_thread(save_property, settings, WEB_DIR, value, request.match_info.get("id"))
        except CatalogConflict:
            return web.json_response({"error": "edit_conflict"}, status=409)
        except KeyError:
            return web.json_response({"error": "not_found"}, status=404)
        except (ValueError, TypeError):
            return web.json_response({"error": "invalid_property"}, status=400)
        except OSError:
            log.error("Unable to save estate catalog")
            return web.json_response({"error": "temporarily_unavailable"}, status=503)
        return web.json_response({"property": item}, status=201 if request.method == "POST" else 200)

    async def admin_photo(request):
        require_admin(request)
        if request.content_type != "application/octet-stream":
            return web.json_response({"error": "invalid_content_type"}, status=415)
        if request.content_length and request.content_length > MAX_PHOTO_BYTES:
            return web.json_response({"error": "photo_too_large"}, status=413)
        content = bytearray()
        async for chunk in request.content.iter_chunked(64 * 1024):
            content.extend(chunk)
            if len(content) > MAX_PHOTO_BYTES:
                return web.json_response({"error": "photo_too_large"}, status=413)
        try:
            url = await asyncio.to_thread(save_photo, settings, bytes(content))
        except ValueError:
            return web.json_response({"error": "invalid_photo"}, status=400)
        except OSError:
            return web.json_response({"error": "temporarily_unavailable"}, status=503)
        return web.json_response({"url": url}, status=201)

    async def photo(request):
        filename = request.match_info["filename"]
        if not re.fullmatch(r"[a-f0-9]{32}\.jpg", filename):
            raise web.HTTPNotFound()
        directory = settings.estate_preview_upload_path if settings.estate_demo else settings.estate_upload_path
        source = directory / filename
        if not source.is_file():
            raise web.HTTPNotFound()
        if "w" in request.query:
            try:
                width = int(request.query["w"])
                if width not in {240, 640, 1280}:
                    raise ValueError()
            except ValueError:
                raise web.HTTPBadRequest() from None
            source = await asyncio.to_thread(display_photo, source, width)
        return web.FileResponse(source, headers={"Content-Type": "image/webp" if source.suffix == ".webp" else "image/jpeg"})

    async def outbox(application):
        async with ClientSession(timeout=ClientTimeout(total=20)) as session:
            last_purge = 0.0
            while True:
                await workflow.deliver_notifications(session)
                await rentals.deliver(session)
                if time.monotonic() - last_purge > 3600:
                    await asyncio.to_thread(store.purge_photos)
                    last_purge = time.monotonic()
                for item in await asyncio.to_thread(store.pending):
                    try:
                        payload = json.loads(item["payload"])
                        if payload.get("platform") == "services":
                            await deliver_service_request(session, store, item, settings.bot_token.get_secret_value())
                            continue
                        messages = notification_messages(item["id"], payload) if payload.get("platform") == "services" else admin_message(item["id"], payload)
                        for text in messages:
                            url = f"https://api.telegram.org/bot{settings.bot_token.get_secret_value()}/sendMessage"
                            async with session.post(url, json={"chat_id": item["chat_id"], "text": text, "parse_mode": "HTML"}) as result:
                                response = await result.json()
                                if not response.get("ok"):
                                    raise RuntimeError("Notification failed")
                        await asyncio.to_thread(store.mark_delivered, item["id"], item["chat_id"])
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        log.warning("Real-estate notification queued for retry; lead=%s", item["id"])
                await asyncio.sleep(15)

    async def lifecycle(application):
        task = None if settings.estate_demo else asyncio.create_task(outbox(application))
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def canonical_slash(request):
        target = "/" + request.match_info["lang"] + ("/partners" if request.match_info.get("partners") else "")
        if request.query_string:
            target += "?" + request.query_string
        raise web.HTTPPermanentRedirect(target)

    app.cleanup_ctx.append(lifecycle)
    workflow = register_workflow(app,store,settings,require_admin)
    rentals = register_rentals(app,store,settings,workflow)
    register_customers(app,store,settings,workflow,rentals)
    register_portal(app,store,settings,require_admin,portal,workflow)
    app.router.add_get("/api/catalog", catalog)
    app.router.add_get("/api/site", config_get)
    app.router.add_put("/api/admin/site", config_put)
    app.router.add_post("/api/leads", lead)
    app.router.add_post("/api/service-requests", lead)
    app.router.add_post("/api/service-requests-with-photo", lead)
    app.router.add_post("/api/admin/session", admin_session)
    app.router.add_get("/api/admin/properties", admin_catalog)
    app.router.add_post("/api/admin/properties", admin_save)
    app.router.add_put("/api/admin/properties/{id}", admin_save)
    app.router.add_post("/api/admin/photos", admin_photo)
    app.router.add_get("/media/{filename}", photo)
    app.router.add_get("/health", health)
    app.router.add_get("/", index)
    app.router.add_get("/estate", index)
    app.router.add_get("/sitemap.xml", sitemap)
    app.router.add_get("/robots.txt", robots)
    app.router.add_get("/{lang}/property/{id}", index)
    app.router.add_get("/{lang}/city/{city}", index)
    app.router.add_get("/{lang}/{partners:partners}", index)
    app.router.add_get("/{lang}/services/{service_slug}", index)
    app.router.add_get("/{lang}/services/{service_slug}/", canonical_slash)
    app.router.add_get("/{lang}/", canonical_slash)
    app.router.add_get("/{lang}/{partners:partners}/", canonical_slash)
    app.router.add_get("/{lang}", index)
    app.router.add_static("/static/", WEB_DIR, show_index=False)
    app.router.add_static("/assets/", WEB_DIR / "redesign/assets", show_index=False)
    return app


def main():
    logging.basicConfig(level=logging.INFO)
    settings = EstateSettings()
    web.run_app(create_app(settings), host=settings.estate_host, port=settings.estate_port)


if __name__ == "__main__":
    main()

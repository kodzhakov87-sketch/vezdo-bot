from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlparse

from aiohttp import ClientSession, ClientTimeout, web
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.estate import CITIES, LeadStore, admin_message, validate_lead, validate_telegram_data

log = logging.getLogger(__name__)
WEB_DIR = Path(__file__).parent / "web"


class EstateSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    bot_token: SecretStr = SecretStr("")
    admin_ids: str = ""
    admin_chat_id: int | None = None
    estate_public_url: str = ""
    estate_database_path: Path = Path("data/estate.db")
    estate_catalog_path: Path = Path("data/properties.json")
    estate_demo: bool = False
    estate_browser_enabled: bool = True
    estate_host: str = "127.0.0.1"
    estate_port: int = 8088
    estate_trust_local_proxy: bool = False

    def recipients(self) -> list[int]:
        ids = [self.admin_chat_id] if self.admin_chat_id is not None else [int(x.strip()) for x in self.admin_ids.split(",") if x.strip()]
        return list(dict.fromkeys(ids))


def read_catalog(settings: EstateSettings) -> list[dict]:
    path = WEB_DIR / "demo-properties.json" if settings.estate_demo else settings.estate_catalog_path
    if not path.exists():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError("Catalog must be an array")
    public = []
    identifiers = set()
    fields = {"id", "city", "place", "price", "area", "beds", "floor", "status", "parking", "features", "images", "title", "description", "costs", "updated_at"}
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
        response = exc
    response.headers.update({
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin",
        "Cache-Control": "no-store" if request.path.startswith("/api/") else "no-cache",
        "Content-Security-Policy": "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; img-src 'self' https: data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    })
    return response


def create_app(settings: EstateSettings | None = None) -> web.Application:
    settings = settings or EstateSettings()
    if not settings.estate_demo:
        if not settings.bot_token.get_secret_value() or not settings.recipients():
            raise ValueError("BOT_TOKEN and ADMIN_IDS or ADMIN_CHAT_ID are required")
        if urlparse(settings.estate_public_url).scheme != "https":
            raise ValueError("ESTATE_PUBLIC_URL must use HTTPS")
    store = LeadStore(settings.estate_database_path)
    app = web.Application(middlewares=[security_headers], client_max_size=24 * 1024)
    limiter: dict[str, deque] = defaultdict(deque)

    async def catalog(request):
        try:
            items = await asyncio.to_thread(read_catalog, settings)
        except (ValueError, OSError):
            log.error("Cannot read real-estate catalog")
            return web.json_response({"error": "catalog_unavailable"}, status=503)
        return web.json_response({"demo": settings.estate_demo, "properties": items})

    async def lead(request):
        if request.content_type != "application/json":
            return web.json_response({"error": "invalid_content_type"}, status=415)
        origin = request.headers.get("Origin")
        parsed_public = urlparse(settings.estate_public_url)
        expected_origin = f"{parsed_public.scheme}://{parsed_public.netloc}" if parsed_public.netloc else ""
        if origin and expected_origin and origin != expected_origin:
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
            payload = await request.json()
            if not isinstance(payload, dict) or payload.get("website"):
                raise ValueError("Invalid request")
            data = validate_lead(payload, {x["id"] for x in await asyncio.to_thread(read_catalog, settings)})
            init_data = payload.get("init_data", "")
            if not isinstance(init_data, str):
                raise ValueError("Invalid authentication")
            if init_data:
                data["telegram"] = validate_telegram_data(init_data, settings.bot_token.get_secret_value())
            elif not settings.estate_browser_enabled and not settings.estate_demo:
                return web.json_response({"error": "telegram_required"}, status=401)
            data["demo"] = settings.estate_demo
            lead_id = await asyncio.to_thread(store.save, data, payload.get("request_key"), [] if settings.estate_demo else settings.recipients())
        except (ValueError, KeyError, TypeError):
            return web.json_response({"error": "invalid_request"}, status=400)
        except (OSError, sqlite3.Error):
            log.error("Unable to save real-estate request")
            return web.json_response({"error": "temporarily_unavailable"}, status=503)
        return web.json_response({"id": lead_id, "demo": settings.estate_demo}, status=201)

    async def index(request):
        return web.FileResponse(WEB_DIR / "index.html")

    async def health(request):
        return web.json_response({"status": "ok"})

    async def outbox(application):
        async with ClientSession(timeout=ClientTimeout(total=20)) as session:
            while True:
                for item in await asyncio.to_thread(store.pending):
                    try:
                        for text in admin_message(item["id"], json.loads(item["payload"])):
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

    app.cleanup_ctx.append(lifecycle)
    app.router.add_get("/api/catalog", catalog)
    app.router.add_post("/api/leads", lead)
    app.router.add_get("/health", health)
    app.router.add_get("/", index)
    app.router.add_static("/static/", WEB_DIR, show_index=False)
    return app


def main():
    logging.basicConfig(level=logging.INFO)
    settings = EstateSettings()
    web.run_app(create_app(settings), host=settings.estate_host, port=settings.estate_port)


if __name__ == "__main__":
    main()

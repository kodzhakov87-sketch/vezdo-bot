from __future__ import annotations

import hashlib
import hmac
import io
import json
import time
from urllib.parse import urlencode

import pytest
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
from pydantic import SecretStr

from app.estate_catalog import (
    CatalogConflict,
    read_all,
    save_photo,
    save_property,
    validate_property,
)
from app.estate_web import WEB_DIR, EstateSettings, create_app, read_catalog


def demo_settings(tmp_path):
    return EstateSettings(_env_file=None, estate_demo=True,
                          estate_database_path=tmp_path / "leads.db",
                          estate_preview_catalog_path=tmp_path / "demo-catalog.json",
                          estate_preview_upload_path=tmp_path / "photos")


def property_data():
    return {"city": "kotor", "place": "Dobrota", "price": 275000, "area": 80,
            "beds": 2, "floor": 3, "status": "draft", "parking": True,
            "title": {"ru": "Новая квартира"}, "description": {"ru": "Описание объекта"},
            "costs": {}, "images": [], "features": ["sea", "parking"], "revision": 0}


def image_bytes():
    stream = io.BytesIO()
    Image.new("RGB", (20, 12), "green").save(stream, format="PNG")
    return stream.getvalue()


def auth_header(user_id, token="test-token"):
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": user_id})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return {"Authorization": "Telegram " + urlencode(fields)}


def test_create_edit_publish_and_unpublish_persist_across_restarts(tmp_path):
    settings = demo_settings(tmp_path)
    new = save_property(settings, WEB_DIR, property_data())
    assert new["revision"] == 1
    assert new["id"] not in {p["id"] for p in read_catalog(settings)}
    new.update(status="available", images=[save_photo(settings, image_bytes())])
    published = save_property(settings, WEB_DIR, new, new["id"])
    assert published["revision"] == 2
    assert any(p["id"] == new["id"] for p in read_catalog(settings))
    updated = {**published, "price": 260000, "description": {"ru": "Изменённое описание"}}
    updated = save_property(settings, WEB_DIR, updated, new["id"])
    assert next(p for p in read_all(demo_settings(tmp_path), WEB_DIR) if p["id"] == new["id"])["price"] == 260000
    with pytest.raises(CatalogConflict):
        save_property(settings, WEB_DIR, published, new["id"])
    updated["status"] = "sold"
    save_property(settings, WEB_DIR, updated, new["id"])
    assert all(p["id"] != new["id"] for p in read_catalog(settings))


def test_photo_validation_and_publish_requirements(tmp_path):
    settings = demo_settings(tmp_path)
    url = save_photo(settings, image_bytes())
    assert url.startswith("/media/")
    with Image.open(settings.estate_preview_upload_path / url.rsplit("/", 1)[-1]) as image:
        assert image.format == "JPEG"
    with pytest.raises(ValueError):
        save_photo(settings, b"<svg onload='alert(1)' />")
    item = property_data()
    item["status"] = "available"
    with pytest.raises(ValueError):
        validate_property(item)
    item["images"] = ["javascript:alert(1)"]
    with pytest.raises(ValueError):
        validate_property(item)
    item["status"] = "draft"
    item["images"] = []
    item["price"] = float("nan")
    with pytest.raises(ValueError):
        validate_property(item)


async def test_admin_create_upload_edit_and_public_visibility(tmp_path):
    settings = demo_settings(tmp_path)
    async with TestClient(TestServer(create_app(settings))) as client:
        assert (await (await client.post("/api/admin/session")).json())["admin"] is True
        response = await client.post("/api/admin/properties", json=property_data())
        assert response.status == 201
        item = (await response.json())["property"]
        response = await client.post("/api/admin/photos", data=image_bytes(), headers={"Content-Type": "application/octet-stream"})
        assert response.status == 201
        url = (await response.json())["url"]
        assert (await client.get(url)).status == 200
        assert (await client.get(url)).content_type == "image/jpeg"
        item.update(images=[url], status="available")
        response = await client.put("/api/admin/properties/" + item["id"], json=item)
        assert response.status == 200
        public = (await (await client.get("/api/catalog")).json())["properties"]
        assert any(x["id"] == item["id"] for x in public)
        assert (await client.put("/api/admin/properties/" + item["id"], json=item)).status == 409
        assert (await client.post("/api/admin/photos", data=b"not-a-photo", headers={"Content-Type": "application/octet-stream"})).status == 400
        assert (await client.post("/api/admin/properties", json=property_data(), headers={"Origin": "https://evil.example"})).status == 403


async def test_production_editing_requires_verified_admin_not_a_buyer(tmp_path):
    settings = demo_settings(tmp_path)
    settings.estate_demo = False
    settings.bot_token = SecretStr("test-token")
    settings.admin_ids = "42"
    settings.estate_public_url = "https://estate.example"
    settings.estate_catalog_path = tmp_path / "production.json"
    async with TestClient(TestServer(create_app(settings))) as client:
        assert (await client.post("/api/admin/properties", json=property_data())).status == 401
        assert (await client.get("/api/admin/properties", headers=auth_header(43))).status == 403
        assert (await client.post("/api/admin/photos", data=image_bytes(), headers={**auth_header(43), "Content-Type": "application/octet-stream"})).status == 403
        response = await client.post("/api/admin/properties", json=property_data(), headers=auth_header(42))
        assert response.status == 201
        assert (await (await client.get("/api/admin/properties", headers=auth_header(42))).json())["properties"]


@pytest.mark.parametrize("city", ["becici", "petrovac", "ulcinj", "zabljak", "durmitor", "kolasin"])
def test_extended_locations_can_be_saved(city):
    value = property_data()
    value["city"] = city
    assert validate_property(value)["city"] == city


def test_public_map_address_is_optional_and_persists(tmp_path):
    settings = demo_settings(tmp_path)
    value = property_data()
    assert validate_property(value)["address"] == ""
    value.update(status="available", images=["/static/assets/coast-demo.svg"], address="Dobrota 12")
    saved = save_property(settings, WEB_DIR, value)
    assert next(p for p in read_catalog(settings) if p["id"] == saved["id"])["address"] == "Dobrota 12"
    with pytest.raises(ValueError):
        validate_property({**value, "address": "x" * 151})

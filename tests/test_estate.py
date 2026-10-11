from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from urllib.parse import urlencode

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.estate import LeadStore, admin_message, validate_lead, validate_telegram_data
from app.estate_web import EstateSettings, create_app, read_catalog


def payload():
    return {"kind": "search", "language": "de", "request_key": str(uuid.uuid4()),
            "answers": {"name": "Example", "contact": "demo@example.com", "consent": True,
                        "purpose": "investment", "city": "kotor", "property_type": "apartment",
                        "condition": "ready", "budget": 300000, "budget_scope": "all-costs",
                        "pay": "own", "beds": 2, "minarea": 70, "floor": "3–5",
                        "must": ["sea", "parking"], "when": "three-months", "funds": "ready",
                        "visit": "video", "invest": "long-rental", "decision": "family"},
            "attribution": {"utm_source": "instagram", "utm_campaign": "berlin"}}


def signed_init(token="test-token", auth_date=1000, user=None):
    fields = {"auth_date": str(auth_date), "user": json.dumps(user or {"id": 42, "username": "buyer"})}
    check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_telegram_authentication_rejects_tampering_expiration_and_duplicates():
    raw = signed_init()
    assert validate_telegram_data(raw, "test-token", now=1050)["id"] == 42
    for invalid in (raw.replace("auth_date=1000", "auth_date=1001"), raw + "&auth_date=1000"):
        with pytest.raises(ValueError):
            validate_telegram_data(invalid, "test-token", now=1050)
    with pytest.raises(ValueError):
        validate_telegram_data(raw, "test-token", now=5000)
    with pytest.raises(ValueError):
        validate_telegram_data(raw, "other-token", now=1050)


def test_lead_validation_and_admin_formatting():
    p = payload()
    p["answers"]["notes"] = "<script>test</script>"
    clean = validate_lead(p, set())
    chunks = admin_message("ABC", clean)
    assert "&lt;script&gt;" in "\n".join(chunks)
    assert "instagram" in "\n".join(chunks)
    assert "С семьёй" in "\n".join(chunks)
    p["answers"]["notes"] = "<" * 1500
    assert all(len(x) <= 3500 for x in admin_message("ABC", validate_lead(p, set())))
    p["answers"]["budget"] = -1
    with pytest.raises(ValueError):
        validate_lead(p, set())


def test_consent_contacts_and_unknown_property():
    p = payload()
    p["answers"]["consent"] = False
    with pytest.raises(ValueError):
        validate_lead(p, set())
    p = payload()
    p["answers"]["contact"] = "bad-contact"
    with pytest.raises(ValueError):
        validate_lead(p, set())
    p = payload()
    p.update(kind="question", property_id="SOLD")
    p["answers"]["message"] = "Can I view it?"
    with pytest.raises(ValueError):
        validate_lead(p, {"VZ-001"})


def test_store_idempotency_delivery_retry_and_status(tmp_path):
    path = tmp_path / "leads.db"
    store = LeadStore(path)
    p = payload()
    clean = validate_lead(p, set())
    lead_id = store.save(clean, p["request_key"], [42, 43])
    assert store.save(clean, p["request_key"], [42, 43]) == lead_id
    assert len(store.recent()) == 1
    assert len(LeadStore(path).pending()) == 2
    store.mark_delivered(lead_id, 42)
    assert [x["chat_id"] for x in store.pending()] == [43]
    store.mark_delivered(lead_id, 43)
    assert not store.pending()
    assert store.set_status(lead_id, "contacted")
    assert store.recent()[0]["status"] == "contacted"
    assert not store.set_status("UNKNOWN", "closed")
    clean["answers"]["budget"] = 1
    with pytest.raises(ValueError):
        store.save(clean, p["request_key"], [42])


def test_demo_objects_never_leak_into_production(tmp_path):
    settings = EstateSettings(_env_file=None, estate_catalog_path=tmp_path / "missing.json")
    assert read_catalog(settings) == []
    settings.estate_demo = True
    assert len(read_catalog(settings)) == 3
    with pytest.raises(ValueError):
        create_app(EstateSettings(_env_file=None, estate_database_path=tmp_path / "test.db"))


def test_catalog_hides_internal_fields_and_unavailable_properties(tmp_path):
    settings = EstateSettings(_env_file=None, estate_demo=True)
    items = read_catalog(settings)
    items[0]["owner_phone"] = "private"
    items[1]["status"] = "sold"
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    settings.estate_demo = False
    settings.estate_catalog_path = path
    public = read_catalog(settings)
    assert len(public) == 2
    assert "owner_phone" not in public[0]


async def test_http_submission_is_durable_without_demo_notifications(tmp_path):
    path = tmp_path / "web.db"
    app = create_app(EstateSettings(_env_file=None, estate_demo=True, estate_database_path=path))
    async with TestClient(TestServer(app)) as client:
        response = await client.get("/api/catalog")
        assert response.status == 200
        assert (await response.json())["demo"] is True
        response = await client.get("/")
        assert "telegram.org" in await response.text()
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        p = payload()
        response = await client.post("/api/leads", json=p)
        assert response.status == 201
        result = await response.json()
        assert result["demo"] is True
        response = await client.post("/api/leads", json=p)
        assert (await response.json())["id"] == result["id"]
        p["init_data"] = "user=forged&hash=fake"
        assert (await client.post("/api/leads", json=p)).status == 400
        p.pop("init_data")
        p["website"] = "spam"
        assert (await client.post("/api/leads", json=p)).status == 400
    assert len(LeadStore(path).recent()) == 1
    assert not LeadStore(path).pending()


async def test_origin_and_rate_limit(tmp_path):
    app = create_app(EstateSettings(_env_file=None, estate_demo=True, estate_database_path=tmp_path / "limited.db", estate_public_url="https://estate.example"))
    async with TestClient(TestServer(app)) as client:
        response = await client.post("/api/leads", json=payload(), headers={"Origin": "https://other.example"})
        assert response.status == 403
        for _ in range(10):
            assert (await client.post("/api/leads", json=payload(), headers={"Origin": "https://estate.example"})).status == 201
        assert (await client.post("/api/leads", json=payload())).status == 429


def test_property_service_preserves_object_in_admin_request():
    p = payload()
    p.update(kind="service", service="inspection", property_id="VZ-001")
    p["answers"]["message"] = "Please inspect the terrace."
    clean = validate_lead(p, {"VZ-001"})
    assert clean["property_id"] == "VZ-001"
    assert "VZ-001" in "\n".join(admin_message("ABC", clean))
    with pytest.raises(ValueError):
        validate_lead(p, set())
    p["property_id"] = ""
    assert validate_lead(p, set())["property_id"] == ""

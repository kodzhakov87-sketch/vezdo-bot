"""Real-estate leads, isolated from the existing marketplace database."""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qsl

LANGUAGES = {"de", "ru", "en", "tr", "ar", "cnr"}
CITIES = {"any", "budva", "tivat", "kotor", "bar", "herceg-novi", "becici", "rafailovici", "przno", "sveti-stefan", "petrovac", "buljarica", "rezevici", "dobrota", "prcanj", "stoliv", "perast", "risan", "orahovac", "bigova", "lustica", "krasici", "radovici", "donja-lastva", "igalo", "meljine", "zelenika", "kumbor", "djenovici", "baosici", "bijela", "kamenari", "sutomore", "canj", "dobra-voda", "utjeha", "ulcinj", "donji-stoj", "ada-bojana", "zabljak", "durmitor", "kolasin", "mojkovac", "pluzine", "savnik", "plav", "gusinje"}
ENUMS = {
    "purpose": {"living", "holiday", "investment"},
    "city": CITIES,
    "property_type": {"apartment", "house", "villa", "land", "any"},
    "condition": {"ready", "new", "renovation", "any"},
    "pay": {"own", "credit", "instalments", "unknown"},
    "when": {"month", "three-months", "six-months", "research"},
    "funds": {"ready", "later", "planning"},
    "visit": {"personal", "video", "unknown"},
    "invest": {"long-rental", "holiday-rental", "resale"},
    "decision": {"self", "family", "partner"},
    "budget_scope": {"property", "all-costs"},
}
FEATURES = {"sea", "parking", "lift", "terrace", "furniture", "quiet", "school"}
LABELS = {
    "purpose": "Цель", "city": "Город", "district": "Район", "property_type": "Тип",
    "condition": "Состояние", "budget": "Бюджет (€)", "budget_scope": "Состав бюджета",
    "pay": "Оплата", "beds": "Спальни", "minarea": "Площадь от (м²)",
    "floor": "Этаж", "distance": "Расстояние до моря", "must": "Обязательно",
    "when": "Срок покупки", "funds": "Готовность средств", "visit": "Просмотр",
    "decision": "Решение принимает", "invest": "Инвестиция", "notes": "Пожелания",
    "name": "Имя", "contact": "Контакт", "message": "Сообщение",
}
VALUES = {
    "living": "Для жизни", "holiday": "Отдых / второй дом", "investment": "Инвестиция",
    "any": "Не определено", "budva": "Будва", "tivat": "Тиват", "kotor": "Котор",
    "bar": "Бар", "herceg-novi": "Херцег-Нови", "apartment": "Квартира", "house": "Дом",
    "villa": "Вилла", "land": "Участок", "ready": "Готово", "new": "Новостройка",
    "renovation": "Под ремонт", "own": "Свои средства", "credit": "Кредит",
    "instalments": "Рассрочка", "unknown": "Пока не знаю", "month": "До месяца",
    "three-months": "1–3 месяца", "six-months": "3–6 месяцев", "research": "Изучает рынок",
    "later": "Будут позже", "planning": "Планирует", "personal": "Лично", "video": "Видео",
    "long-rental": "Долгосрочная аренда", "holiday-rental": "Посуточная аренда",
    "resale": "Перепродажа", "self": "Самостоятельно", "family": "С семьёй",
    "partner": "С партнёром", "property": "Только объект", "all-costs": "Все расходы",
    "sea": "Вид на море", "parking": "Парковка", "lift": "Лифт", "terrace": "Терраса",
    "furniture": "Мебель", "quiet": "Тишина", "school": "Школа рядом",
}


def validate_telegram_data(raw: str, token: str, *, now: int | None = None) -> dict:
    """Validate Telegram's initData; never trust initDataUnsafe from the browser."""
    if not token or len(raw) > 16_384:
        raise ValueError("Invalid Telegram authentication")
    pairs = parse_qsl(raw, keep_blank_values=True)
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("Duplicate authentication fields")
    fields = dict(pairs)
    received = fields.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise ValueError("Invalid Telegram signature")
    current = int(time.time()) if now is None else now
    try:
        age = current - int(fields["auth_date"])
        user = json.loads(fields["user"])
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Invalid Telegram data") from exc
    if age < -30 or age > 3600 or not isinstance(user, dict):
        raise ValueError("Expired Telegram authentication")
    if not isinstance(user.get("id"), int) or user["id"] <= 0:
        raise ValueError("Invalid Telegram user")
    return {"id": user["id"], "username": str(user.get("username", ""))[:64]}


def validate_lead(payload: dict, valid_properties: set[str]) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Invalid request")
    kind = payload.get("kind")
    if kind not in {"search", "question", "viewing", "service"}:
        raise ValueError("Invalid request kind")
    language = payload.get("language")
    if language not in LANGUAGES:
        raise ValueError("Invalid language")
    a = payload.get("answers")
    if not isinstance(a, dict) or a.get("consent") is not True:
        raise ValueError("Contact consent is required")
    clean = {}
    for key in ("name", "contact", "district", "floor", "distance", "notes", "message"):
        value = a.get(key, "")
        if not isinstance(value, str) or len(value) > (1500 if key in {"notes", "message"} else 150):
            raise ValueError(f"Invalid {key}")
        clean[key] = value.strip()
    if not clean["name"] or not clean["contact"]:
        raise ValueError("Name and contact are required")
    contact = clean["contact"]
    email = re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact)
    phone = re.fullmatch(r"\+?[\d\s()\-]+", contact)
    if not email and not (phone and 7 <= len(re.sub(r"\D", "", contact)) <= 15):
        raise ValueError("Invalid contact")
    if kind == "search":
        for key, options in ENUMS.items():
            if key == "invest" and a.get("purpose") != "investment":
                continue
            if a.get(key) not in options:
                raise ValueError(f"Invalid {key}")
            clean[key] = a[key]
        for key, upper, required in (("budget", 100_000_000, True), ("beds", 30, True), ("minarea", 100_000, False)):
            value = a.get(key)
            if value in (None, "") and not required:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= upper:
                raise ValueError(f"Invalid {key}")
            if key == "beds" and int(value) != value:
                raise ValueError("Bedrooms must be a whole number")
            clean[key] = value
        features = a.get("must", [])
        if not isinstance(features, list) or len(features) > 7 or any(x not in FEATURES for x in features):
            raise ValueError("Invalid features")
        clean["must"] = list(dict.fromkeys(features))
    elif not clean["message"]:
        raise ValueError("Message is required")
    property_id = payload.get("property_id", "")
    service = payload.get("service", "")
    if (kind in {"question", "viewing"} or (kind == "service" and property_id)) and property_id not in valid_properties:
        raise ValueError("Property is no longer available")
    if kind == "service" and service not in {"video", "inspection", "custom"}:
        raise ValueError("Invalid service")
    attribution = payload.get("attribution", {})
    if not isinstance(attribution, dict):
        raise ValueError("Invalid source")
    source = {}
    for key in ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"):
        value = attribution.get(key, "")
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError("Invalid source")
        if value:
            source[key] = value
    return {"kind": kind, "language": language, "answers": clean, "consent": True,
            "property_id": property_id if kind in {"question", "viewing", "service"} else "",
            "service": service if kind == "service" else "", "attribution": source}


class LeadStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS estate_leads (
                id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
                payload_hash TEXT NOT NULL, created_at INTEGER NOT NULL,
                payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new')""")
            db.execute("""CREATE TABLE IF NOT EXISTS estate_deliveries (
                lead_id TEXT NOT NULL, chat_id INTEGER NOT NULL, delivered_at INTEGER,
                PRIMARY KEY(lead_id, chat_id))""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def save(self, payload: dict, key: str, chats: list[int]) -> str:
        try:
            uuid.UUID(key)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid request identifier") from exc
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        with self.connect() as db:
            prior = db.execute("SELECT id,payload_hash FROM estate_leads WHERE request_key=?", (key,)).fetchone()
            if prior:
                if prior["payload_hash"] != digest:
                    raise ValueError("Request identifier already used")
                return prior["id"]
            lead_id = uuid.uuid4().hex[:12].upper()
            db.execute("INSERT INTO estate_leads(id,request_key,payload_hash,created_at,payload) VALUES(?,?,?,?,?)",
                       (lead_id, key, digest, int(time.time()), encoded))
            db.executemany("INSERT INTO estate_deliveries(lead_id,chat_id) VALUES(?,?)", [(lead_id, x) for x in chats])
        return lead_id

    def pending(self) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("""SELECT l.id,l.payload,d.chat_id FROM estate_leads l
                JOIN estate_deliveries d ON d.lead_id=l.id
                WHERE d.delivered_at IS NULL ORDER BY l.created_at LIMIT 20""").fetchall()
        return [dict(r) for r in rows]

    def mark_delivered(self, lead_id: str, chat_id: int) -> None:
        with self.connect() as db:
            db.execute("UPDATE estate_deliveries SET delivered_at=? WHERE lead_id=? AND chat_id=?", (int(time.time()), lead_id, chat_id))

    def recent(self, limit: int = 10) -> list[dict]:
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT id,created_at,payload,status FROM estate_leads ORDER BY created_at DESC LIMIT ?", (limit,))]

    def set_status(self, lead_id: str, status: str) -> bool:
        if status not in {"new", "contacted", "closed"}:
            raise ValueError("Invalid status")
        with self.connect() as db:
            result = db.execute("UPDATE estate_leads SET status=? WHERE id=?", (status, lead_id))
            return result.rowcount == 1


def admin_message(lead_id: str, payload: dict) -> list[str]:
    kind = {"search": "Подбор недвижимости", "question": "Вопрос об объекте", "viewing": "Просмотр", "service": "Услуга"}[payload["kind"]]
    lines = [f"<b>VEZDO · {kind}</b>", f"Заявка <code>{html.escape(lead_id)}</code>", f"Язык: {payload['language'].upper()}"]
    for key in ("property_id", "service"):
        if payload.get(key):
            lines.append(f"{key}: {html.escape(str(payload[key]))}")
    tg = payload.get("telegram")
    if tg:
        lines.append(f"Telegram: <code>{tg['id']}</code> @{html.escape(tg.get('username', ''))}")
    for key, value in payload["answers"].items():
        if value in (None, "", []):
            continue
        shown = ", ".join(VALUES.get(x, x) for x in value) if isinstance(value, list) else VALUES.get(str(value), str(value))
        shown = shown[:400] + ("…" if len(shown) > 400 else "")
        lines.append(f"<b>{LABELS.get(key, key)}:</b> {html.escape(shown)}")
    for key, value in payload.get("attribution", {}).items():
        lines.append(f"{key}: {html.escape(value)}")
    lines.append("Согласие на связь: да")
    chunks, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > 3500:
            chunks.append(current)
            current = ""
        current += ("\n" if current else "") + line
    if current:
        chunks.append(current)
    return chunks

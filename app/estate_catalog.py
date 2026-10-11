"""Administrator editing of catalog entries and persistent photo uploads."""
from __future__ import annotations

import io
import json
import math
import os
import re
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageOps, UnidentifiedImageError

from app.estate import CITIES, FEATURES, LANGUAGES

STATUSES = {"draft", "available", "reserved", "sold"}
MAX_PHOTO_BYTES = 10 * 1024 * 1024


class CatalogConflict(ValueError):
    pass


def catalog_file(settings) -> Path:
    return settings.estate_preview_catalog_path if settings.estate_demo else settings.estate_catalog_path


def read_all(settings, web_dir: Path) -> list[dict]:
    path = catalog_file(settings)
    if settings.estate_demo and not path.exists():
        path = web_dir / "demo-properties.json"
    if not path.exists():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list) or any(not isinstance(x, dict) for x in items):
        raise ValueError("Invalid catalog")
    return items


def validate_property(value: dict) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Invalid property")
    status = value.get("status", "draft")
    if status not in STATUSES or value.get("city") not in CITIES - {"any"}:
        raise ValueError("Invalid status or city")
    clean = {"status": status, "city": value["city"]}
    for key, upper, positive in (("price", 100_000_000, True), ("area", 100_000, True), ("beds", 30, False), ("floor", 200, False)):
        number = value.get(key)
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
            raise ValueError(f"Invalid {key}")
        if not (0 < number <= upper if positive else 0 <= number <= upper):
            raise ValueError(f"Invalid {key}")
        if key in {"beds", "floor"} and number != int(number):
            raise ValueError(f"Invalid {key}")
        clean[key] = number
    place = value.get("place", "")
    if not isinstance(place, str) or not place.strip() or len(place) > 150:
        raise ValueError("Invalid neighbourhood")
    clean["place"] = place.strip()
    address = value.get("address", "")
    if not isinstance(address, str) or len(address) > 150:
        raise ValueError("Invalid address")
    clean["address"] = address.strip()
    for key, limit in (("title", 150), ("description", 6000), ("costs", 1500)):
        texts = value.get(key, {})
        if not isinstance(texts, dict):
            raise ValueError("Invalid translations")
        clean[key] = {}
        for language in LANGUAGES:
            text = texts.get(language, "")
            if not isinstance(text, str) or len(text) > limit:
                raise ValueError("Invalid translation length")
            clean[key][language] = text.strip()
        if key in {"title", "description"} and not any(clean[key].values()):
            raise ValueError("Title and description are required")
    features = value.get("features", [])
    if not isinstance(features, list) or len(features) > len(FEATURES) or any(not isinstance(x, str) or x not in FEATURES for x in features):
        raise ValueError("Invalid features")
    clean["features"] = list(dict.fromkeys(features))
    if not isinstance(value.get("parking", False), bool):
        raise ValueError("Invalid parking")
    clean["parking"] = value.get("parking", False)
    for key, upper in (("beach_distance", 100000), ("total_floors", 200), ("year_built", 2200), ("terrace_area", 100000)):
        number = value.get(key)
        if number in (None, ""):
            clean[key] = None
        elif isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number) or not 0 <= number <= upper or (key in {"year_built", "total_floors"} and number != int(number)):
            raise ValueError(f"Invalid {key}")
        else:
            clean[key] = number
    for key in ("lift", "furnished"):
        if value.get(key) is not None and not isinstance(value[key], bool):
            raise ValueError(f"Invalid {key}")
        clean[key] = value.get(key)
    condition = value.get("property_condition", "")
    if not isinstance(condition, str) or condition not in {"", "new", "renovated", "good", "renovation"}:
        raise ValueError("Invalid condition")
    clean["property_condition"] = condition
    for key in ("floorplan", "video_url"):
        url = value.get(key, "")
        if not isinstance(url, str) or len(url) > 2048:
            raise ValueError(f"Invalid {key}")
        parsed = urlparse(url)
        local = key == "floorplan" and re.fullmatch(r"/media/[a-f0-9]{32}\.jpg", url)
        if url and not local and not (parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password):
            raise ValueError(f"Invalid {key}")
        clean[key] = url
    images = value.get("images", [])
    if not isinstance(images, list) or len(images) > 20:
        raise ValueError("Maximum 20 photos")
    clean["images"] = []
    for image in images:
        if not isinstance(image, str) or len(image) > 2048:
            raise ValueError("Invalid image URL")
        local = re.fullmatch(r"/media/[a-f0-9]{32}\.jpg", image) or re.fullmatch(r"/static/assets/[A-Za-z0-9_.-]+", image)
        parsed = urlparse(image)
        remote = parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password
        if not local and not remote:
            raise ValueError("Invalid image URL")
        if image not in clean["images"]:
            clean["images"].append(image)
    if status == "available" and not clean["images"]:
        raise ValueError("A published property needs at least one photo")
    return clean


def save_property(settings, web_dir: Path, value: dict, identifier: str | None = None) -> dict:
    clean = validate_property(value)
    items = read_all(settings, web_dir)
    revision = value.get("revision", 0)
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise ValueError("Invalid revision")
    if identifier is not None:
        prior = next((x for x in items if x.get("id") == identifier), None)
        if prior is None:
            raise KeyError(identifier)
        if revision != prior.get("revision", 0):
            raise CatalogConflict("This property has been changed in another session")
        clean["id"] = identifier
    else:
        clean["id"] = "VZ-" + uuid.uuid4().hex[:10].upper()
    clean["revision"] = revision + 1
    clean["updated_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    items = [clean if x.get("id") == clean["id"] else x for x in items]
    if identifier is None:
        items.insert(0, clean)
    path = catalog_file(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(items, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return clean


def save_photo(settings, content: bytes) -> str:
    if not content or len(content) > MAX_PHOTO_BYTES:
        raise ValueError("Photo must be below 10 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as original:
                if original.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("Only JPEG, PNG and WebP photos are supported")
                if original.width * original.height > 30_000_000:
                    raise ValueError("Photo dimensions are too large")
                original.load()
                image = ImageOps.exif_transpose(original).convert("RGB")
                image.thumbnail((3000, 3000))
                # A new encoding removes embedded metadata and unsafe original filenames.
                output = io.BytesIO()
                image.save(output, format="JPEG", quality=90, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid photo") from exc
    directory = settings.estate_preview_upload_path if settings.estate_demo else settings.estate_upload_path
    directory.mkdir(parents=True, exist_ok=True)
    filename = uuid.uuid4().hex + ".jpg"
    (directory / filename).write_bytes(output.getvalue())
    return "/media/" + filename

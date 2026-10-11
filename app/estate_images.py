"""Small, cached display images; full-resolution uploads remain unchanged."""
import os
import uuid
from pathlib import Path

from PIL import Image


def display_photo(source: Path, width: int) -> Path:
    if width not in {240, 640, 1280}:
        raise ValueError("Unsupported image width")
    cache = source.parent / "display"
    target = cache / f"{source.stem}-{width}.webp"
    if target.exists():
        return target
    cache.mkdir(parents=True, exist_ok=True)
    temporary = cache / f"{uuid.uuid4().hex}.tmp"
    try:
        with Image.open(source) as original:
            image = original.convert("RGB")
            image.thumbnail((width, width))
            image.save(temporary, format="WEBP", quality=80, method=4)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target

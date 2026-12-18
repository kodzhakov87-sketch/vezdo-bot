"""Service page definitions shared by routing, generation and sitemap."""
from pathlib import Path
import json
from app.site_config import LANGUAGES

PAGE_LANGUAGES = tuple(LANGUAGES)
HTML_LANGUAGES = {code: value['html'] for code,value in LANGUAGES.items()}
# Google accepts ISO 639-1 hreflang values, unlike HTML's wider BCP 47 registry.
# sr-ME is the regional compatibility annotation; UI and HTML identify Crnogorski.
HREFLANGS = {code: value['hreflang'] for code,value in LANGUAGES.items()}
SERVICE_PAGES = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
SERVICE_BY_SLUG = {p['slug']: p for p in SERVICE_PAGES}

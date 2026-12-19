"""Shared locale, market and route registry. No credentials belong in this module."""
import json
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / 'site_config.json').read_text(encoding='utf-8'))
CONFIG['auth'] = json.loads((ROOT / 'auth_copy.json').read_text(encoding='utf-8'))
CONFIG['shell'] = json.loads((ROOT / 'shell_copy.json').read_text(encoding='utf-8'))
LANGUAGES = CONFIG['languages']
DEFAULT_COUNTRY = CONFIG['default_country']
TERMS = json.loads((ROOT / 'terms.json').read_text(encoding='utf-8'))


def country(code=DEFAULT_COUNTRY):
    if not isinstance(code, str) or code not in CONFIG['countries']:
        raise ValueError('invalid_country')
    return CONFIG['countries'][code]


def country_copy(language, code=DEFAULT_COUNTRY):
    return country(code)['translations'][language]


def route(name, language='ru', **values):
    if language not in LANGUAGES:
        raise ValueError('invalid_language')
    safe = {key: quote(str(value), safe='') for key, value in values.items()}
    return CONFIG['routes'][name].format(lang=language, **safe)


def term(key, language):
    return TERMS[key][language]


def client_config():
    return {**CONFIG, 'terms': TERMS}

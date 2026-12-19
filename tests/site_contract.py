"""Public discovery contract shared by tests, independent of sitemap markup."""
from app.service_pages import PAGE_LANGUAGES, SERVICE_PAGES


def public_urls():
    suffixes = ['', '/partners', '/car-rental', '/privacy']
    suffixes.extend('/services/' + page['slug'] for page in SERVICE_PAGES)
    return {'https://vezdom.com/' + language + suffix
            for language in PAGE_LANGUAGES for suffix in suffixes}

import pytest
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from app.estate_images import display_photo
from app.estate_web import EstateSettings, create_app


def test_display_image_preserves_original_and_reuses_cache(tmp_path):
    source = tmp_path / ('a' * 32 + '.jpg')
    Image.new('RGB', (1800, 1200), 'green').save(source)
    original = source.read_bytes()
    result = display_photo(source, 640)
    with Image.open(result) as image:
        assert image.size == (640, 427)
        assert image.format == 'WEBP'
    timestamp = result.stat().st_mtime_ns
    assert display_photo(source, 640) == result
    assert result.stat().st_mtime_ns == timestamp
    assert source.read_bytes() == original


def test_display_image_rejects_unbounded_sizes(tmp_path):
    with pytest.raises(ValueError):
        display_photo(tmp_path / 'missing.jpg', 100000)


@pytest.mark.asyncio
async def test_photo_response_type_cache_and_invalid_width(tmp_path):
    photo_dir = tmp_path / 'photos'
    photo_dir.mkdir()
    name = 'b' * 32 + '.jpg'
    Image.new('RGB', (1000, 700), 'green').save(photo_dir / name)
    settings = EstateSettings(_env_file=None, estate_demo=True,
                             estate_database_path=tmp_path / 'leads.db',
                             estate_preview_upload_path=photo_dir)
    async with TestClient(TestServer(create_app(settings))) as client:
        response = await client.get('/media/' + name + '?w=640')
        assert response.status == 200
        assert response.content_type == 'image/webp'
        assert 'immutable' in response.headers['Cache-Control']
        assert (await response.read()).startswith(b'RIFF')
        invalid = await client.get('/media/' + name + '?w=100000')
        assert invalid.status == 400
        missing = await client.get('/media/' + 'c' * 32 + '.jpg?w=640')
        assert missing.status == 404
        assert 'immutable' not in missing.headers['Cache-Control']

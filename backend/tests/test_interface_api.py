"""The interface's pictures through the API: list, preview, replace and restore."""
import base64
import io
import os

import fakegame
import pytest
from conftest import wait
from fastapi.testclient import TestClient
from PIL import Image

from f14api import main
from f14mod import images

TILE = 'data/ui/imgassets/tiles/pausehub/tile_1_a01_med.dds'


@pytest.fixture
def pictures(tmp_path):
    """The client over a fake game of its own that has one pause menu item."""
    game_dir = fakegame.build_installed(str(tmp_path / 'game'))
    full = os.path.join(game_dir, *TILE.split('/'))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'wb') as f:
        f.write(images.dds(Image.new('RGBA', (512, 128), (90, 90, 90, 255))))
    c = TestClient(main.app)
    r = c.post('/api/game', json={'path': game_dir})
    assert r.status_code == 200, r.text
    wait(lambda: main.game.state in ('ready', 'error'))
    assert main.game.state == 'ready', main.game.error
    yield c
    c.delete('/api/interface')


def _data(color) -> str:
    buf = io.BytesIO()
    Image.new('RGB', (300, 100), color).save(buf, 'PNG')
    return base64.b64encode(buf.getvalue()).decode()


def _pixel(response):
    assert response.status_code == 200, response.text
    return Image.open(io.BytesIO(response.content)).convert('RGB').getpixel((400, 64))


def test_replace_and_restore(pictures):
    c = pictures
    listed = c.get('/api/interface').json()
    assert listed['edited'] is False
    pause = next(g for g in listed['groups'] if g['id'] == 'pause')
    assert pause['pictures'] == [{'slot': TILE, 'name': 'tile_1_a01_med', 'size': [512, 128], 'preview': True, 'version': None}]
    assert _pixel(c.post('/api/interface/preview', json={'slot': TILE, 'picture': _data((200, 0, 0))}))[0] > 150

    saved = c.put('/api/interface', json={'pictures': {TILE: _data((0, 200, 0))}}).json()
    assert saved['edited'] is True and saved['updated_at']
    assert _pixel(c.get('/api/interface/picture', params={'slot': TILE}))[1] > 150
    assert _pixel(c.get('/api/interface/picture', params={'slot': TILE, 'game_only': True}))[1] < 120

    assert c.put('/api/interface', json={'pictures': {TILE: None}}).json()['edited'] is False
    c.put('/api/interface', json={'pictures': {TILE: _data((0, 200, 0))}})
    assert c.delete('/api/interface').json()['edited'] is False


def test_unknown_or_bad_pictures_are_refused(pictures):
    c = pictures
    assert c.get('/api/interface/picture', params={'slot': 'data/db/fifa_ng_db.db'}).status_code == 404
    assert c.put('/api/interface', json={'pictures': {'data/ui/x.dds': _data((1, 1, 1))}}).status_code == 400
    r = c.put('/api/interface', json={'pictures': {TILE: base64.b64encode(b'not a picture').decode()}})
    assert r.status_code == 400
    assert c.get('/api/interface').json()['edited'] is False

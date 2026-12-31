"""The Patches screen through the API: read, switch on, save and all off."""
import os

import pytest
from fastapi.testclient import TestClient

from f14api import main

MATCH_OFF = {'more_substitutions': False, 'bigger_bench': False, 'background_sound': False}


@pytest.fixture
def patches():
    c = TestClient(main.app)
    yield c
    c.delete('/api/patches')


def test_patches_switch_on_and_off(patches):
    client = patches
    assert client.get('/api/patches').json() == {'patches': {'custom_scoreboard': False, 'close_up_heads': False, **MATCH_OFF, 'crash_log': False}, 'edited': False}
    r = client.put('/api/patches', json={'patches': {'custom_scoreboard': True}})
    assert r.status_code == 200 and r.json() == {'patches': {'custom_scoreboard': True, 'close_up_heads': False, **MATCH_OFF, 'crash_log': False}, 'edited': True}
    assert client.get('/api/status').json()['project'].get('game_patch') == 1
    assert client.put('/api/patches', json={'patches': {'unknown': True}}).status_code == 400
    assert client.delete('/api/patches').json()['edited'] is False


def test_crash_log_does_not_replace_the_dll_of_another_tool(client, tmp_path, monkeypatch):
    patch = tmp_path / 'patch'
    patch.mkdir()
    (patch / 'dinput8.dll').write_bytes(b'crash log')
    monkeypatch.setattr(main.settings, 'PATCH_DIR', str(patch))
    game_folder = main.game.game_dir
    other = os.path.join(game_folder, 'dinput8.dll')
    with open(other, 'wb') as f:
        f.write(b'other tool')
    try:
        r = client.post('/api/patch/install')
        assert r.status_code == 409 and r.json()['detail']['code'] == 'crash_log_other_dll'
        with open(other, 'rb') as f:
            assert f.read() == b'other tool'
    finally:
        os.remove(other)

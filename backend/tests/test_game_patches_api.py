"""The Patches screen through the API: read, switch on, save and all off."""
import pytest
from fastapi.testclient import TestClient

from f14api import main


@pytest.fixture
def client():
    c = TestClient(main.app)
    yield c
    c.delete('/api/patches')


def test_patches_switch_on_and_off(client):
    assert client.get('/api/patches').json() == {'patches': {'custom_scoreboard': False}, 'edited': False}
    r = client.put('/api/patches', json={'patches': {'custom_scoreboard': True}})
    assert r.status_code == 200 and r.json() == {'patches': {'custom_scoreboard': True}, 'edited': True}
    assert client.get('/api/status').json()['project'].get('game_patch') == 1
    assert client.put('/api/patches', json={'patches': {'unknown': True}}).status_code == 400
    assert client.delete('/api/patches').json()['edited'] is False

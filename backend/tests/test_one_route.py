"""Every screen draws itself with one request, and that request asks the database a fixed number of questions: its
answers bring what its rows point at, and a longer list costs no more queries than a short one."""
import sqlite3

import fakegame
import pytest


@pytest.fixture
def statements(monkeypatch):
    """The SQL run since the list was last cleared."""
    seen: list[str] = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(seen.append)
        return con
    monkeypatch.setattr(sqlite3, 'connect', traced)
    return seen


def _count(client, statements, url: str) -> int:
    client.get(url)  # what is read once per change (who wears each item) is not the list's
    statements.clear()
    r = client.get(url)
    assert r.status_code == 200, r.text
    return len(statements)


@pytest.mark.parametrize('url, create, field', [
    ('/api/picker/adboards', '/api/adboards', 'id'),
    ('/api/picker/equipment/boot', '/api/equipment/boot', 'code'),
    ('/api/picker/equipment/namefont', '/api/equipment/namefont', 'code'),
    ('/api/picker/formations', '/api/formations', 'id'),
])
def test_queries_do_not_grow_with_the_rows(client, statements, url, create, field):
    body = {'copy_of': 8} if create == '/api/formations' else {}

    def add(n):
        r = client.post(create, json={'name': f'N{n:02d}', **body})
        assert r.status_code == 200, r.text
        return r.json()[field]
    made = [add(1)]
    before = _count(client, statements, url)
    made += [add(n) for n in range(2, 8)]
    assert _count(client, statements, url) == before
    for oid in made:
        assert client.delete(f'{create}/{oid}').status_code == 200


def test_details_bring_what_they_point_at(client):
    kept = client.get('/api/status').json()['project']
    board = client.post('/api/adboards', json={'name': 'N01'}).json()['id']
    boot = client.post('/api/equipment/boot', json={'name': 'N01'}).json()['code']
    team, league = f'/api/teams/{fakegame.TEAM}', f'/api/leagues/{fakegame.LEAGUE}'
    # a saved screen answers with the same whole detail its GET gives
    saved = client.put(f'{league}/adboard', json={'adboard': board}).json()
    assert saved == client.get(league).json() and saved['adboard']['name'] == 'N01'
    assert {r['id'] for r in saved['teams']} == set(saved['team_ids']) and saved['game_teams'] == []
    assert [c['id'] for c in saved['countries']] == [saved['country_id']] and saved['tournament_id'] is None
    row = next(r for r in client.get('/api/leagues').json()['items'] if r['id'] == fakegame.LEAGUE)
    assert row['adboard'] == {'id': board, 'is_new': True, 'name': 'N01', 'picture': None, 'hidden': False}
    # a team taken out of the league is still named, for "the game's teams again"
    out = client.put(f'{league}/teams', json={'team_ids': [t for t in saved['team_ids'] if t != fakegame.TEAM]}).json()
    assert [r['id'] for r in out['game_teams']] == [fakegame.TEAM]
    client.delete(f'{league}/teams')
    shown = client.put(team, json={'fields': {'rivalteam': fakegame.TEAM}}).json()
    assert shown == client.get(team).json()
    assert shown['refs']['team'][str(fakegame.TEAM)] == shown['name']
    assert next(r for r in shown['leagues'] if r['id'] == fakegame.LEAGUE)['adboard'] == row['adboard']
    client.delete(f'{team}/edits')
    player = f'/api/players/{fakegame.KEEPER}'
    worn = client.put(player, json={'fields': {'shoetypecode': boot}}).json()
    assert worn['boots'][0]['name'] == 'N01' and worn == client.get(player).json()
    client.delete(f'{player}/edits')
    client.put(f'{league}/adboard', json={'adboard': None})
    client.delete(f'/api/adboards/{board}')
    client.delete(f'/api/equipment/boot/{boot}')
    assert client.get('/api/status').json()['project'] == kept


def test_the_players_list_follows_every_save(client):
    """The overall is stored with the player: a save must show at once, in any order."""
    pid = client.get('/api/players', params={'size': 25}).json()['items'][-1]['id']
    path, before = f'/api/players/{pid}', client.get(f'/api/players/{pid}').json()['saved']

    def line(**asked):
        return next(p for p in client.get('/api/players', params={'size': 100, **asked}).json()['items']
                    if p['id'] == pid)
    seen = []
    for value in (20, 95, 60):
        saved = {**before, 'preferredposition1': 0, 'internationalrep': 1, **dict.fromkeys(
            ('gkreflexes', 'gkhandling', 'gkdiving', 'gkpositioning', 'gkkicking', 'reactions'), value)}
        r = client.put(path, json={'fields': saved})
        assert r.status_code == 200, r.text
        seen.append(line()['overall'])
        assert line(sort='name') == line(sort='team') == line(sort='overall')  # the order asks for other columns only
    assert seen == [20, 95, 60]
    client.put(path, json={'fields': before})

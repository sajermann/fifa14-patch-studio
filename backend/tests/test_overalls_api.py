"""The overall of the project's players, stored in its database by everything that writes a player."""
import fakegame
from conftest import wait
from f14api import main
from f14mod import overall

RATED = ('gkreflexes', 'gkhandling', 'gkdiving', 'gkpositioning', 'gkkicking', 'reactions')


def keeper(value: int, name: str = 'O01 Overall') -> dict:
    return {'name.common': name, 'preferredposition1': 0, 'internationalrep': 1, **dict.fromkeys(RATED, value)}


def stored() -> dict[int, int | None]:
    """What the project has stored, checked against all of it worked out again."""
    project = main.project()
    con = project.connect()
    try:
        found = dict(con.execute('SELECT player_id, overall FROM player_overalls').fetchall())
        overall.store(con, project.catalog_path)
        assert dict(con.execute('SELECT player_id, overall FROM player_overalls').fetchall()) == found
        con.rollback()
    finally:
        con.close()
    return found


def test_every_save_stores_the_overall(client):
    original = fakegame.STAR
    game = client.get(f'/api/players/{original}').json()
    r = client.put(f'/api/players/{original}', json={'fields': keeper(91)})
    assert r.status_code == 200 and r.json()['overall'] == stored()[original] == 91
    client.delete(f'/api/players/{original}/edits')  # the game's again: nothing stored
    assert original not in stored() and client.get(f'/api/players/{original}').json()['overall'] == game['overall']

    copy = client.post('/api/players', json={'fields': {'name.common': 'O02 Overall'}, 'template': original}).json()
    assert copy['overall'] == stored()[copy['id']]
    blank = client.post('/api/players', json={'fields': {'name.common': 'O03 Overall'}}).json()
    assert blank['overall'] is None and stored()[blank['id']] is None
    client.put(f"/api/players/{copy['id']}", json={'fields': keeper(33)})
    assert stored()[copy['id']] == 33
    for made in (copy, blank):
        client.delete(f"/api/players/{made['id']}")
        assert made['id'] not in stored()


def test_an_import_stores_the_overall(client):
    pid = client.post('/api/players', json={'fields': keeper(77), 'template': fakegame.STAR}).json()['id']
    tree = client.post('/api/share/export', json={'kind': 'player', 'id': pid}).json()
    content = client.post(f"/api/share/export/{tree['token']}/zip", json={'keys': [f'player:{pid}']}).content
    client.put(f'/api/players/{pid}', json={'fields': keeper(40)})
    made = []
    for as_new in ([f'player:{pid}'], []):  # as a new player, then over the one it came from
        found = client.post('/api/share/inspect', content=content, headers={'content-type': 'application/zip'}).json()
        before = set(stored())
        r = client.post('/api/share/apply', json={'token': found['token'], 'keys': list(found['nodes']),
                                                  'as_new': as_new})
        assert r.status_code == 200, r.text
        wait(lambda: client.get('/api/job').json()['state'] != 'running')
        assert client.get('/api/job').json()['state'] == 'done'
        assert main.project().tournaments_from()  # (the import works the tournaments out again too)
        after = stored()
        made += set(after) - before
        assert after[made[0]] == 77 and after[pid] == (40 if as_new else 77)
    assert len(made) == 1
    for one in (pid, *made):
        client.delete(f'/api/players/{one}')


def test_an_older_project_gets_its_overalls(client):
    client.put(f'/api/players/{fakegame.STAR}', json={'fields': keeper(66)})
    project = main.project()
    con = project.connect()
    con.execute('DROP TABLE player_overalls')  # as schema 24 left it
    con.execute("DELETE FROM meta WHERE key = 'overalls_of'")
    con.execute("UPDATE meta SET value = '24' WHERE key = 'schema'")
    con.commit()
    con.close()
    assert client.get(f'/api/players/{fakegame.STAR}').json()['overall'] == 66 == stored()[fakegame.STAR]
    client.delete(f'/api/players/{fakegame.STAR}/edits')

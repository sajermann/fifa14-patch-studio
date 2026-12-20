"""Export and import through the API: the tree of what goes, the zip, and the zip coming back with new ids."""
import io
import zipfile

import fakegame
from conftest import wait


def test_export_then_import_into_the_same_project(client):
    team = client.post('/api/teams', json={'names': {'full': {'*': 'T01 Export'}}, 'template': fakegame.TEAM,
                                           'league_ids': [fakegame.PLAIN_LEAGUE]}).json()
    tid = team['id']
    a = client.post('/api/players', json={'fields': {'name.common': 'A01 Export'}, 'template': fakegame.STAR}).json()
    b = client.post('/api/players', json={'fields': {'name.common': 'A02 Export'}, 'template': fakegame.STAR}).json()
    rows = [{'player': a['id'], 'jersey': 10, 'slot': 25}, {'player': b['id'], 'jersey': 1, 'slot': 0}]
    assert client.put(f'/api/teams/{tid}/roster', json={'rows': rows}).status_code == 200

    r = client.post('/api/share/export', json={'kind': 'team', 'id': tid})
    assert r.status_code == 200, r.text
    tree = r.json()
    assert tree['roots'] == [f'team:{tid}']
    assert set(tree['nodes'][f'team:{tid}']['children']) == {f"player:{a['id']}", f"player:{b['id']}"}
    assert tree['nodes'][f"player:{a['id']}"]['name'] == 'A01 Export'

    # the second player left out: the zip has the team and the first one only, and the team does not point at him
    keys = [f'team:{tid}', f"player:{a['id']}"]
    r = client.post(f"/api/share/export/{tree['token']}/zip", json={'keys': keys})
    assert r.status_code == 200 and 'T01-Export.zip' in r.headers['content-disposition']
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        import json
        manifest = json.loads(z.read('manifest.json'))
    assert manifest['format'] == 'fifa14-patch-studio'
    assert [(i['kind'], i['id']) for i in manifest['items']] == [('team', tid), ('player', a['id'])]
    squad = [row['player_id'] for row in manifest['items'][0]['tables']['team_rosters']]
    assert squad == [a['id']]

    r = client.post('/api/share/inspect', content=r.content, headers={'content-type': 'application/zip'})
    assert r.status_code == 200, r.text
    found = r.json()
    assert found['origin'] == 'own'
    team_node = found['nodes'][f'team:{tid}']
    player_node = found['nodes'][f"player:{a['id']}"]
    # the project's own zip coming back: it updates the items it came from, or they come in as new ones (as_new)
    assert team_node['reason'] == 'updates' and team_node['new_id'] == tid and team_node['changed'] is False
    assert player_node['reason'] == 'updates' and player_node['new_id'] == a['id']
    assert team_node['alt_reason'] == 'taken' and team_node['alt_id'] != tid
    assert player_node['alt_reason'] == 'taken' and player_node['alt_id'] not in (a['id'], b['id'])
    new_team = {'new_id': team_node['alt_id']}
    new_player = {'new_id': player_node['alt_id']}
    r = client.post('/api/share/apply', json={'token': found['token'], 'keys': list(found['nodes']),
                                              'as_new': list(found['nodes'])})
    assert r.status_code == 200, r.text
    assert r.json()['kind'] == 'import'
    wait(lambda: client.get('/api/job').json()['state'] != 'running')
    job = client.get('/api/job').json()
    assert job['state'] == 'done', job
    assert job['result']['count'] == 2
    prog = client.get('/api/share/apply/progress').json()
    assert not prog['running'] and prog['step'] == 'save' and prog['result']['count'] == 2 and prog['elapsed'] >= 0

    copy = client.get(f"/api/teams/{new_team['new_id']}").json()
    assert [p['id'] for p in copy['roster']] == [new_player['new_id']]
    assert new_team['new_id'] in client.get(f'/api/leagues/{fakegame.PLAIN_LEAGUE}').json()['team_ids']
    assert client.get(f"/api/players/{new_player['new_id']}").json()['saved']['name.common'] == 'A01 Export'
    # the token is used up
    assert client.post('/api/share/apply', json={'token': found['token'], 'keys': []}).status_code == 404

    # the other tests count on the ids they create: everything created here leaves the project
    for kind, ids in (('team', [tid, new_team['new_id']]), ('player', [a['id'], b['id'], new_player['new_id']])):
        r = client.post('/api/bulk-delete', json={'kind': kind, 'ids': ids})
        assert sorted(r.json()['deleted']) == sorted(ids), r.json()


def test_import_refuses_what_it_does_not_know(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('other.txt', 'x')
    r = client.post('/api/share/inspect', content=buf.getvalue())
    assert r.status_code == 400 and r.json()['detail']['code'] == 'unknown_zip'
    r = client.post('/api/share/inspect', content=b'not a zip')
    assert r.status_code == 400 and r.json()['detail']['code'] == 'not_a_zip'


def test_an_untouched_game_entity_has_nothing_to_export(client):
    r = client.post('/api/share/export', json={'kind': 'player', 'id': fakegame.STAR})
    assert r.status_code == 409 and r.json()['detail']['code'] == 'share_nothing_to_export'


def test_an_update_keeps_the_parts_sent_in_keep(client):
    team = client.post('/api/teams', json={'names': {'full': {'*': 'T02 Keep'}}, 'template': fakegame.TEAM,
                                           'league_ids': [fakegame.PLAIN_LEAGUE]}).json()
    tid = team['id']
    a = client.post('/api/players', json={'fields': {'name.common': 'A03 Keep'}, 'template': fakegame.STAR}).json()
    b = client.post('/api/players', json={'fields': {'name.common': 'A04 Keep'}, 'template': fakegame.STAR}).json()
    rows = [{'player': a['id'], 'jersey': 10, 'slot': 25}, {'player': b['id'], 'jersey': 1, 'slot': 0}]
    assert client.put(f'/api/teams/{tid}/roster', json={'rows': rows}).status_code == 200
    tree = client.post('/api/share/export', json={'kind': 'team', 'id': tid}).json()
    keys = [f'team:{tid}', f"player:{a['id']}", f"player:{b['id']}"]
    content = client.post(f"/api/share/export/{tree['token']}/zip", json={'keys': keys}).content

    # after the export: another squad and name in the project
    mine = [{'player': b['id'], 'jersey': 7, 'slot': 25}, {'player': a['id'], 'jersey': 3, 'slot': 0}]
    assert client.put(f'/api/teams/{tid}/roster', json={'rows': mine}).status_code == 200
    found = client.post('/api/share/inspect', content=content, headers={'content-type': 'application/zip'}).json()
    node = found['nodes'][f'team:{tid}']
    assert node['reason'] == 'updates' and node['groups'] == []  # never imported: not changed since an import
    r = client.post('/api/share/apply', json={'token': found['token'], 'keys': list(found['nodes']),
                                              'keep': {f'team:{tid}': ['lineup', 'nonsense']}})
    assert r.status_code == 200, r.text
    wait(lambda: client.get('/api/job').json()['state'] != 'running')
    assert client.get('/api/job').json()['state'] == 'done'
    squad = client.get(f'/api/teams/{tid}').json()['roster']
    assert [(p['id'], p['jersey']) for p in squad] == [(b['id'], 7), (a['id'], 3)]

    for kind, ids in (('team', [tid]), ('player', [a['id'], b['id']])):
        r = client.post('/api/bulk-delete', json={'kind': kind, 'ids': ids})
        assert sorted(r.json()['deleted']) == sorted(ids), r.json()


def test_the_original_values_an_import_compares_with_are_the_screens(client):
    from f14api import main, queries
    team = client.post('/api/teams', json={'names': {'full': {'*': 'T03 Original'}}, 'template': fakegame.TEAM,
                                           'league_ids': [fakegame.PLAIN_LEAGUE]}).json()
    blank = client.post('/api/teams', json={'names': {'full': {'*': 'T04 Original'}}, 'template': None,
                                            'league_ids': [fakegame.PLAIN_LEAGUE]}).json()
    player = client.post('/api/players', json={'fields': {'name.common': 'A05 Original'},
                                               'template': fakegame.STAR}).json()
    cases = [('team', team['id']), ('team', blank['id']), ('team', fakegame.TEAM), ('player', player['id']),
             ('player', fakegame.STAR), ('league', fakegame.PLAIN_LEAGUE)]
    with main.db() as con:
        for kind, oid in cases:
            screen = client.get(f'/api/{kind}s/{oid}').json()
            assert queries.original_values(con, kind, oid) == screen['values'], (kind, oid)
        assert queries.original_values(con, 'stadium', 1) == {}
    for kind, ids in (('team', [team['id'], blank['id']]), ('player', [player['id']])):
        r = client.post('/api/bulk-delete', json={'kind': kind, 'ids': ids})
        assert sorted(r.json()['deleted']) == sorted(ids), r.json()


def test_a_formation_that_comes_in_takes_an_id_of_the_formations_the_app_creates(client):
    from f14api import main
    from f14api.share_routes import GameDestination
    from f14mod import fifa14
    made = client.post('/api/formations', json={'name': 'Taken', 'copy_of': 8}).json()
    with main.db() as con:
        dest = GameDestination(con)
        assert dest.in_game('formation', 33) and not dest.in_game('formation', 34)
        assert not dest.in_range('formation', 33) and dest.in_range('formation', fifa14.FIRST_OWN_FORMATION)
        assert dest.used('formation', made['id']) and not dest.used('formation', made['id'] + 1)
        assert dest.allocate('formation', set()) == made['id'] + 1
        assert dest.allocate('formation', {made['id'] + 1}) == made['id'] + 2
    assert client.delete(f"/api/formations/{made['id']}").status_code == 200


def test_the_import_tree_shows_the_formation_a_team_brings(client):
    team = client.post('/api/teams', json={'names': {'full': {'*': 'T02 Shape'}}, 'template': fakegame.TEAM,
                                           'league_ids': [fakegame.PLAIN_LEAGUE]}).json()
    tid = team['id']

    def node():
        tree = client.post('/api/share/export', json={'kind': 'team', 'id': tid}).json()
        r = client.post(f"/api/share/export/{tree['token']}/zip", json={'keys': [f'team:{tid}']})
        found = client.post('/api/share/inspect', content=r.content, headers={'content-type': 'application/zip'})
        return found.json()['nodes'][f'team:{tid}']
    assert client.put(f'/api/teams/{tid}', json={'fields': {'formation': 8}}).status_code == 200
    shown = node()['formation']
    assert shown['game'] and shown['name']  # one of the game's 33, by its name
    made = client.post('/api/formations', json={'name': 'Mine', 'copy_of': 8}).json()
    assert client.put(f'/api/teams/{tid}', json={'fields': {'formation': made['id']}}).status_code == 200
    assert node()['formation'] == {'name': 'Mine', 'game': False}  # a drawing: one of the project's formations

    assert client.post('/api/bulk-delete', json={'kind': 'team', 'ids': [tid]}).json()['deleted'] == [tid]
    assert client.delete(f"/api/formations/{made['id']}").status_code == 200

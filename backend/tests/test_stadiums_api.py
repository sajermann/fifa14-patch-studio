"""Stadiums the user creates, through the API: a copy of a game stadium or a downloaded stadium's folder, its scene,
its menu picture, a team moved to it, and delete."""
import base64
import io
import os

import fakegame
from conftest import wait
from PIL import Image


def _png(color) -> str:
    buf = io.BytesIO()
    Image.new('RGB', (80, 40), color).save(buf, 'PNG')
    return base64.b64encode(buf.getvalue()).decode()


def _folder(root, sid=158):
    """A downloaded stadium's folder: scene, day and night textures, crowd and glares."""
    folder = os.path.join(root, 'A01 Stadium')
    for name, data in ((f'stadium_{sid}.rx3', b'A01 scene'), (f'stadium_{sid}_1_textures.rx3', b'day'),
                       (f'stadium_{sid}_3_textures.rx3', b'night'), (f'crowd_{sid}_1.dat', b'crowd'),
                       (f'glares_{sid}_1.lnx', f'<Effect name="glares_{sid}_1">'.encode())):
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), 'wb') as f:
            f.write(data)
    return folder


def test_created_stadium_crud(client, tmp_path):
    assert client.post('/api/stadiums', json={'names': {'full': {'*': ' '}}}).status_code == 400  # name required
    bad = client.post('/api/stadiums', json={'names': {'full': {'*': 'A01'}}, 'folder': str(tmp_path)})
    assert bad.status_code == 400 and bad.json()['detail']['code'] == 'stadium_no_stadium'
    assert client.post('/api/stadiums', json={'names': {'full': {'*': 'A01'}}, 'template': 9999}).status_code == 400

    # from scratch: blank, with the warnings that keep it out of the patch; deleted again
    r = client.post('/api/stadiums', json={'names': {'full': {'*': 'A00 Scratch'}}})
    blank = r.json()
    assert blank['template'] is None and blank['capacity'] is None and blank['country'] is None
    assert blank['values']['cameraheight'] is None and blank['conditions'] == []
    assert blank['files'] == [] and blank['pictures'] == [] and blank['times'] == []
    codes = {i['code'] for i in client.get('/api/issues').json()['issues'] if i['id'] == blank['id']}
    assert codes == {'stadium_without_scene', 'stadium_without_pictures', 'stadium_missing_fields'}
    defaults = client.get(f"/api/stadiums/{blank['id']}/defaults").json()
    assert defaults['id'] == 158 and 'values' in defaults  # the generic stadium (not in the fake game)
    assert client.delete(f"/api/stadiums/{blank['id']}").status_code == 200

    # a game stadium takes a downloaded stadium's folder (its 3D), and goes back to the game's
    r = client.put('/api/stadiums/3/scene', json={'folder': _folder(str(tmp_path / 'game'))})
    assert r.status_code == 200, r.text
    game_stadium = r.json()
    assert game_stadium['own_scene'] and game_stadium['edited'] and game_stadium['folder_stadium'] == 158
    assert game_stadium['times'] == [1, 3] and 'data/sceneassets/stadium/stadium_3.rx3' in [f['path'] for f in game_stadium['files']]
    r = client.delete('/api/stadiums/3/scene')
    assert not r.json()['own_scene'] and r.json()['folder_stadium'] is None and not r.json()['edited']

    # a copy of the game's stadium 3
    r = client.post('/api/stadiums', json={'names': {'full': {'*': 'A01 Copy'}}, 'template': 3})
    assert r.status_code == 200, r.text
    copy = r.json()
    assert copy['id'] == 266 and copy['is_new'] and copy['template'] == 3 and copy['template_name'] == 'Test Ground'
    assert copy['name'] == 'A01 Copy' and copy['capacity'] == 12345 and copy['home_team'] is None
    assert not copy['own_scene'] and copy['files'] == []  # the fake game's stadium has no scene

    # from a folder: the folder's stadium (158) is not in the fake game, so the generic row is the template
    r = client.post('/api/stadiums', json={'names': {'full': {'*': 'A02 Folder'}}, 'folder': _folder(str(tmp_path))})
    assert r.status_code == 200, r.text
    own = r.json()
    sid = own['id']
    assert sid == 267 and own['own_scene'] and own['times'] == [1, 3]
    assert [f['path'] for f in own['files']] == [f'data/sceneassets/crowdplacement/crowd_{sid}_1.dat',
                                                 f'data/sceneassets/fx/glares_{sid}_1.lnx',
                                                 f'data/sceneassets/stadium/stadium_{sid}.rx3',
                                                 f'data/sceneassets/stadium/stadium_{sid}_1_textures.rx3',
                                                 f'data/sceneassets/stadium/stadium_{sid}_3_textures.rx3']

    listed = {s['id']: s for s in client.get('/api/stadiums', params={'origin': 'project'}).json()['items']}
    assert listed[sid]['is_new'] and listed[sid]['has_3d'] and listed[sid]['name'] == 'A02 Folder'
    assert {s['id'] for s in client.get('/api/options').json()['stadiums']} >= {266, sid}

    # the edit form, a menu picture, a team moved to it
    r = client.put(f'/api/stadiums/{sid}', json={'names': {'full': {'*': 'A02 Renamed'}}, 'fields': {'capacity': 1000}})
    assert r.status_code == 200 and r.json()['name'] == 'A02 Renamed' and r.json()['capacity'] == 1000
    r = client.put(f'/api/stadiums/{sid}/picture/1', json={'data': _png((0, 0, 200))})
    assert r.json()['own_pictures'] == [1]
    assert client.get(f'/api/image/stadium/{sid}/1').headers['content-type'] == 'image/png'
    assert client.put(f'/api/stadiums/{sid}/picture/2', json={'data': _png((0, 0, 200))}).status_code == 404
    # a game stadium's picture too: it becomes edited, and back to the game's
    r = client.put('/api/stadiums/3/picture/0', json={'data': _png((0, 200, 0))})
    assert r.json()['own_pictures'] == [0] and r.json()['edited']
    assert client.delete('/api/stadiums/3/picture/0').json()['own_pictures'] == []
    assert client.put(f'/api/teams/{fakegame.SMALL_TEAM}/stadium', json={'stadium': sid}).status_code == 200
    assert [t['id'] for t in client.get(f'/api/stadiums/{sid}').json()['teams']] == [fakegame.SMALL_TEAM]

    # the scene back to the template's, then deleted: the team goes back to the game's stadium
    assert not client.delete(f'/api/stadiums/{sid}/scene').json()['own_scene']
    assert client.delete('/api/stadiums/3').status_code == 400  # not created
    r = client.post('/api/bulk-delete', json={'kind': 'stadium', 'ids': [266, sid]})
    assert sorted(r.json()['deleted']) == [266, sid]
    assert client.get(f'/api/stadiums/{sid}').status_code == 404
    assert client.get(f'/api/teams/{fakegame.SMALL_TEAM}').json()['stadium_changed'] is False


def test_hide_created_stadium(client):
    """Hide: a created stadium is left out of the patch (listed as hidden, no warnings); a game stadium is not hidden."""
    sid = client.post('/api/stadiums', json={'names': {'full': {'*': 'A01 Hidden'}}}).json()['id']
    assert client.put('/api/stadiums/3/hidden', json={'hidden': True}).status_code == 400
    assert any(i['id'] == sid for i in client.get('/api/issues').json()['issues'])
    stadium = client.put(f'/api/stadiums/{sid}/hidden', json={'hidden': True}).json()
    assert stadium['hidden']
    row = next(r for r in client.get('/api/stadiums', params={'ids': str(sid)}).json()['items'] if r['id'] == sid)
    assert row['hidden']
    assert not any(i['id'] == sid and i['kind'] == 'stadium' for i in client.get('/api/issues').json()['issues'])
    assert not client.put(f'/api/stadiums/{sid}/hidden', json={'hidden': False}).json()['hidden']
    client.delete(f'/api/stadiums/{sid}')


def test_copy_of_a_created_stadium(client, tmp_path):
    """A copy of a stadium of the project takes its scene, pictures and fields, and keeps them when it is deleted."""
    made = client.post('/api/stadiums', json={'names': {'full': {'*': 'A01 Model'}},
                                              'folder': _folder(str(tmp_path))}).json()
    sid = made['id']
    client.put(f'/api/stadiums/{sid}', json={'names': {'full': {'*': 'A01 Model'}}, 'fields': {'capacity': 1000}})
    client.put(f'/api/stadiums/{sid}/picture/1', json={'data': _png((0, 0, 200))})
    r = client.post('/api/stadiums', json={'names': {'full': {'*': 'A02 Copy'}}, 'template': sid})
    assert r.status_code == 200, r.text
    copy = r.json()
    assert copy['id'] != sid and copy['name'] == 'A02 Copy' and copy['capacity'] == 1000
    assert copy['own_scene'] and copy['own_pictures'] == [1] and copy['template'] == made['template']
    assert copy['folder_stadium'] == made['folder_stadium'] and len(copy['files']) == len(made['files'])
    assert client.delete(f'/api/stadiums/{sid}').status_code == 200
    after = client.get(f"/api/stadiums/{copy['id']}").json()
    assert after['files'] == copy['files'] and after['own_pictures'] == [1]
    assert client.get(f"/api/image/stadium/{copy['id']}/1").status_code == 200


def test_sideline(client):
    """Where the coaches stand and the substitutes sit: nothing when the stadium has nothing, the proposed ones only when
    asked for, and the user's, saved with the form."""
    from fakebench import markers, scene
    from f14api import main
    assert client.get('/api/stadiums/9999/sideline').status_code == 404
    url = '/api/stadiums/3/sideline'
    found = client.get(url).json()  # the fake game has no attribute database nor scene
    assert found['technical_areas'] is None and found['source'] is None and found['bench_seats'] is None
    assert len(found['game_areas']) == 8
    asked = client.get(f'{url}/automatic', params={'field': 'technical_areas'}).json()
    assert len(asked['value']) == 8 and asked['source'] == 'default'
    assert client.get(f'{url}/automatic', params={'field': 'bench_seats'}).json() == {'value': None}
    assert client.get(f'{url}/automatic', params={'field': 'capacity'}).status_code == 422
    sid = client.post('/api/stadiums', json={'names': {'full': {'*': 'A08'}}, 'template': 3}).json()['id']
    try:
        right = [-700, -600, -500, -3983, 0, 500, 600, 700, -3983, 0]
        main.project().set_stadium_scene(sid, {'data/sceneassets/stadium/stadium_#.rx3': scene(markers(z=-4200))})
        assert client.get(f'/api/stadiums/{sid}/sideline').json()['bench_seats'][3] == -4200
        value = client.get(f'/api/stadiums/{sid}/sideline/automatic', params={'field': 'bench_seats'}).json()['value']
        assert value == right
        assert client.get(f'/api/stadiums/{sid}').json()['saved'].get('bench_seats') is None  # nothing is saved by asking
        saved = client.put(f'/api/stadiums/{sid}', json={'names': {'full': {'*': 'A08'}}, 'fields': {'bench_seats': value}})
        assert saved.json()['saved']['bench_seats'] == right
        assert client.get(f'/api/stadiums/{sid}/sideline').json()['bench_seats'][3] == -4200  # what it came with
    finally:
        client.delete(f'/api/stadiums/{sid}')


def test_technical_areas(client):
    own = [900, -3500, 600, -3650, 300, -3500, 100, -3650]
    sid = client.post('/api/stadiums', json={'names': {'full': {'*': 'A07'}}, 'template': 3}).json()['id']
    try:
        saved = client.put(f'/api/stadiums/{sid}', json={'names': {'full': {'*': 'A07'}}, 'fields': {'technical_areas': own}})
        assert saved.status_code == 200 and saved.json()['saved']['technical_areas'] == own
        assert saved.json()['values']['technical_areas'] is None
        bad = client.put(f'/api/stadiums/{sid}', json={'names': {'full': {'*': 'A07'}}, 'fields': {'technical_areas': [1]}})
        assert bad.status_code == 400 and bad.json()['detail']['code'] == 'field_bad_value'
        back = client.put(f'/api/stadiums/{sid}', json={'names': {'full': {'*': 'A07'}}, 'fields': {}}).json()
        assert 'technical_areas' not in back['saved']
    finally:
        client.delete(f'/api/stadiums/{sid}')


def test_a_packages_copy_of_a_game_stadium(client, tmp_path):
    """Left out of the import, and the ones the project has already are listed and replaced by the game's."""
    import json
    import zipfile

    from f14api import main
    scene = {'data/sceneassets/stadium/stadium_3.rx3': b'S01 scene',
             'data/sceneassets/stadium/stadium_3_1_textures.rx3': b'S01 day'}
    loose = main.game.files()._loose  # noqa: SLF001 - the fake game has no scene of its stadium
    for path, data in scene.items():
        full = tmp_path / path.rsplit('/', 1)[1]
        full.write_bytes(data)
        loose[path] = str(full)
    manifest = {'format': 'fifa-patch-package', 'format_version': 1, 'source': {'game': 'fifa14', 'patch_name': 'Copies'},
                'teams': [{'source_id': 1043, 'names': {'full': 'T01 Copies'}, 'stadium_ids': [3], 'league_ids': [],
                           'raw': {'teams': [{'teamid': 1043}]}}],
                'stadiums': [{'source_id': 3, 'names': {'database': 'Test Ground'}, 'files': {p: f'game/{p}' for p in scene},
                              'raw': {'stadiums': [{'stadiumid': 3, 'capacity': 1}]}}]}
    package = tmp_path / 'p.zip'
    with zipfile.ZipFile(package, 'w') as z:
        z.writestr('package.json', json.dumps(manifest))
        for path, data in scene.items():
            z.writestr(f'game/{path}', data)

    def read():
        r = client.post('/api/share/inspect', content=package.read_bytes())
        assert r.status_code == 200, r.text
        return r.json()

    try:
        tree = read()
        node = tree['nodes']['stadium:3']
        assert node['game_has'] and not node['default'] and node['differs'] == ['data']
        assert client.post('/api/share/apply', json={'token': tree['token'], 'keys': ['team:1043', 'stadium:3']}).status_code == 200
        wait(lambda: main.jobs.view()['state'] != 'running')
        assert main.jobs.view()['state'] == 'done', main.jobs.view()
        items = client.get('/api/stadium-copies').json()['items']
        assert [(s['id'], s['name'], s['game_id'], s['game_name'], s['teams'], s['changed']) for s in items] == \
            [(node['new_id'], 'Test Ground', 3, 'Test Ground', 1, False)]
        # the same package again: ticked, until the user changes the stadium (here, where the substitutes sit)
        assert read()['nodes']['stadium:3']['default'] is True
        project = main.project()
        project.now = lambda: 4_000_000_000
        try:
            seats = [-700, -600, -500, -3983, 0, 500, 600, 700, -3983, 0]
            url = f"/api/stadiums/{node['new_id']}"
            own = client.get(url).json()
            saved = client.put(url, json={'names': own['saved_names'], 'fields': {**own['saved'], 'bench_seats': seats}})
            assert saved.status_code == 200, saved.text
            again = read()['nodes']['stadium:3']
            assert (again['reason'], again['changed'], again['default']) == ('updates', True, False)
        finally:
            del project.now
        out = client.post('/api/stadium-copies/replace', json={'ids': [node['new_id']]}).json()
        assert out['replaced'] == [node['new_id']] and out['teams'] == 1 and out['backup']
        assert client.get('/api/stadium-copies').json()['items'] == []
        assert client.get(f"/api/stadiums/{node['new_id']}").status_code == 404
        team = tree['nodes']['team:1043']['new_id']
        assert [s['id'] for s in client.get(f'/api/teams/{team}').json()['stadiums']] == [3]
        client.delete(f'/api/teams/{team}')
    finally:
        for path in scene:
            loose.pop(path, None)

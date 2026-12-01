"""Boots, gloves and balls through the API: create, files (checked), picture, who wears them, hide, delete and restore,
and the player's and team's choice saved with their fields."""
import base64
import io

import fakegame
from PIL import Image


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _png(color) -> str:
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), color).save(buf, 'PNG')
    return _b64(buf.getvalue())


def test_boot_crud_and_wearers(client):
    assert client.post('/api/equipment/boot', json={'name': ' '}).status_code == 400  # a name is required
    assert client.get('/api/equipment/shoe').status_code == 404
    listing = client.get('/api/equipment/boot').json()
    assert [(e['code'], e['is_new']) for e in listing['items']] == [(fakegame.GAME_BOOT, False)]
    r = client.post('/api/equipment/boot', json={'name': 'B01', 'credits': 'C01'})
    assert r.status_code == 200, r.text
    boot = r.json()
    code = boot['code']
    assert boot['is_new'] and not boot['complete'] and boot['needs'] == ['mesh', 'texture'] and code != fakegame.GAME_BOOT

    bad = client.post(f'/api/equipment/boot/{code}/files', json={'texture': _b64(b'not a file')})
    assert bad.status_code == 400 and bad.json()['detail']['code'] == 'equipment_not_pc'
    game_texture = fakegame.equipment_textures('boot', (0, 0, 200))
    r = client.post(f'/api/equipment/boot/{code}/files', json={'texture': _b64(game_texture)})
    assert r.status_code == 200 and r.json()['files'] == ['texture'] and not r.json()['complete']
    assert client.get(f'/api/equipment/boot/{code}/picture.png').headers['content-type'] == 'image/png'

    r = client.put(f'/api/players/{fakegame.STAR}', json={'fields': {'shoetypecode': code}})
    assert r.status_code == 200, r.text
    boot = client.get(f'/api/equipment/boot/{code}').json()
    assert [w['id'] for w in boot['wearers']] == [fakegame.STAR]

    assert client.put(f'/api/equipment/boot/{code}/hidden', json={'hidden': True}).json()['hidden']
    r = client.post('/api/bulk-delete', json={'kind': 'boot', 'ids': [code]})
    assert r.json()['deleted'] == [code]
    assert client.get(f'/api/equipment/boot/{code}').status_code == 404
    player = client.get(f'/api/players/{fakegame.STAR}').json()
    assert 'shoetypecode' not in player['saved']  # its wearer went back to the game's boot


def test_game_glove_edit_and_restore(client):
    glove = fakegame.GAME_GLOVE
    r = client.put(f'/api/equipment/glove/{glove}', json={'name': 'G01'})
    assert r.status_code == 200 and r.json()['edited'] and r.json()['listed'] and r.json()['name'] == 'G01'
    r = client.put(f'/api/equipment/glove/{glove}/picture', json={'data': _png((200, 0, 0))})
    assert r.json()['picture']
    keepers = client.get(f'/api/equipment/glove/{glove}').json()['wearers']
    assert {w['id'] for w in keepers} >= {fakegame.KEEPER}
    r = client.delete(f'/api/equipment/glove/{glove}')  # a game glove: restored
    assert r.status_code == 200 and not r.json()['edited'] and r.json()['name'] == ''
    new = client.post('/api/equipment/glove', json={'name': 'G02'}).json()
    assert not new['listed'] and new['needs'] == ['texture']  # a new glove: not in the game's own editor list
    assert client.delete(f"/api/equipment/glove/{new['code']}").json() == {'deleted': True}


def test_team_ball(client):
    ball = client.post('/api/equipment/ball', json={'name': 'L01'}).json()
    r = client.put(f'/api/teams/{fakegame.TEAM}', json={'fields': {'balltype': ball['code']}})
    assert r.status_code == 200, r.text
    assert [w['id'] for w in client.get(f"/api/equipment/ball/{ball['code']}").json()['wearers']] == [fakegame.TEAM]
    game_ball = client.get(f'/api/equipment/ball/{fakegame.GAME_BALL}').json()
    assert game_ball['wearer_count'] == 0
    client.delete(f"/api/equipment/ball/{ball['code']}")
    assert 'balltype' not in client.get(f'/api/teams/{fakegame.TEAM}').json()['saved']


def test_blank_and_copied_items(client):
    """New from scratch: just a name, out of the patch with a warning until it has its files; a copy of a game boot
    takes its files (complete at once); a board from scratch has no picture (warning)."""
    blank = client.post('/api/equipment/boot', json={'name': 'B02'}).json()
    # the fake game's boot mesh is not a real one: only its texture passes the checks (the clean game's all pass)
    copy = client.post('/api/equipment/boot', json={'name': 'B03', 'copy_of': fakegame.GAME_BOOT}).json()
    assert not blank['complete'] and blank['files'] == [] and copy['files'] == ['texture']
    assert client.post('/api/equipment/boot', json={'name': 'B04', 'copy_of': 254}).status_code == 404
    client.put(f"/api/equipment/boot/{copy['code']}", json={'name': 'B03', 'credits': 'C03'})
    again = client.post('/api/equipment/boot', json={'name': 'B05', 'copy_of': copy['code']}).json()
    assert again['files'] == ['texture'] and again['credits'] == 'C03' and again['name'] == 'B05'
    board = client.post('/api/adboards', json={'name': 'P01'}).json()
    issues = {(i['code'], i['id']): i for i in client.get('/api/issues').json()['issues']}
    assert issues[('equipment_without_files', blank['code'])]['name'] == 'B02'
    assert ('adboard_without_picture', board['id']) in issues
    for code in (blank['code'], copy['code'], again['code']):
        client.post('/api/bulk-delete', json={'kind': 'boot', 'ids': [code]})
    client.delete(f"/api/adboards/{board['id']}")


def test_generic_eyes(client):
    """The screen Eyes: the game's generic eyes and the project's (code 8 is the only one the database has left in a
    clean game: the fake game has only eyes GENERIC_EYES, so the others are free), a texture only."""
    listing = client.get('/api/equipment/eyes').json()
    assert [(e['code'], e['is_new']) for e in listing['items']] == [(fakegame.GENERIC_EYES, False)]
    # the project keeps any number (only the patch is limited: codes 1-8 but the game's, f14mod.patchlimits)
    assert listing['free'] > 1000 and listing['limit']['capacity'] == 7 and listing['limit']['over'] == []
    game_eyes = client.get(f'/api/equipment/eyes/{fakegame.GENERIC_EYES}').json()
    assert game_eyes['needs'] == ['texture'] and game_eyes['listed'] and game_eyes['game_name'] is None
    assert client.get(f'/api/equipment/eyes/{fakegame.GENERIC_EYES}/picture.png').headers['content-type'] == 'image/png'
    assert client.get(f'/api/equipment/eyes/{fakegame.GENERIC_EYES}/preview.png').status_code == 200
    assert client.get(f'/api/equipment/eyes/{fakegame.GENERIC_EYES}/preview.glb').status_code == 404  # no model

    eyes = client.post('/api/equipment/eyes', json={'name': 'O01', 'copy_of': fakegame.GENERIC_EYES}).json()
    code = eyes['code']
    assert eyes['is_new'] and eyes['complete'] and eyes['files'] == ['texture'] and code != fakegame.GENERIC_EYES
    assert client.post(f'/api/equipment/eyes/{code}/files', json={'mesh': _b64(b'x')}).status_code == 400
    texture = fakegame.kit_rx3((200, 30, 30))
    r = client.post(f'/api/equipment/eyes/{code}/files', json={'texture': _b64(texture)})
    assert r.status_code == 200, r.text

    # only a generic head wears them (STAR has a real face, KEEPER a generic head)
    for pid in (fakegame.STAR, fakegame.KEEPER):
        r = client.put(f'/api/players/{pid}', json={'fields': {'eyecolorcode': code}})
        assert r.status_code == 200, r.text
    assert [w['id'] for w in client.get(f'/api/equipment/eyes/{code}').json()['wearers']] == [fakegame.KEEPER]

    assert client.put(f'/api/equipment/eyes/{code}/hidden', json={'hidden': True}).json()['hidden']
    assert client.delete(f'/api/equipment/eyes/{code}').json() == {'deleted': True}
    assert 'eyecolorcode' not in client.get(f'/api/players/{fakegame.KEEPER}').json()['saved']
    for pid in (fakegame.STAR, fakegame.KEEPER):  # the game's players as they were (other tests use them)
        client.delete(f'/api/players/{pid}/edits')


def test_eyes_over_the_patch_limit(client):
    """More eyes than the patch holds: an error the build dialog can get past (the game's most used eyes for that
    build only); a real face filled with one of them counts as wearing it."""
    capacity = client.get('/api/equipment/eyes').json()['limit']['capacity']
    texture = _b64(fakegame.kit_rx3((200, 30, 30)))
    codes = []
    for n in range(capacity + 2):
        eyes = client.post('/api/equipment/eyes', json={'name': f'O{n + 1:02d}'}).json()
        client.post(f"/api/equipment/eyes/{eyes['code']}/files", json={'texture': texture})
        codes.append(eyes['code'])
    from f14api import main  # a face of a pack filled with the project's eyes (as an import leaves it)
    face = {'source': 'pack', 'pack': 'x', 'id': 1, 'fill': {'eyes': codes[-1]}}
    main.project().save('player', fakegame.STAR, None, {'face': face})
    listing = client.get('/api/equipment/eyes').json()
    assert listing['limit']['capacity'] == capacity and len(listing['limit']['over']) == 2
    assert codes[-1] not in listing['limit']['over']  # the most used goes in
    states = {e['code']: e['patch'] for e in listing['items'] if e['is_new']}
    assert sorted(states.values()).count('over') == 2 and states[codes[-1]] == 'in'
    assert [w['id'] for w in client.get(f'/api/equipment/eyes/{codes[-1]}').json()['wearers']] == [fakegame.STAR]

    issue = next(i for i in client.get('/api/issues').json()['issues'] if i['code'] == 'patch_limit_over')
    assert issue['severity'] == 'error' and issue['params']['action'] == 'eyes:substitute'
    assert issue['params']['over'] and issue['params']['capacity'] == capacity
    r = client.post('/api/patch/build', json={'actions': []})
    assert r.status_code == 409 and r.json()['detail']['code'] == 'patch_limit_over'
    # hiding two of them is enough: nothing over the limit
    for code in listing['limit']['over']:
        client.put(f'/api/equipment/eyes/{code}/hidden', json={'hidden': True})
    assert not [i for i in client.get('/api/issues').json()['issues'] if i['code'] == 'patch_limit_over']

    # deleting the filled face's eyes: the fill drops it (the face goes as its pack has it)
    client.delete(f'/api/equipment/eyes/{codes[-1]}')
    assert 'fill' not in main.project().fields('player', fakegame.STAR)['face']
    client.delete(f'/api/players/{fakegame.STAR}/edits')  # the game's player as he was (other tests use him)


def test_issues_with_a_generic_code_nobody_has(client):
    """A generic head whose eyes nobody has (a code typed in another tool): a warning, and the list still loads (its
    param `code` once clashed with the issue's own code: every issue was lost)."""
    from f14api import main
    main.project().save('player', fakegame.KEEPER, None, {'eyecolorcode': 500})
    r = client.get('/api/issues')
    assert r.status_code == 200, r.text
    found = [i for i in r.json()['issues'] if i['code'] == 'generic_eyes_missing']
    assert found and found[0]['params']['code'] == 500
    client.delete(f'/api/players/{fakegame.KEEPER}/edits')

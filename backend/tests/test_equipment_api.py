"""Boots, gloves and balls through the API: create, files (checked), picture, who wears them, hide, delete and restore,
and the player's and team's choice saved with their fields."""
import base64
import io

import fakegame
from PIL import Image, ImageFont


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _png(color) -> str:
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), color).save(buf, 'PNG')
    return _b64(buf.getvalue())


def test_boot_crud_and_wearers(client):
    assert client.post('/api/equipment/boot', json={'name': ' '}).status_code == 400  # a name is required
    assert client.get('/api/picker/equipment/shoe?size=100').status_code == 404
    listing = client.get('/api/picker/equipment/boot?size=100').json()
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
    listing = client.get('/api/picker/equipment/eyes?size=100').json()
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
    capacity = client.get('/api/picker/equipment/eyes?size=100').json()['limit']['capacity']
    texture = _b64(fakegame.kit_rx3((200, 30, 30)))
    codes = []
    for n in range(capacity + 2):
        eyes = client.post('/api/equipment/eyes', json={'name': f'O{n + 1:02d}'}).json()
        client.post(f"/api/equipment/eyes/{eyes['code']}/files", json={'texture': texture})
        codes.append(eyes['code'])
    from f14api import main  # a face of a pack filled with the project's eyes (as an import leaves it)
    face = {'source': 'pack', 'pack': 'x', 'id': 1, 'fill': {'eyes': codes[-1]}}
    main.project().save('player', fakegame.STAR, None, {'face': face})
    listing = client.get('/api/picker/equipment/eyes?size=100').json()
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
    for code in codes[:-1]:  # the project as it was (the look screen's tests list the generic eyes)
        client.delete(f'/api/equipment/eyes/{code}')


def test_issues_with_a_generic_code_nobody_has(client):
    """A generic head whose eyes nobody has (a code typed in another tool): a warning, and the list still loads (its
    param `code` once clashed with the issue's own code: every issue was lost)."""
    from f14api import main
    main.project().save('player', fakegame.KEEPER, None, {'eyecolorcode': 500})
    r = client.get('/api/issues')
    assert r.status_code == 200, r.text
    found = [i for i in r.json()['issues'] if i['code'] == 'generic_eyes_outside']  # 500: more than the field holds
    assert found and found[0]['params']['code'] == 500
    client.delete(f'/api/players/{fakegame.KEEPER}/edits')


def test_generic_hair(client):
    """The screen Hair: the game's generic hair and the project's (model, texture and the optional hair seen from
    afar); its picture is the generic head wearing it; codes 1-127 of the patch, any of the project's."""
    listing = client.get('/api/picker/equipment/hair?size=100').json()
    assert [(e['code'], e['is_new']) for e in listing['items']] == [(fakegame.GENERIC_HAIR, False)]
    assert listing['free'] > 1000 and listing['limit']['capacity'] == 126 and listing['limit']['rule'] == 'nearest'
    game_hair = client.get(f'/api/equipment/hair/{fakegame.GENERIC_HAIR}').json()
    assert game_hair['needs'] == ['mesh', 'texture'] and not game_hair['lod_missing']

    hair = client.post('/api/equipment/hair', json={'name': 'H01'}).json()
    code = hair['code']
    assert hair['is_new'] and not hair['complete'] and code != fakegame.GENERIC_HAIR
    mesh = fakegame.mesh_rx3('player_hair_kk_alphaA', normals=True)
    assert client.post(f'/api/equipment/hair/{code}/files', json={
        'mesh': _b64(fakegame.mesh_rx3('shoe', normals=True))}).json()['detail']['code'] == 'hair_mesh_not_hair'
    r = client.post(f'/api/equipment/hair/{code}/files', json={'mesh': _b64(mesh),
                                                              'texture': _b64(fakegame.hair_textures_rx3())})
    assert r.status_code == 200, r.text
    assert r.json()['complete'] and r.json()['lod_missing']  # no hair seen from afar: a warning only
    assert any(i['code'] == 'hair_without_lod' and i['id'] == code for i in client.get('/api/issues').json()['issues'])
    lod = fakegame.mesh_rx3('player_hair_kk_alphaA_lod', normals=True)
    done = client.post(f'/api/equipment/hair/{code}/files', json={'lod': _b64(lod)}).json()
    assert done['files'] == ['lod', 'mesh', 'texture'] and not done['lod_missing']
    assert client.get(f'/api/equipment/hair/{code}/picture.png').headers['content-type'] == 'image/png'
    assert client.post(f'/api/equipment/eyes/{fakegame.GENERIC_EYES}/files',
                       json={'lod': _b64(lod)}).status_code == 400  # only the hair has one

    # the look screen offers it, a generic head wears it
    assert code in client.get('/api/player-options').json()['codes']['hairtypecode']
    r = client.put(f'/api/players/{fakegame.KEEPER}', json={'fields': {'hairtypecode': code}})
    assert r.status_code == 200, r.text
    assert [w['id'] for w in client.get(f'/api/equipment/hair/{code}').json()['wearers']] == [fakegame.KEEPER]
    assert client.delete(f'/api/equipment/hair/{code}').json() == {'deleted': True}
    assert 'hairtypecode' not in client.get(f'/api/players/{fakegame.KEEPER}').json()['saved']
    client.delete(f'/api/players/{fakegame.KEEPER}/edits')  # the game's player as he was (other tests use him)


def test_number_fonts(client):
    """The screen Fonts, the numbers: the game's and the project's, a file per color code; worn by the teams' kits."""
    url, kit = '/api/equipment/numberfont', f'/api/teams/{fakegame.TEAM}/kits/0'
    listing = client.get('/api/picker/equipment/' + url.rsplit('/', 1)[-1] + '?size=100').json()
    assert [(e['code'], e['is_new']) for e in listing['items']] == [(1, False)]
    game_font = listing['items'][0]
    assert [(c['color'], c['rgb'], c['own'], c['in_game']) for c in game_font['colors']] == [
        (1, [250, 250, 250], False, True), (2, [10, 10, 10], False, True)]
    assert fakegame.TEAM in [w['id'] for w in game_font['wearers']] and game_font['colors'][0]['kits'] >= 1
    assert listing['limit']['rule'] == 'color' and not listing['limit']['over']

    font = client.post(url, json={'name': 'N01', 'credits': 'Someone'}).json()
    code = font['code']
    assert font['is_new'] and not font['complete'] and font['colors'] == [] and code != 1
    # refused: a file that is no number file, a color code the game does not have
    r = client.post(f'{url}/{code}/files', json={'colors': {0: _b64(b'garbage')}})
    assert r.status_code == 400 and r.json()['detail']['code'] == 'numberfont_invalid'
    red = fakegame.number_font_rx3((220, 10, 20))
    assert client.post(f'{url}/{code}/files', json={'colors': {20: _b64(red)}}).status_code == 400
    assert client.post(f'{url}/{code}/files', json={'texture': _b64(red)}).status_code == 400
    r = client.post(f'{url}/{code}/files', json={'colors': {4: _b64(red)}})
    assert r.status_code == 200, r.text
    assert r.json()['complete'] and [(c['color'], c['rgb'], c['own']) for c in r.json()['colors']] == [
        (4, [220, 10, 20], True)]
    for path in ('picture.png', 'sample.png?color=4'):
        assert client.get(f'{url}/{code}/{path}').headers['content-type'] == 'image/png'
    assert client.get(f'{url}/{code}/sample.png?color=5').status_code == 404

    # a kit may show it, in its own color; the font then says which teams do
    fonts = client.get('/api/kit-fonts').json()
    assert fonts['number'][str(code)] == [4] and fonts['inks'][str(code)] == {'4': [220, 10, 20]}
    assert fonts['number_names'] == {str(code): 'N01'}
    r = client.put(kit, json={'config': {'source': 'keep', 'print': {
        'number_font': code, 'number_color': 4, 'front_number': True}}})
    assert r.status_code == 200, r.text
    saved = client.get(f'{url}/{code}').json()
    assert [w['id'] for w in saved['wearers']] == [fakegame.TEAM] and saved['colors'][0]['kits'] == 1
    assert saved['patch'] == 'in' and saved['substitute'] is None
    assert client.put(f'{url}/{code}', json={'name': 'N02'}).json()['colors'][0]['own']  # renamed: the files stay

    # copies: of the project's (its files) and of the game's (every color of it)
    copy = client.post(url, json={'name': 'N03', 'copy_of': 1}).json()
    assert [(c['color'], c['own']) for c in copy['colors']] == [(1, True), (2, True)]
    assert client.post(url, json={'name': 'N04', 'copy_of': code}).json()['files'] == ['4']
    left = client.post(f'{url}/{copy["code"]}/files', json={'remove': ['1']}).json()
    assert left['files'] == ['2'] and left['complete']

    # a game's font: a file over one of its colors, and back
    edited = client.post(f'{url}/1/files', json={'colors': {2: _b64(red)}}).json()
    assert edited['edited'] and edited['colors'][1] == {'color': 2, 'rgb': [220, 10, 20], 'missing': [], 'own': True, 'in_game': True,
                                                        'kits': edited['colors'][1]['kits']}
    assert client.delete(f'{url}/1').status_code == 200
    assert client.get(f'{url}/1').json()['colors'][1]['rgb'] == [10, 10, 10]

    # deleted: the kit shows the team's own numbers again, the rest of the kit stays
    assert client.delete(f'{url}/{code}').json() == {'deleted': True}
    team = client.get(f'/api/teams/{fakegame.TEAM}').json()
    assert team['kits'][0]['config']['print'] == {'front_number': True}
    client.put(kit, json={'config': None})
    for item in client.get('/api/picker/equipment/' + url.rsplit('/', 1)[-1] + '?size=100').json()['items']:
        if item['is_new']:
            client.delete(f'{url}/{item["code"]}')


def test_name_fonts(client):
    """The screen Fonts, the names: one .ttf each."""
    url, kit = '/api/equipment/namefont', f'/api/teams/{fakegame.TEAM}/kits/0'
    assert [(e['code'], e['is_new'], e['colors']) for e in client.get('/api/picker/equipment/' + url.rsplit('/', 1)[-1] + '?size=100').json()['items']] == [(2, False, None)]
    code = client.post(url, json={'name': 'F01'}).json()['code']
    r = client.post(f'{url}/{code}/files', json={'font': _b64(b'garbage')})
    assert r.status_code == 400 and r.json()['detail']['code'] == 'namefont_invalid'
    ttf = ImageFont.load_default(16).font_bytes  # Pillow's own TrueType font
    r = client.post(f'{url}/{code}/files', json={'font': _b64(ttf)})
    assert r.status_code == 200, r.text
    assert r.json()['complete'] and r.json()['files'] == ['font']
    for path in ('picture.png', 'sample.png', 'sample.png?text=NAME'):
        assert client.get(f'{url}/{code}/{path}').headers['content-type'] == 'image/png'
    assert {'id': code, 'name': 'F01', 'is_new': True} in client.get('/api/kit-fonts').json()['name']
    assert client.put(kit, json={'config': {'source': 'keep', 'print': {'name_font': code}}}).status_code == 200
    assert [w['id'] for w in client.get(f'{url}/{code}').json()['wearers']] == [fakegame.TEAM]
    assert client.delete(f'{url}/{code}').json() == {'deleted': True}
    assert not (client.get(f'/api/teams/{fakegame.TEAM}').json()['kits'][0]['config'].get('print') or {})
    client.put(kit, json={'config': None})


def test_gear_has_no_limit_in_the_project(client):
    """Boots, gloves and balls: the list says how they fit in the patch, and more than that can be created; the most
    used go in and the build asks what to do with the others."""
    from f14api import main
    for kind, owner, oid, column in (('boot', 'player', fakegame.KEEPER, 'shoetypecode'),
                                     ('glove', 'player', fakegame.KEEPER, 'gkglovetypecode'),
                                     ('ball', 'team', fakegame.TEAM, 'balltype')):
        listing = client.get(f'/api/picker/equipment/{kind}?size=100').json()
        capacity = listing['limit']['capacity']
        assert listing['free'] > 1000 and listing['limit']['over'] == []
        p, files = main.project(), {'mesh': b'm', 'texture': b't'}
        before = {e['code'] for e in listing['items']}
        codes = [c for c in range(1, 600) if c not in before][:capacity]
        for code in codes:
            p.create(kind, code, fields={'name': f'A{code}'})
            p.set_equipment_files(kind, code, files)
        r = client.post(f'/api/equipment/{kind}', json={'name': 'Z01'})  # one more than the patch holds
        assert r.status_code == 200, r.text
        last = r.json()['code']
        assert last > max(codes)
        p.set_equipment_files(kind, last, files)
        url = f"/api/{owner}s/{oid}"
        r = client.put(url, json={'fields': {column: last}})
        assert r.status_code == 200, r.text
        listing = client.get(f'/api/picker/equipment/{kind}?size=100').json()
        assert listing['limit']['over'] == [codes[-1]]
        assert client.get(f'/api/equipment/{kind}/{last}').json()['patch'] == 'in'
        issue = next(i for i in client.get('/api/issues').json()['issues'] if i['code'] == 'patch_limit_over')
        assert issue['field'] == kind and issue['params']['action'] == f'{kind}:substitute'
        assert client.post('/api/patch/build', json={'actions': []}).json()['detail']['code'] == 'patch_limit_over'
        client.delete(f'{url}/edits')
        for code in (*codes, last):
            p.delete(kind, code)


def test_generic_beards(client):
    """The screen Beards: the game's beards and the ones packages brought (only imports add them: hundreds of skins
    each); its picture is the generic head with it; the player's Look offers the project's beards too."""
    from f14api import main
    listing = client.get('/api/picker/equipment/beard?size=100').json()
    assert [(e['code'], e['is_new']) for e in listing['items']] == [(5, False)]  # the fake game's beard 5
    assert listing['limit']['capacity'] == 14  # codes 1-15 of the patch, the game's 5 taken
    assert client.post('/api/equipment/beard', json={'name': 'B'}).json()['detail']['code'] == 'beard_import_only'
    p = main.project()
    con = p.connect()
    try:
        p.keep_generic(con, 'beard', 9, {'0_0_0_0_4': b'SKIN A', '0_0_1_0_4': b'SKIN B'}, 'mark')
        con.commit()
    finally:
        con.close()
    beard = client.get('/api/equipment/beard/9').json()
    assert beard['is_new'] and beard['complete'] and beard['skins'] == 2 and beard['files'] == []
    assert client.get('/api/equipment/beard/9/picture.png').headers['content-type'] == 'image/png'
    assert client.post('/api/equipment/beard/9/files', json={}).status_code == 400
    assert 9 in client.get('/api/player-options').json()['codes']['facialhairtypecode']
    assert client.put('/api/equipment/beard/9/hidden', json={'hidden': True}).json()['hidden']
    assert client.delete('/api/equipment/beard/9').json() == {'deleted': True}
    assert p.created('beard') == []

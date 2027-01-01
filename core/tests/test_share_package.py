"""A package of the extractor imported: every item a new entity, linked together, ids of the game left alone."""
import json
import os
import sqlite3
import zipfile

from f14mod import share
from f14mod.project import Project
from test_share import FakeDest


def _package(path) -> str:
    """A small package as the extractor writes it: country 54 (the game has it), league 7, team 1043 with players 9001
    (boot 30 of the package) and 9002, ball 2 (the game has it), player 9003 of another team (team 555, not exported)."""
    face = {'data/sceneassets/heads/head_9001_0.rx3': {'kind': 'head', 'file': 'game/h'},
            'data/sceneassets/heads/head_9001_bump.rx3': {'kind': 'bump', 'file': 'game/b'},
            'data/sceneassets/faces/face_9001_0_0_0_0_0_0_0_0_textures.rx3': {'kind': 'face', 'file': 'game/f'}}
    manifest = {
        'format': 'fifa-patch-package', 'format_version': 1, 'source': {'game': 'fifa14', 'patch_name': 'P01'},
        'nations': [{'source_id': 54, 'name': 'Brazil', 'names': {'full': 'Brazil', 'abbr3': 'BRA'},
                     'flag': {'image': 'nations/54/flag.png'}}],
        'leagues': [{'source_id': 7, 'names': {'database': 'L01 DB', 'full': 'L01'}, 'level': 1,
                     'country_nation_id': 54, 'team_ids': [1043, 1044], 'images': {}, 'adboards': [],
                     'raw': {'leagues': [{'leagueid': 7, 'level': 1}]}}],
        'teams': [{'source_id': 1043, 'names': {'full': 'T01', 'abbr3': 'T01'}, 'league_ids': [7],
                   'crest': {'image': 'teams/1043/crest.png'}, 'stadium_ids': [1], 'formation': {'base': 5},
                   'kits': [{'type': 0, 'jersey': 'teams/1043/kits/0/jersey.png', 'collar': 3,
                             'number_font': {'id': 77, 'color': 4}, 'front_number_placement': 1,
                             'print_positions': [[0.5, 0.5, 0.6, 0.6]] * 8}],
                   'roster': [{'player_id': 9001, 'jersey_number': 10, 'position': 25},
                              {'player_id': 9002, 'jersey_number': 1, 'position': 0}],
                   'raw': {'teams': [{'teamid': 1043, 'teamcolor1r': 1, 'teamcolor1g': 2, 'teamcolor1b': 3,
                                      'balltype': 2, 'rivalteam': 999, 'captainid': 9001, 'domesticprestige': 7}]}}],
        'players': [{'source_id': 9001, 'names': {'common': 'A01'}, 'nationality_id': 54,
                     'photo': {'image': 'players/9001/photo.png'}, 'face': {'files': face},
                     'teams': [{'team_id': 1043, 'jersey_number': 10, 'position': 25}],
                     'raw': {'players': [{'playerid': 9001, 'preferredposition1': 25, 'shoetypecode': 30,
                                          'height': 180, 'finishing': 90}]}},
                    {'source_id': 9002, 'names': {'common': 'A02'}, 'nationality_id': 54,
                     'teams': [{'team_id': 1043, 'jersey_number': 1, 'position': 0}],
                     'raw': {'players': [{'playerid': 9002, 'preferredposition1': 0}]}},
                    {'source_id': 9003, 'names': {'common': 'A03'}, 'nationality_id': 54,
                     'teams': [{'team_id': 555, 'jersey_number': 5, 'position': 28}],
                     'raw': {'players': [{'playerid': 9003, 'preferredposition1': 5}]}}],
        'boots': [{'source_id': 30, 'name': 'C30',
                   'files': {'data/sceneassets/shoe/shoe_30.rx3': 'game/s',
                             'data/sceneassets/shoe/shoe_30_0_textures.rx3': 'game/st'}}],
    }
    out = os.path.join(path, 'p.fifapkg.zip')
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('package.json', json.dumps(manifest))
        for name in ('nations/54/flag.png', 'teams/1043/crest.png', 'teams/1043/kits/0/jersey.png',
                     'players/9001/photo.png', 'game/h', 'game/b', 'game/f', 'game/s', 'game/st'):
            z.writestr(name, name.encode())
    return out


def test_package_kit_crest_drawn_by_the_game(tmp_path):
    """A kit with a `crest` picture: the game draws it. Null or left out (older packages): painted on the kit."""
    path = _package(tmp_path)
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(files['package.json'])
    kit = manifest['teams'][0]['kits'][0]
    manifest['teams'][0]['kits'] = [{**kit, 'crest': 'teams/1043/kits/0/crest.png'}, {**kit, 'type': 1, 'crest': None}]
    files.update({'package.json': json.dumps(manifest).encode(), 'teams/1043/kits/0/crest.png': b'kit crest'})
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)
    bundle = share.read(path)
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest)
    kits = dst.kits(131001)
    assert kits[0]['crest'] is True and 'crest' not in kits[1]
    assert dst.picture('team', 131001, 'kit0_crest')[0] == b'kit crest'
    assert dst.picture('team', 131001, 'kit1_crest') is None


def test_package_comes_in_as_new_entities_linked_together(tmp_path):
    bundle = share.read(_package(tmp_path))
    assert bundle.origin == 'package'
    tree = share.children(bundle)
    assert tree['country:54'] == ['league:7'] and tree['league:7'] == ['team:1043']
    assert set(tree['team:1043']) == {'player:9001', 'player:9002'} and tree['player:9001'] == ['boot:30']
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    assert ids['country:54']['default'] is False  # the game has it: whoever uses it keeps the game's
    assert ids['country:54']['game_has'] is True and 'game_has' not in ids['team:1043']
    assert ids['team:1043'] == {'id': 131001, 'reason': 'range', 'default': True}
    chosen = {k for k, v in ids.items() if v['default']}
    share.apply(dst, bundle, ids, chosen, dest)

    p1, p2, p3 = ids['player:9001']['id'], ids['player:9002']['id'], ids['player:9003']['id']
    assert (p1, p2, p3) == (300001, 300002, 300003)
    team = dst.fields('team', 131001)
    assert team['teamcolor1'] == [1, 2, 3] and team['balltype'] == 2 and team['captainid'] == p1
    assert team['rivalteam'] == 131001 and team['formation'] == 5 and team['domesticprestige'] == 7
    assert [(r['player'], r['jersey'], r['slot']) for r in dst.roster(131001)] == [(p1, 10, 25), (p2, 1, 0)]
    assert dst.team_stadium(131001) == 1  # the game's stadium 1
    assert dst.members(ids['league:7']['id']) == [131001]  # team 1044 is not in the package
    assert dst.fields('league', 400)['countryid'] == 54 and not dst.is_created('country', 54)
    kit = dst.kits(131001)[0]
    assert kit == {'source': 'upload', 'collar': 3, 'print': {'front_number': True, 'number_color': 4},
                   'positions': [[0.5, 0.5, 0.6, 0.6]] * 8}  # where the source kit puts its print
    assert dst.picture('team', 131001, 'kit0_jersey')[0] == b'teams/1043/kits/0/jersey.png'
    player = dst.fields('player', p1)
    assert player['nationality'] == 54 and player['name.common'] == 'A01' and player['finishing'] == 90
    assert player['shoetypecode'] == ids['boot:30']['id'] == 100  # 30 is outside the created range of the fake
    assert player['face'] == {'source': 'pack', 'pack': 'package', 'id': 9001}
    assert dst.player_files(p1) == {'head': b'game/h', 'bump': b'game/b', 'face': b'game/f'}
    assert dst.equipment_files('boot', 100) == {'mesh': b'game/s', 'texture': b'game/st'}
    assert dst.roster(555) is None and not dst.edited('team')  # team 555 is not the game's: no link written
    assert dst.names('team', 131001)['abbr3'] == {'*': 'T01'}


def test_a_country_the_game_has_with_no_id_left_is_not_an_error(tmp_path):
    bundle = share.read(_package(tmp_path))
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))

    class Full(FakeDest):
        def allocate(self, kind, reserved):
            return None if kind == 'country' else super().allocate(kind, reserved)
    ids = share.plan(bundle, Full(dst))
    # left out, the league keeps the game's country: no new id is needed for that
    assert ids['country:54'] == {'id': None, 'reason': None, 'default': False, 'game_has': True}


def test_a_team_without_its_own_formation_gets_the_one_of_its_starters():
    from f14mod import package
    formations = {3: [0, 3, 5, 7, 12, 14, 16, 23, 25, 27, 4], 9: [0, 3, 4, 5, 7, 10, 14, 18, 21, 25, 26]}
    starters = [{'player_id': 9000 + i, 'position': p} for i, p in enumerate([0, 3, 4, 5, 7, 10, 14, 18, 21, 25, 26])]
    bench = [{'player_id': 9100, 'position': 28}, {'player_id': 9101, 'position': 29}]
    assert package._formation_of(starters + bench, formations) == 9
    assert package._formation_of(starters[:10] + bench, formations) is None  # not 11 starters
    other = starters[:10] + [{'player_id': 9050, 'position': 2}]
    assert package._formation_of(other, formations) is None  # no formation of the game has these positions


def test_the_package_formation_wins_and_a_missing_one_comes_from_the_starters(tmp_path):
    path = _package(tmp_path)
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read('package.json'))
    team = manifest['teams'][0]
    assert share.read(path, {5: [0] * 11}).by_key()['team:1043']['fields']['formation'] == 5
    team['formation'] = None
    team['roster'] = [{'player_id': 9001 + i, 'position': p} for i, p in enumerate(range(0, 22, 2))]
    with zipfile.ZipFile(path) as z:
        others = {n: z.read(n) for n in z.namelist() if n != 'package.json'}
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('package.json', json.dumps(manifest))
        for name, data in others.items():
            z.writestr(name, data)
    formations = {12: list(range(20, -1, -2)), 13: list(range(11))}
    assert share.read(path, formations).by_key()['team:1043']['fields']['formation'] == 12
    assert 'formation' not in share.read(path).by_key()['team:1043']['fields']


def test_names_of_every_language_keep_the_ones_that_differ():
    """language_names of the package: the text most languages share goes to every language, the others their own."""
    from f14mod import package
    by_lang = {'full': {'eng_us': 'S01', 'fre_fr': 'S01', 'ita_it': 'S01', 'por_br': 'S01 BR', 'spa_es': ' '}}
    assert package._names({'full': 'S01'}, ('full',), by_lang) == {'full': {'*': 'S01', 'por_br': 'S01 BR'}}
    # the package language's text is not the most common one: still the most common goes to every language
    assert package._names({'full': 'S01 BR'}, ('full',), by_lang) == {'full': {'*': 'S01', 'por_br': 'S01 BR'}}
    # a tie keeps the package language's text
    tie = {'full': {'eng_us': 'S02', 'por_br': 'S02 BR'}}
    assert package._names({'full': 'S02 BR'}, ('full',), tie) == {'full': {'*': 'S02 BR', 'eng_us': 'S02'}}
    # a key without language names, and a package made before them: one text for every language
    assert package._names({'full': 'S03', 'abbr3': 'S03'}, ('full', 'abbr3'), {'full': {'eng_us': 'S03'}}) == \
        {'full': {'*': 'S03'}, 'abbr3': {'*': 'S03'}}
    assert package._names({'full': 'S04'}, ('full',)) == {'full': {'*': 'S04'}}


def test_a_package_with_names_of_every_language_imports_each_one(tmp_path):
    path = _package(tmp_path)

    def add(manifest, files):
        manifest['teams'][0]['language_names'] = {'full': {'eng_us': 'T01', 'ita_it': 'T01', 'por_br': 'T01 BR'}}
        manifest['stadiums'] = [{'source_id': 3, 'names': {'database': 'S01 DB', 'full': 'S01'},
                                 'language_names': {'full': {'eng_us': 'S01', 'ita_it': 'S01', 'por_br': 'S01 BR'}},
                                 'raw': {'stadiums': [{'stadiumid': 3}]}}]
    _rewrite(path, add)
    records = share.read(path).by_key()
    assert records['team:1043']['names']['full'] == {'*': 'T01', 'por_br': 'T01 BR'}
    assert records['team:1043']['names']['abbr3'] == {'*': 'T01'}
    assert records['stadium:3']['names'] == {'full': {'*': 'S01', 'por_br': 'S01 BR'}}


def test_a_package_stadium_brings_its_lights(tmp_path):
    path = _package(tmp_path)

    def add(manifest, files):
        names = ('stadium/stadium_3.rx3', 'fx/glares_3_1.lnx', 'fx/glares_3_1.rx3', 'volumefx/volumefx_3_1.rx3')
        given = {f'data/sceneassets/{n}': f'game/data/sceneassets/{n}' for n in names}
        files.update({z: b'S01' for z in given.values()}, **{'stadiums/3/lighting.json': b'{}', 'stadiums/3/technical_areas.json': b'{}'})
        manifest['stadiums'] = [{'source_id': 3, 'names': {'full': 'S01'}, 'files': given,
                                 'lighting': 'stadiums/3/lighting.json',
                                 'technical_areas': 'stadiums/3/technical_areas.json', 'raw': {'stadiums': [{'stadiumid': 3}]}}]
    _rewrite(path, add)
    scene = share.read(path).by_key()['stadium:3']['tables']['stadium_scene']
    assert [r['name'] for r in scene] == ['data/sceneassets/stadium/stadium_#.rx3', 'data/sceneassets/fx/glares_#_1.lnx',
                                          'data/sceneassets/fx/glares_#_1.rx3',
                                          'data/sceneassets/volumefx/volumefx_#_1.rx3', 'lighting.json',
                                          'technical_areas.json']



def test_a_package_stadium_brings_its_dressing(tmp_path):
    """The stadium's own dressing, else the one of its home team's league; the others stay out."""
    path = _package(tmp_path)

    def add(manifest, files, own):
        dressings = [{'tournament': 99, 'image': 'stadiums/1/dressings/99.png'},
                     {'tournament': 7, 'image': 'stadiums/1/dressings/7.png'}]
        if own:
            dressings.append({'tournament': None, 'image': 'stadiums/1/dressings/0.png'})
        files.update({d['image']: d['image'].encode() for d in dressings})
        manifest['stadiums'] = [{'source_id': 1, 'names': {'full': 'S01'}, 'home_team_id': None, 'team_ids': [1043],
                                 'dressings': dressings, 'raw': {'stadiums': [{'stadiumid': 1}]}}]
    for own, wanted in ((False, 'stadiums/1/dressings/7.png'), (True, 'stadiums/1/dressings/0.png')):
        _rewrite(path, lambda m, f, own=own: add(m, f, own))
        bundle = share.read(path)
        picture = bundle.by_key()['stadium:1']['pictures']['dressing']
        assert picture == wanted  # the package's file, read when it goes into the project


def _rewrite(path, change):
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read('package.json'))
        others = {n: z.read(n) for n in z.namelist() if n != 'package.json'}
    change(manifest, others)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('package.json', json.dumps(manifest))
        for name, data in others.items():
            z.writestr(name, data)


def _without_eyes_and_hair(manifest, files, generic=True):
    player = manifest['players'][0]  # 9001: head and face only
    player['raw']['players'][0].update(eyecolorcode=9, hairtypecode=17, haircolorcode=2)
    if generic:
        manifest['generic_parts'] = {'eyes': {'9': {'file': 'game/eyes9'}},
                                     'hair': {'17': {'files': {'hair': 'game/h17', 'hair_textures': 'game/t17',
                                                               'hairlod': 'game/l17'}}}}
        files.update({'game/eyes9': b'E9', 'game/h17': b'H17', 'game/t17': b'T17', 'game/l17': b'L17'})


def _imported(tmp_path, path, fill_missing, generic=None):
    bundle = share.read(path)
    dst = Project(os.path.join(tmp_path, f'dst{fill_missing}{bool(generic)}.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    chosen = {k for k, v in ids.items() if v['default']}
    share.apply(dst, bundle, ids, chosen, dest, fill_missing=fill_missing, generic=generic)
    pid = ids['player:9001']['id']
    return dst.player_files(pid), dst.fields('player', pid)['face']


def test_a_face_without_eyes_and_hair_is_completed_with_the_generic_parts_of_the_package(tmp_path):
    path = _package(tmp_path)
    _rewrite(path, _without_eyes_and_hair)
    files, face = _imported(tmp_path, path, True)
    # the package's generic parts became his own (the hair textures would be painted: these fake bytes cannot be)
    assert files == {'head': b'game/h', 'bump': b'game/b', 'face': b'game/f', 'eyes': b'E9', 'hair': b'H17', 'hair_textures': b'T17',
                     'hairlod': b'L17'}
    assert 'fill' not in face
    files, face = _imported(tmp_path, path, False)  # not wanted: as the package has it
    assert files == {'head': b'game/h', 'bump': b'game/b', 'face': b'game/f'} and 'fill' not in face


def test_without_generic_parts_in_the_package_the_game_ones_of_the_same_codes(tmp_path):
    path = _package(tmp_path)
    _rewrite(path, lambda m, f: _without_eyes_and_hair(m, f, generic=False))
    files, face = _imported(tmp_path, path, True, {'eyes': {1, 9}, 'hair': {5}})
    assert files == {'head': b'game/h', 'bump': b'game/b', 'face': b'game/f'}
    assert face['fill'] == {'eyes': 9}  # the game has eyes 9, not hair 17: that part stays missing


def _own_hair_but_not_from_afar(manifest, files, code=17, generic=True):
    player = manifest['players'][0]
    player['raw']['players'][0].update(eyecolorcode=0, hairtypecode=code, haircolorcode=2)
    player['face']['files'].update({
        'data/sceneassets/hair/hair_9001_0_0.rx3': {'kind': 'hair', 'file': 'game/oh'},
        'data/sceneassets/hair/hair_9001_0_textures.rx3': {'kind': 'hair', 'file': 'game/ot'}})
    files.update({'game/oh': b'OWN H', 'game/ot': b'OWN T'})
    if generic:
        manifest['generic_parts'] = {'eyes': {}, 'hair': {}, 'hairlod': {str(code): {'file': 'game/l17'}}}
        files['game/l17'] = b'L17'


def test_a_face_with_its_hair_but_not_the_one_from_afar_takes_only_the_generic_one_from_afar(tmp_path):
    path = _package(tmp_path)
    _rewrite(path, _own_hair_but_not_from_afar)
    files, face = _imported(tmp_path, path, True)
    assert files == {'head': b'game/h', 'bump': b'game/b', 'face': b'game/f', 'hair': b'OWN H', 'hair_textures': b'OWN T',
                     'hairlod': b'L17'}  # his own hair up close stays
    assert 'fill' not in face


def test_from_afar_without_the_package_part_the_game_one_of_the_same_code(tmp_path):
    path = _package(tmp_path)
    _rewrite(path, lambda m, f: _own_hair_but_not_from_afar(m, f, generic=False))
    files, face = _imported(tmp_path, path, True, {'eyes': set(), 'hair': set(), 'hairlod': {17}})
    assert 'hairlod' not in files and face['fill'] == {'hairlod': 17}


def test_a_bald_player_needs_no_hair(tmp_path):
    path = _package(tmp_path)
    _rewrite(path, lambda m, f: _without_eyes_and_hair(m, f) or m['players'][0]['raw']['players'][0].update(
        hairtypecode=0))
    files, face = _imported(tmp_path, path, True, {'eyes': set(), 'hair': {0}, 'hairlod': {0}})
    assert files == {'head': b'game/h', 'bump': b'game/b', 'face': b'game/f', 'eyes': b'E9'} and 'fill' not in face


def _with_formation(path, f) -> None:
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read('package.json'))
        others = {n: z.read(n) for n in z.namelist() if n != 'package.json'}
    manifest['teams'][0]['formation'] = f
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('package.json', json.dumps(manifest))
        for name, data in others.items():
            z.writestr(name, data)


def test_a_formation_the_game_has_is_found_by_its_positions_another_is_kept_whole(tmp_path):
    """A patch's generic formations are not the game's (its base 24 may be a 2-3-5): the positions decide."""
    game = {12: [0, 3, 4, 6, 7, 13, 14, 15, 23, 25, 27], 24: [0, 4, 5, 6, 10, 12, 14, 16, 18, 21, 25]}
    path = _package(tmp_path)
    positions = lambda codes: [{'code': c, 'x': 0.1 * i, 'y': 0.05 * i} for i, c in enumerate(codes)]
    _with_formation(path, {'name': '4-3-3 X', 'base': 24, 'positions': positions([0, 27, 25, 23, 15, 14, 13, 7, 6, 4, 3])})
    fields = share.read(path, game).by_key()['team:1043']['fields']
    assert fields['formation'] == 12 and 'formation_shape' not in fields  # the game's, in another order
    wm = [0, 3, 5, 7, 10, 12, 16, 18, 23, 25, 27]  # shares 6 positions with 12, 7 with 24
    row = {'formationname': 'WM', 'relativeformationid': 24, 'attackingrole_5': 2, 'defenders': 3.5,
           **{f'position{i}': c for i, c in enumerate(wm)}, 'offset1x': 0.33}
    _with_formation(path, {'name': 'WM', 'base': 24, 'shared': True, 'positions': positions(wm), 'row': row})
    fields = share.read(path, game).by_key()['team:1043']['fields']
    shape = fields['formation_shape']
    assert fields['formation'] == 24 and shape['base'] == 24 and shape['name'] == 'WM'  # the nearest one
    assert [shape['columns'][f'position{i}'] for i in range(11)] == wm
    assert shape['columns']['attackingrole_5'] == 2 and shape['columns']['defenders'] == 3.5
    assert shape['columns']['offset1x'] == 0.33 and shape['columns']['offset2x'] == 0.2  # the row, else the position
    # the game's positions with work rates or run arrows of its own: kept whole, on the game's formation
    row12 = {'formationname': '4-3-3 X', **{f'position{i}': c for i, c in enumerate(game[12])}, 'attackingrole_3': 0,
             'attackingdirection_5': 3}
    _with_formation(path, {'name': '4-3-3 X', 'positions': positions(game[12]), 'row': row12})
    fields = share.read(path, game).by_key()['team:1043']['fields']
    assert fields['formation'] == 12 and fields['formation_shape']['base'] == 12
    assert fields['formation_shape']['columns']['attackingrole_3'] == 0
    assert fields['formation_shape']['columns']['attackingdirection_5'] == 3
    _with_formation(path, {'name': 'Bad', 'positions': positions([3, 0, 5, 7, 10, 12, 16, 18, 23, 25, 27])})
    fields = share.read(path, game).by_key()['team:1043']['fields']
    assert fields['formation'] == 24 and 'formation_shape' not in fields  # no goalkeeper first: the nearest one


class _GameGenerics:
    """The game's generic eyes 1-7, hairs 1-122 and beards 0-7 (as the clean game; one skin of each beard): only
    names, no real pictures."""

    def __init__(self):
        self.paths = {f'data/sceneassets/heads/eyes_{c}_1_textures.rx3' for c in range(1, 8)}
        self.paths |= {f'data/sceneassets/faces/face_0_1_0_0_0_0_{c}_0_4_textures.rx3' for c in range(8)}
        for c in range(1, 123):
            self.paths |= {f'data/sceneassets/hair/hair_{c}_1_0.rx3', f'data/sceneassets/hair/hair_{c}_1_textures.rx3'}

    def list(self, prefix):
        return sorted(p for p in self.paths if p.startswith(prefix))

    def exists(self, path):
        return path in self.paths

    def read(self, path):
        return b'game ' + path.encode() if path in self.paths else None


def _patch_codes(eyes: bytes, hair: bytes):
    """Player 9002 with a generic head of codes a patch of the source added (eyes 8, hair 123), and their files."""
    def change(manifest, files):
        manifest['players'][1]['raw']['players'][0].update(headclasscode=1, headtypecode=5, eyecolorcode=8,
                                                           hairtypecode=123, haircolorcode=2)
        manifest['generic_parts'] = {'eyes': {'8': {'file': 'game/e8'}},
                                     'hair': {'123': {'files': {'hair': 'game/h123', 'hair_textures': 'game/t123'}}}}
        files.update({'game/e8': eyes, 'game/h123': hair, 'game/t123': hair + b' textures'})
    return change


def _import_into(dst, path, notes=None):
    bundle = share.read(path)
    dest = FakeDest(dst)
    ids = share.as_new(share.plan(bundle, dest), [k for k in share.plan(bundle, dest)])
    chosen = {k for k, v in ids.items() if v['default'] or k == 'player:9002'}
    share.apply(dst, bundle, ids, chosen, dest, game_files=_GameGenerics(), notes=notes)
    return dst.fields('player', ids['player:9002']['id'])


def test_generic_parts_a_patch_added_are_known_by_their_files_not_by_their_codes(tmp_path):
    from f14mod import genericparts
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = os.path.join(tmp_path, 'a')
    os.makedirs(first)
    path = _package(first)
    _rewrite(path, _patch_codes(b'EYES P01', b'HAIR P01'))
    player = _import_into(dst, path)
    # the game lacks eyes 8 and hair 123: they come into the project under their own codes
    assert (player['eyecolorcode'], player['hairtypecode']) == (8, 123)
    kept = dst.generic_files()
    assert kept == {'eyes': {8: {'eyes': b'EYES P01'}},
                    'hair': {123: {'hair': b'HAIR P01', 'hair_textures': b'HAIR P01 textures'}}}
    assert genericparts.game_paths(kept)['data/sceneassets/heads/eyes_8_1_textures.rx3'] == b'EYES P01'

    # the same files from another package: the same codes, nothing new kept
    again = os.path.join(tmp_path, 'b')
    os.makedirs(again)
    path = _package(again)
    _rewrite(path, _patch_codes(b'EYES P01', b'HAIR P01'))
    player = _import_into(dst, path)
    assert (player['eyecolorcode'], player['hairtypecode']) == (8, 123)
    assert set(dst.generic_files()['eyes']) == {8} and set(dst.generic_files()['hair']) == {123}

    # other files under the same codes (another patch): both take the next free code (the eyes too: the project
    # keeps any number of them, only the patch is limited, f14mod.patchlimits)
    other = os.path.join(tmp_path, 'c')
    os.makedirs(other)
    path = _package(other)
    _rewrite(path, _patch_codes(b'EYES P02', b'HAIR P02'))
    notes = []
    player = _import_into(dst, path, notes)
    assert player['hairtypecode'] == 124 and set(dst.generic_files()['hair']) == {123, 124}
    assert player['eyecolorcode'] == 9 and set(dst.generic_files()['eyes']) == {8, 9}
    assert ('eyes', 8, 9, 'new') in {(n['part'], n['from'], n['to'], n['how']) for n in notes}


def _patch_beard(skin: bytes):
    """Player 9002 with a generic head and beard 9, which a patch of the source added (two skins of it)."""
    def change(manifest, files):
        manifest['players'][1]['raw']['players'][0].update(headclasscode=1, headtypecode=5, facialhairtypecode=9)
        manifest['generic_parts'] = {'beard': {'9': {'files': {'0_0_0_0_4': 'game/b9a', '2_0_3_1_8': 'game/b9b'}}}}
        files.update({'game/b9a': skin, 'game/b9b': skin + b' 2'})
    return change


def test_a_beard_a_patch_added_comes_in_as_an_item_of_its_own(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = os.path.join(tmp_path, 'a')
    os.makedirs(first)
    path = _package(first)
    _rewrite(path, _patch_beard(b'BEARD P01'))
    player = _import_into(dst, path)
    assert player['facialhairtypecode'] == 9  # the game lacks beard 9: the project keeps it under its own code
    assert dst.created('beard') == [9]  # an item of the screen Beards
    assert dst.equipment_files('beard', 9) == {'0_0_0_0_4': b'BEARD P01', '2_0_3_1_8': b'BEARD P01 2'}
    # the same files again: the same beard; other files under the same code: the next free code
    again = os.path.join(tmp_path, 'b')
    os.makedirs(again)
    path = _package(again)
    _rewrite(path, _patch_beard(b'BEARD P01'))
    assert _import_into(dst, path)['facialhairtypecode'] == 9 and dst.created('beard') == [9]
    other = os.path.join(tmp_path, 'c')
    os.makedirs(other)
    path = _package(other)
    _rewrite(path, _patch_beard(b'BEARD P02'))
    assert _import_into(dst, path)['facialhairtypecode'] == 8 and dst.created('beard') == [8, 9]  # (the game has 0-7)


def _game_codes_change(eyes: bytes, hair: bytes | None = None):
    """Player 9002 with the game's eyes 3 and hair 20, the package bringing `eyes` as eyes 3 and `hair` as hair 20's
    model (None = the game's hair 20, model and texture)."""
    game = _GameGenerics()

    def change(manifest, files):
        _patch_codes(eyes, b'HAIR P01')(manifest, files)
        manifest['players'][1]['raw']['players'][0].update(eyecolorcode=3, hairtypecode=20)
        manifest['generic_parts'] = {'eyes': {'3': {'file': 'game/e8'}},
                                     'hair': {'20': {'files': {'hair': 'game/h20', 'hair_textures': 'game/t20'}}}}
        files.update({'game/h20': hair or game.read('data/sceneassets/hair/hair_20_1_0.rx3'),
                      'game/t20': game.read('data/sceneassets/hair/hair_20_1_textures.rx3')})
    return change


def test_a_generic_code_the_game_has_stays_the_games(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    path = _package(tmp_path)
    game_eyes = _GameGenerics().read('data/sceneassets/heads/eyes_3_1_textures.rx3')
    _rewrite(path, _game_codes_change(game_eyes))
    player = _import_into(dst, path)
    assert (player['eyecolorcode'], player['hairtypecode']) == (3, 20) and dst.generic_files() == {}


def test_eyes_a_patch_redrew_under_a_game_code_get_a_code_of_their_own(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    path = _package(tmp_path)
    _rewrite(path, _game_codes_change(b'EYES P01'))  # not the game's eyes 3
    player = _import_into(dst, path)
    assert (player['eyecolorcode'], player['hairtypecode']) == (8, 20)
    assert dst.generic_files() == {'eyes': {8: {'eyes': b'EYES P01'}}}
    assert dst.created('eyes') == [8]  # an item of the screen Eyes


def test_hair_a_patch_redrew_under_a_game_code_gets_a_code_of_its_own(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    path = _package(tmp_path)
    game_eyes = _GameGenerics().read('data/sceneassets/heads/eyes_3_1_textures.rx3')
    _rewrite(path, _game_codes_change(game_eyes, b'HAIR P20'))  # not the game's hair 20
    player = _import_into(dst, path)
    assert (player['eyecolorcode'], player['hairtypecode']) == (3, 123)
    assert dst.created('hair') == [123]  # an item of the screen Hair
    assert dst.equipment_files('hair', 123)['mesh'] == b'HAIR P20'


def test_eyes_and_hair_left_out_give_the_game_s(tmp_path):
    from f14mod import genericparts
    game = _GameGenerics()
    codes = {p: genericparts.game_codes(game, p) for p in genericparts.FIELD}
    path = _package(tmp_path)
    _rewrite(path, _patch_codes(b'EYES P01', b'HAIR P01'))
    bundle = share.read(path)
    for name, players in (('a', True), ('b', False)):
        dst = Project(os.path.join(tmp_path, f'{name}.sqlite'))
        dest, choices, defaults = FakeDest(dst), {}, {'eyes': 3}
        share.generic_preview(bundle, dst.generic_kept(), game, codes, parts=tuple(genericparts.FIELD), choices=choices,
                              defaults=defaults)
        assert sorted(choices) == ['part:eyes:8', 'part:hair:123']
        ids = share.as_new(share.plan(bundle, dest), list(share.plan(bundle, dest)))
        if players:  # the player comes in, his eyes and hair do not
            share.apply(dst, bundle, ids, {'player:9002'}, dest, game_files=game, choices=choices, defaults=defaults)
            player = dst.fields('player', ids['player:9002']['id'])
            assert player['eyecolorcode'] == 3 and player['hairtypecode'] in codes['hair']
            assert dst.generic_files() == {}
            # the project has them already: left out, he gets the game's all the same
            dst.create('eyes', 8, fields={'name': 'A08'})
            dst.set_equipment_files('eyes', 8, {'texture': b'EYES P01'})
            again = {}
            share.generic_preview(bundle, dst.generic_kept(), game, codes, choices=again, defaults=defaults)
            assert list(again) == ['part:eyes:8']
            share.apply(dst, bundle, ids, {'player:9002'}, dest, game_files=game, choices=again, defaults=defaults)
            assert dst.fields('player', ids['player:9002']['id'])['eyecolorcode'] == 3
        else:  # the eyes come in without him
            done = share.apply(dst, bundle, ids, {'part:eyes:8'}, dest, game_files=game, choices=choices, defaults=defaults)
            assert done == {'eyes': [8]} and dst.created('eyes') == [8] and dst.created('player') == []


def test_the_import_tree_says_what_happens_to_the_eyes(tmp_path):
    from f14mod import genericparts
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    game = _GameGenerics()
    codes = {p: genericparts.game_codes(game, p) for p in genericparts.FIELD}

    def preview(eyes):
        folder = os.path.join(tmp_path, eyes.decode()[:8].replace(' ', '_'))
        os.makedirs(folder, exist_ok=True)
        path = _package(folder)
        _rewrite(path, _game_codes_change(eyes))
        return list(share.generic_preview(share.read(path), dst.generic_kept(), game, codes).values())

    game_eyes = game.read('data/sceneassets/heads/eyes_3_1_textures.rx3')
    assert preview(game_eyes) == [[{'part': 'eyes', 'how': 'game', 'code': 3, 'to': 3, 'key': None, 'instead': None}]]
    got = preview(b'EYES P01')[0][0]
    assert got['instead'] in codes['eyes']  # the game's eyes he gets when they are left out
    assert (got['how'], got['code'], got['to'], got['key']) == ('new', 3, 8, 'part:eyes:8')
    assert dst.generic_files() == {}  # only a preview
    dst.create('eyes', 8, fields={'name': 'A08'})
    dst.set_equipment_files('eyes', 8, {'texture': b'EYES P01'})
    # the project has them already: they may still be left out
    assert preview(b'EYES P01') == [[{**got, 'how': 'same'}]]


def test_a_national_team_of_the_package_comes_marked_and_in_the_game_national_teams_league(tmp_path):
    """The source's league of national teams does not come in (the game has one); its team is the national team of
    its country (field national_of) and joins the game's league of national teams."""
    path = _package(tmp_path)

    def add(manifest, files):
        manifest['leagues'].append({'source_id': 78, 'names': {'full': 'L02'}, 'team_ids': [1050], 'images': {},
                                    'adboards': [], 'raw': {'leagues': [{'leagueid': 78}]}})
        manifest['teams'].append({'source_id': 1050, 'names': {'full': 'T02'}, 'league_ids': [78],
                                  'national_team_of': 54, 'raw': {'teams': [{'teamid': 1050}]}})
    _rewrite(path, add)
    bundle = share.read(path)
    assert 'league:78' not in bundle.by_key()
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))

    class WithNationalLeague(FakeDest):
        def in_game(self, kind, oid):
            return (kind, oid) == ('league', 78) or super().in_game(kind, oid)

        def league_members(self, lid):
            # read through a connection of its own, as the app's: during the import's write it would be locked out
            check = sqlite3.connect(self.p.path, timeout=0)
            try:
                check.execute('BEGIN IMMEDIATE')
                check.rollback()
            finally:
                check.close()
            return self.p.members(lid) or [383]
    dest = WithNationalLeague(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest)
    tid = ids['team:1050']['id']
    assert dst.fields('team', tid)['national_of'] == 54
    assert dst.members(78) == [383, tid]


def test_a_formation_picked_on_its_own_comes_in_as_a_formation_of_the_project(tmp_path):
    """The extractor's `formations` (rows picked on their own): each one a formation of the project, its drawing
    whole; a team with the same drawing points at it."""
    game = {12: [0, 3, 4, 6, 7, 13, 14, 15, 23, 25, 27], 24: [0, 4, 5, 6, 10, 12, 14, 16, 18, 21, 25]}
    positions = lambda codes: [{'code': c, 'x': 0.1 * i, 'y': 0.05 * i} for i, c in enumerate(codes)]
    wm = [0, 3, 5, 7, 10, 12, 16, 18, 23, 25, 27]
    row = {'formationname': 'WM', 'relativeformationid': 24, 'attackingrole_5': 2,
           **{f'position{i}': c for i, c in enumerate(wm)}}
    path = _package(tmp_path)
    _with_formation(path, {'name': 'WM', 'base': 24, 'shared': True, 'positions': positions(wm), 'row': row})
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read('package.json'))
        others = {n: z.read(n) for n in z.namelist() if n != 'package.json'}
    manifest['formations'] = [
        {'source_id': 60, 'name': 'WM', 'base': 24, 'shared': True, 'team_id': None, 'positions': positions(wm), 'row': row},
        {'source_id': 150, 'name': '4-3-3 X', 'base': 3, 'shared': False, 'team_id': 1043,
         'positions': positions(game[12]), 'row': {}},  # the game's drawing: it comes in too (it was asked for)
        {'source_id': 151, 'name': 'Bad', 'positions': positions([3, 0, 5, 7, 10, 12, 16, 18, 23, 25, 27])},
        {'source_id': 152, 'name': 'Short', 'positions': positions([0, 3])},
    ]
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('package.json', json.dumps(manifest))
        for name, data in others.items():
            z.writestr(name, data)
    bundle = share.read(path, game)
    records = bundle.by_key()
    assert 'formation:151' not in records and 'formation:152' not in records
    assert {'formation 151: a drawing the game cannot take', 'formation 152: no positions'} <= set(bundle.warnings)
    wm_rec = records['formation:60']
    assert wm_rec['created'] and wm_rec['fields']['name'] == 'WM' and wm_rec['fields']['base'] == 24
    assert wm_rec['fields']['columns']['attackingrole_5'] == 2
    assert records['formation:150']['fields']['base'] == 12  # the game's formation with these positions
    tree = share.children(bundle)
    assert tree['formation:60'] == [] and 'formation:60' in share.roots(bundle, tree)
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    assert ids['formation:60'] == {'id': 101, 'reason': 'range', 'default': True}  # the game's range: a new id
    assert ids['formation:150'] == {'id': 150, 'reason': None, 'default': True}  # free in the app's range: kept
    chosen = {k for k, v in ids.items() if v['default']}
    done = share.apply(dst, bundle, ids, chosen, dest)
    assert sorted(done['formation']) == [101, 150]
    assert dst.formation(101) == {'name': 'WM', 'base': 24, 'columns': wm_rec['fields']['columns']}
    assert dst.formation(150)['name'] == '4-3-3 X'
    assert dst.fields('team', 131001)['formation'] == 101  # the team's WM is the one that came in on its own
    assert sorted(dst.formations()) == [101, 150]
    # left out, the team's drawing still comes in with the team, as a formation of its own
    dst2 = Project(os.path.join(tmp_path, 'dst2.sqlite'))
    ids = share.plan(bundle, FakeDest(dst2))
    share.apply(dst2, bundle, ids, {k for k, v in ids.items() if v['default'] and not k.startswith('formation:')},
                FakeDest(dst2))
    assert list(dst2.formations().values()) == [{'name': 'WM', 'base': 24, 'columns': wm_rec['fields']['columns']}]


def test_looks_picked_on_their_own_come_in_as_items_of_their_screens(tmp_path):
    """The extractor's eyes, hair, beards and fonts picked on their own: each one an item of the screen Eyes, Hair,
    Beards or Fonts with its files, under its own code when the project has it free; one without its needed files
    is left out."""
    path = _package(tmp_path)

    def change(manifest, files):
        manifest['eyes'] = [{'source_id': 40, 'name': None,
                             'files': {'data/sceneassets/heads/eyes_40_1_textures.rx3': 'game/e40'}}]
        manifest['hair'] = [{'source_id': 401, 'files': {'data/sceneassets/hair/hair_401_1_0.rx3': 'game/h401',
                                                          'data/sceneassets/hair/hair_401_1_textures.rx3': 'game/t401',
                                                          'data/sceneassets/hairlod/hairlod_401_1_0.rx3': 'game/l401'}},
                            {'source_id': 402, 'files': {'data/sceneassets/hair/hair_402_1_0.rx3': 'game/h401'}}]
        manifest['beards'] = [{'source_id': 41, 'files': {
            'data/sceneassets/faces/face_0_1_0_0_0_0_41_0_4_textures.rx3': 'game/b41a',
            'data/sceneassets/faces/face_0_1_0_2_0_3_41_1_8_textures.rx3': 'game/b41b'}}]
        manifest['number_fonts'] = [{'source_id': 90, 'files': {
            'data/sceneassets/kitnumbers/kitnumbers_90_1.rx3': 'game/n90a',
            'data/sceneassets/kitnumbers/kitnumbers_90_7.rx3': 'game/n90b'}}]
        manifest['name_fonts'] = [{'source_id': 91, 'name': 'Club Sans',
                                   'files': {'data/sceneassets/jerseyfonts/font_91.ttf': 'game/f91'}}]
        files.update({'game/e40': b'E40', 'game/h401': b'H401', 'game/t401': b'T401', 'game/l401': b'L401',
                      'game/b41a': b'B41A', 'game/b41b': b'B41B', 'game/n90a': b'N1', 'game/n90b': b'N7',
                      'game/f91': b'F91'})
    _rewrite(path, change)
    bundle = share.read(path)
    records = bundle.by_key()
    assert 'hair:402' not in records and 'hair 402: files missing' in bundle.warnings  # no texture
    tree = share.children(bundle)
    roots = share.roots(bundle, tree)
    assert {'eyes:40', 'hair:401', 'beard:41', 'numberfont:90', 'namefont:91'} <= set(roots)
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    chosen = {k for k, v in ids.items() if v['default']}
    share.apply(dst, bundle, ids, chosen, dest)
    eyes, hair, beard = ids['eyes:40']['id'], ids['hair:401']['id'], ids['beard:41']['id']
    number, name = ids['numberfont:90']['id'], ids['namefont:91']['id']
    assert dst.equipment_files('eyes', eyes) == {'texture': b'E40'}
    assert dst.equipment_files('hair', hair) == {'mesh': b'H401', 'texture': b'T401', 'lod': b'L401'}
    assert dst.equipment_files('beard', beard) == {'0_0_0_0_4': b'B41A', '2_0_3_1_8': b'B41B'}
    assert dst.equipment_files('numberfont', number) == {'1': b'N1', '7': b'N7'}
    assert dst.equipment_files('namefont', name) == {'font': b'F91'}
    assert dst.fields('namefont', name)['name'] == 'Club Sans' and dst.fields('eyes', eyes)['name'] == '40'


def test_values_the_source_patch_never_filled_in_stay_marked_until_corrected(tmp_path):
    def mark(manifest, files):
        for p in manifest['players'][:2]:
            p['raw']['players'][0]['birthdate'] = 148733
            p.update(birthdate='1990-01-01', birthdate_suspect=True, nationality_suspect=True)
    path = _package(tmp_path)
    _rewrite(path, mark)
    bundle = share.read(path)
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest)
    p1, p2, p3 = (ids[f'player:{n}']['id'] for n in (9001, 9002, 9003))
    assert dst.suspects(p1) == dst.suspects(p2) == {'birthdate', 'nationality'} and dst.suspects(p3) == set()
    values = dst.fields('player', p1)
    assert values['birthdate'] == '1990-01-01'
    # a save without touching them keeps the marks (the screen leaves out a date that is the blank player's)
    dst.save('player', p1, fields={n: v for n, v in values.items() if n != 'birthdate'})
    assert dst.suspects(p1) == {'birthdate', 'nationality'}
    dst.save('player', p1, fields={**values, 'nationality': 45})
    assert dst.suspects(p1) == {'birthdate'}
    dst.save('player', p1, fields={**values, 'birthdate': '1940-10-23', 'nationality': 54})
    assert dst.suspects(p1) == set()  # corrected, even back to the same country
    # a project's own zip takes the marks along, and the player deleted leaves none
    writer = share.Writer()
    writer.add(dst, 'player', p2)
    own = os.path.join(tmp_path, 'own.zip')
    writer.write(own)
    other = Project(os.path.join(tmp_path, 'other.sqlite'))
    there = FakeDest(other)
    bundle = share.read(own)
    ids = share.plan(bundle, there)
    share.apply(other, bundle, ids, set(ids), there)
    assert other.suspects(ids[f'player:{p2}']['id']) == {'birthdate', 'nationality'}
    dst.delete('player', p2)
    assert dst.suspects(p2) == set()

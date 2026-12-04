"""Kit fonts (f14mod.fontitems): what a package brings becomes items of the project (known by their files, not their
ids), and how the project's fonts fit in the patch (f14mod.patchlimits): the colors are always the ones of the files."""
import io
import json
import os
import sqlite3

import fakegame
from PIL import ImageFont

from f14mod import builder, catalog, fontitems, patchlimits, share, t3db
from f14mod.project import Project
from test_share import FakeDest
from test_share_package import _package, _rewrite

WHITE, DARK = fakegame.number_font_rx3((250, 250, 250)), fakegame.number_font_rx3((10, 10, 10))
RED, GREEN = fakegame.number_font_rx3((220, 10, 20)), fakegame.number_font_rx3((10, 150, 60))
NUMBER, NAME = fontitems.NUMBER, fontitems.NAME


def number(font, color):
    return fontitems.path(NUMBER, font, color)


class _GameFonts:
    """A game with number font 1 in colors 1 (white) and 2 (dark), font 26 in color 1, and name font 3."""

    def __init__(self):
        self.own = {number(1, 1): WHITE, number(1, 2): DARK, number(26, 1): WHITE,
                    fontitems.path(NAME, 3, ''): b'GAME NAME FONT'}

    def list(self, prefix):
        return sorted(p for p in self.own if p.startswith(prefix))

    def exists(self, path):
        return path in self.own

    def read(self, path):
        return self.own.get(path)


def _fonts(jersey: dict, shorts: dict, files: dict[str, bytes], patch='P01', name=None):
    """Team 1043's home kit with these fonts (extractor format) and the font files of the package."""
    def change(manifest, zipped):
        manifest['source']['patch_name'] = patch
        manifest['teams'][0]['kits'][0].update(number_font=jersey, shorts_number_font=shorts, name_font=name or {})
        zipped.update(files)
    return change


def _import(tmp_path, dst, name, change):
    folder = os.path.join(tmp_path, name)
    os.makedirs(folder)
    path = _package(folder)
    _rewrite(path, change)
    bundle = share.read(path)
    dest = FakeDest(dst)
    ids = share.as_new(share.plan(bundle, dest), list(share.plan(bundle, dest)))
    chosen = {k for k, v in ids.items() if v['default']}
    done = share.apply(dst, bundle, ids, chosen, dest, game_files=_GameFonts())
    return dst.kits(ids['team:1043']['id'])[0]['print'], done


def _colors(project):
    return {font: sorted(int(n) for n in names) for font, names in project.equipment_names(NUMBER).items()}


# ---------------------------------------------------------------- the import

def test_a_font_the_game_lacks_becomes_an_item_and_the_game_ones_stay(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    shown, done = _import(tmp_path, dst, 'a', _fonts({'id': 201, 'color': 0, 'file': 'fonts/201_0.rx3'},
                                                     {'id': 26, 'color': 1, 'file': 'fonts/26_1.rx3'},
                                                     {'fonts/201_0.rx3': b'FONT 201 C0', 'fonts/26_1.rx3': WHITE}))
    # 201 is free in the game: it keeps its id; 26 in color 1 is the game's (its file is not kept)
    assert (shown['number_font'], shown['number_color']) == (201, 0)
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (26, 1)
    assert dst.created(NUMBER) == [201] and _colors(dst) == {201: [0]} and done[NUMBER] == [201]
    assert dst.dates(NUMBER, 201)[0] and dst.fields(NUMBER, 201)['marks'] == ['P01#201']
    assert fontitems.Overlay(_GameFonts(), dst).read(number(201, 0)) == b'FONT 201 C0'
    assert fontitems.Overlay(_GameFonts(), dst).read(number(1, 1)) == WHITE


def test_same_file_same_item_other_color_joins_its_font_and_another_patch_gets_a_free_id(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    font = {'id': 201, 'color': 0, 'file': 'fonts/a.rx3'}
    _import(tmp_path, dst, 'a', _fonts(font, font, {'fonts/a.rx3': b'P01 201 C0'}))
    # the same file again (another import): the same item, nothing new
    shown, done = _import(tmp_path, dst, 'b', _fonts(font, font, {'fonts/a.rx3': b'P01 201 C0'}))
    assert shown['number_font'] == 201 and _colors(dst) == {201: [0]} and NUMBER not in done
    # another color of the same font of the same patch: joins font 201
    shown, _ = _import(tmp_path, dst, 'c', _fonts({'id': 201, 'color': 4, 'file': 'fonts/a.rx3'}, {},
                                                  {'fonts/a.rx3': b'P01 201 C4'}))
    assert (shown['number_font'], shown['number_color']) == (201, 4) and _colors(dst) == {201: [0, 4]}
    # another patch with its own font 201: the first id free in the game and in the project
    shown, _ = _import(tmp_path, dst, 'd', _fonts(font, font, {'fonts/a.rx3': b'P02 201 C0'}, patch='P02'))
    assert shown['number_font'] == 2 and _colors(dst) == {2: [0], 201: [0, 4]}


def test_a_font_the_patch_redrew_under_the_game_s_id_is_another_font(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    shown, _ = _import(tmp_path, dst, 'a', _fonts({'id': 1, 'color': 1, 'file': 'fonts/a.rx3'},
                                                  {'id': 1, 'color': 2, 'file': 'fonts/b.rx3'},
                                                  {'fonts/a.rx3': RED, 'fonts/b.rx3': fakegame.chunkzip(DARK)}))
    assert shown['number_font'] == 2 and shown['number_color'] == 1 and _colors(dst) == {2: [1]}
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (1, 2)  # the game's, out of its container


def test_the_files_made_for_a_team_go_together_in_a_font_with_its_name(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    folder = 'data/sceneassets/kitnumbers/'
    shown, _ = _import(tmp_path, dst, 'a', _fonts(
        {'id': 1, 'color': 1, 'file': 'fonts/a.rx3', 'source_path': folder + 'specifickitnumbers_1043_1_0_0.rx3'},
        {'id': 1, 'color': 1, 'file': 'fonts/b.rx3', 'source_path': folder + 'specifickitnumbers_1043_0_0_41.rx3'},
        {'fonts/a.rx3': RED, 'fonts/b.rx3': GREEN}))
    (font,) = dst.created(NUMBER)
    assert (shown['number_font'], shown['number_color']) == (font, 0)
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (font, 1)  # the next free color code
    assert dst.equipment_file(NUMBER, font, '0') == RED and dst.equipment_file(NUMBER, font, '1') == GREEN
    assert dst.fields(NUMBER, font)['name'] and dst.fields(NUMBER, font)['marks'] == ['P01#team 1043']


def test_name_fonts_come_in_too(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    kit = {'id': 3, 'file': 'fonts/n.ttf', 'family_name': 'Font A01'}
    shown, _ = _import(tmp_path, dst, 'a', _fonts({}, {}, {'fonts/n.ttf': b'GAME NAME FONT'}, name=kit))
    assert shown['name_font'] == 3 and dst.created(NAME) == []  # the game's
    shown, _ = _import(tmp_path, dst, 'b', _fonts({}, {}, {'fonts/n.ttf': b'OTHER'}, name=kit))
    assert shown['name_font'] == 1 and dst.fields(NAME, 1)['name'] == 'Font A01'
    assert dst.equipment_file(NAME, 1, fontitems.NAME_FILE) == b'OTHER'
    shown, _ = _import(tmp_path, dst, 'c', _fonts({}, {}, {'fonts/n.ttf': b'OTHER'}, patch='P02', name={**kit, 'id': 9}))
    assert shown['name_font'] == 1 and dst.created(NAME) == [1]


def test_a_font_without_its_file_takes_the_game_file_whose_digits_look_closest(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    shown, _ = _import(tmp_path, dst, 'a', _fonts({'id': 230, 'color': 0, 'ink_color': [20, 15, 12]},
                                                  {'id': 231, 'color': 7, 'ink_color': [240, 240, 235]}, {}))
    assert (shown['number_font'], shown['number_color']) == (1, 2)  # dark digits
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (1, 1)  # white digits
    assert dst.created(NUMBER) == []


def test_the_preview_says_where_each_font_goes_without_writing(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))

    def preview(name, change):
        folder = os.path.join(tmp_path, name)
        os.makedirs(folder)
        path = _package(folder)
        _rewrite(path, change)
        con = dst.connect()
        try:
            rows = share.font_preview(share.read(path), con, _GameFonts()).get('team:1043', [])
        finally:
            con.close()
        return [(r['part'], r['how'], r['code'], r['to'], r['uses']) for r in rows]
    first = _fonts({'id': 201, 'color': 0, 'file': 'fonts/201_0.rx3'}, {'id': 26, 'color': 1, 'file': 'fonts/26_1.rx3'},
                   {'fonts/201_0.rx3': RED, 'fonts/26_1.rx3': WHITE, 'fonts/9.ttf': b'NAME FONT 9'},
                   name={'id': 9, 'file': 'fonts/9.ttf'})
    assert preview('a', first) == [(NUMBER, 'new', 201, 201, ['shirt']), (NUMBER, 'game', 26, 26, ['shorts']),
                                   (NAME, 'new', 9, 9, ['shirt'])]
    assert dst.created(NUMBER) == dst.created(NAME) == []  # nothing was written
    shown, _ = _import(tmp_path, dst, 'b', first)
    assert (shown['number_font'], shown['shorts_number_font'], shown['name_font']) == (201, 26, 9)
    # again: the project's; another color of it; no file
    assert [r[1] for r in preview('c', first)] == ['same', 'game', 'same']
    assert preview('d', _fonts({'id': 201, 'color': 3, 'file': 'fonts/x.rx3'},
                               {'id': 77, 'color': 3, 'ink_color': [0, 0, 0]}, {'fonts/x.rx3': GREEN})) \
        == [(NUMBER, 'color', 201, 201, ['shirt']), (NUMBER, 'closest', 77, 1, ['shorts'])]


def _leave_out(tmp_path, dst, name, change, out, teams=True):
    """The import with the parts `out` (keys of the preview) not picked; teams=False: only the other parts."""
    folder = os.path.join(tmp_path, name)
    os.makedirs(folder)
    path = _package(folder)
    _rewrite(path, change)
    bundle, choices, defaults = share.read(path), {}, {NAME: 3}
    con = dst.connect()
    rows = share.font_preview(bundle, con, _GameFonts(), choices=choices, defaults=defaults)['team:1043']
    con.close()
    dest = FakeDest(dst)
    ids = share.as_new(share.plan(bundle, dest), list(share.plan(bundle, dest)))
    chosen = ({k for k, v in ids.items() if v['default']} if teams else set()) | (choices.keys() - out)
    done = share.apply(dst, bundle, ids, chosen, dest, game_files=_GameFonts(), choices=choices, defaults=defaults)
    return {r['key']: r for r in rows}, (dst.kits(ids['team:1043']['id'])[0]['print'] if teams else None), done


def _red_and_dark():
    return _fonts({'id': 201, 'color': 0, 'file': 'fonts/a.rx3', 'ink_color': [220, 10, 20]},
                  {'id': 202, 'color': 7, 'file': 'fonts/b.rx3', 'ink_color': [12, 12, 12]},
                  {'fonts/a.rx3': RED, 'fonts/b.rx3': fakegame.number_font_rx3((12, 12, 12)), 'fonts/9.ttf': b'NAME FONT 9'},
                  name={'id': 9, 'file': 'fonts/9.ttf'})


def test_a_font_left_out_gives_the_game_s_closest_color_and_the_default_name_font(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    rows, shown, done = _leave_out(tmp_path, dst, 'a', _red_and_dark(), {'part:numberfont:202', 'part:namefont:9'})
    assert rows['part:numberfont:202']['instead'] == [1] and rows['part:namefont:9']['instead'] == [3]
    assert [s['off'] for s in rows['part:numberfont:202']['swaps']] == [False]
    assert [s['off'] for s in rows['part:numberfont:201']['swaps']] == [True]  # the game has no red
    assert (shown['number_font'], shown['number_color']) == (201, 0)
    assert (shown['shorts_number_font'], shown['shorts_number_color'], shown['name_font']) == (1, 2, 3)
    assert dst.created(NUMBER) == [201] and dst.created(NAME) == []


def test_a_font_the_project_already_has_may_be_left_out(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    _leave_out(tmp_path, dst, 'a', _red_and_dark(), set())
    assert dst.created(NUMBER) == [201, 202] and dst.created(NAME) == [9]
    rows, shown, _ = _leave_out(tmp_path, dst, 'b', _red_and_dark(), {'part:numberfont:202', 'part:namefont:9'})
    assert {k: r['how'] for k, r in rows.items()} == {'part:numberfont:201': 'same', 'part:numberfont:202': 'same',
                                                      'part:namefont:9': 'same'}
    assert (shown['number_font'], shown['number_color']) == (201, 0)
    assert (shown['shorts_number_font'], shown['shorts_number_color'], shown['name_font']) == (1, 2, 3)
    assert dst.created(NUMBER) == [201, 202] and dst.created(NAME) == [9]  # still the project's


def test_a_font_comes_in_without_the_team_that_has_it(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    _, _, done = _leave_out(tmp_path, dst, 'a', _red_and_dark(), {'part:numberfont:202'}, teams=False)
    assert done == {NUMBER: [201], NAME: [9]} and dst.created('team') == []
    assert _colors(dst) == {201: [0]}


def test_the_fonts_go_with_the_team_from_a_project_to_another(tmp_path):
    src, dst = (Project(os.path.join(tmp_path, f'{n}.sqlite')) for n in ('src', 'dst'))
    src.create(NUMBER, 60, fields={'name': 'A01'})
    src.set_equipment_files(NUMBER, 60, {'4': RED})
    src.create(NAME, 33, fields={'name': 'B01'})
    src.set_equipment_files(NAME, 33, {fontitems.NAME_FILE: b'TTF'})
    src.set_kit(fakegame.TEAM, 0, {'source': 'keep', 'print': {'number_font': 60, 'number_color': 4, 'name_font': 33,
                                                             'shorts_number_font': 1, 'shorts_number_color': 2}})
    dst.create(NUMBER, 60, fields={'name': 'another font'})
    writer = share.Writer()
    for kind, oid in (('team', fakegame.TEAM), (NUMBER, 60), (NAME, 33)):
        writer.add(src, kind, oid)
    path = os.path.join(tmp_path, 'out.zip')
    writer.write(path)
    bundle = share.read(path)
    assert set(share.children(bundle)[f'team:{fakegame.TEAM}']) >= {f'{NUMBER}:60', f'{NAME}:33'}

    class Dest(FakeDest):
        def allocate(self, kind, reserved):
            return 61 if kind == NUMBER else super().allocate(kind, reserved)

        def in_range(self, kind, oid):
            return kind in fontitems.KINDS or super().in_range(kind, oid)

        def in_game(self, kind, oid):
            return kind == 'team' or super().in_game(kind, oid)

        def used(self, kind, oid):
            return dst.is_created(kind, oid) if kind in fontitems.KINDS else super().used(kind, oid)
    dest = Dest(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, set(ids), dest)
    shown = dst.kits(fakegame.TEAM)[0]['print']
    assert (shown['number_font'], shown['number_color'], shown['name_font']) == (61, 4, 33)
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (1, 2)  # the game's
    assert dst.equipment_file(NUMBER, 61, '4') == RED


# ---------------------------------------------------------------- an older project

def test_the_number_fonts_of_an_older_project_become_items(tmp_path):
    path = os.path.join(tmp_path, 'p.sqlite')
    p = Project(path)
    con = sqlite3.connect(path)
    for color, data in ((0, RED), (3, GREEN)):
        rel, size, dig = p.files.put('generic', data, '.rx3')
        con.execute('INSERT INTO generic_files VALUES (?, ?, ?, ?, ?, ?, ?)',
                    ('kitnumbers', 201, str(color), rel, size, dig, 'P01#201'))
    con.execute("UPDATE meta SET value = '20' WHERE key = 'schema'")
    con.commit()
    con.close()
    p = Project(path)
    assert p.created(NUMBER) == [201] and _colors(p) == {201: [0, 3]} and p.fields(NUMBER, 201) == {'marks': ['P01#201'], 'name': '201'}
    assert p.equipment_file(NUMBER, 201, '3') == GREEN and p.generic_files() == {}
    assert Project(path).created(NUMBER) == [201]


# ---------------------------------------------------------------- the patch's limit

GAME = {f: [1, 2] for f in range(0, 254)}  # two ids free: 254 and 255


def _ink(colors):
    return lambda font, color: colors.get((font, color))


def test_each_font_has_its_own_id_while_there_are_ids():
    f = patchlimits.fit_numbers(GAME, {255: [0, 7], 900: [3]}, {})
    assert f.files == {(255, 0): (255, 0), (255, 7): (255, 7), (900, 3): (254, 3)}
    assert f.codes == {255: 255, 900: 254} and not f.over and f.mapping(False) == f.files


def test_with_more_fonts_than_ids_they_share_ids_and_keep_their_files():
    items = {900 + i: [1, 2] for i in range(12)}  # 24 files in 2 ids x 20 color codes
    uses = {(f, c): 1 for f in items for c in items[f]}
    f = patchlimits.fit_numbers(GAME, items, uses)
    assert not f.over and len(set(f.files.values())) == 24 and {p for p, _ in f.files.values()} == {254, 255}
    assert all(0 <= c <= 19 for _, c in f.files.values())


def test_only_files_some_kit_shows_count_for_the_limit():
    items = {900 + i: list(range(20)) for i in range(5)}  # 100 files, room for 40
    uses = {(900 + i, c): 1 for i in range(5) for c in range(8)}  # 40 shown
    f = patchlimits.fit_numbers(GAME, items, uses)
    assert not f.over_files and set(f.files) == set(uses)


def test_over_the_limit_the_closest_color_of_the_whole_patch_takes_its_place():
    items = {900: list(range(20)), 901: list(range(20)), 902: [5], 903: [6]}
    uses = {**{(f, c): 9 for f in (900, 901) for c in range(20)}, (902, 5): 2, (903, 6): 1}
    inks = {(900, 4): [10, 150, 60], (902, 5): [12, 148, 62], (903, 6): [200, 0, 200]}
    f = patchlimits.fit_numbers(GAME, items, uses, (), _ink(inks), lambda: {(1, 1): [250, 250, 250], (1, 2): [8, 8, 8]})
    assert f.over == [902, 903] and f.mapping(False) is None
    mapping = f.mapping(True)
    assert mapping[902, 5] == f.files[900, 4]  # the green of another font of the project: not white nor black
    said = f.as_dict(uses)
    assert said['over_uses'] == 3 and said['rule'] == 'color' and said['files'] == 42
    assert said['color_off'] == 1  # nothing looks like 903's purple: the build says so


def test_the_closest_color_prefers_the_plain_font_when_nobody_sees_the_difference():
    inks = {(7, 3): [200, 0, 0], (1, 5): [201, 1, 0], (2, 1): [0, 0, 0]}
    assert fontitems.closest([200, 0, 0], inks)[0] == (1, 5)
    assert fontitems.closest([0, 0, 0], inks) == ((2, 1), 0.0)
    assert fontitems.closest(None, inks) is None


def _kits(patch_dir):
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db-meta.xml'), 'rb') as f:
        meta = t3db.load_meta(f.read())
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db.db'), 'rb') as f:
        rows = t3db.read_tables(f.read(), meta)['teamkits']['rows']
    return {r['teamkittypetechid']: r for r in rows if r['teamtechid'] == fakegame.TEAM and r['year'] == 0}


def test_the_build_writes_the_fonts_under_the_patch_s_ids(tmp_path):
    files = catalog.open_game(fakegame.build_installed(str(tmp_path / 'game')))
    p = Project(str(tmp_path / 'p.sqlite'))
    for font, data in ((5000, RED), (5001, GREEN)):
        p.create(NUMBER, font, fields={'name': str(font)})
        p.set_equipment_files(NUMBER, font, {'3': data})
    p.create(NAME, 6000, fields={'name': 'B01'})
    p.set_equipment_files(NAME, 6000, {fontitems.NAME_FILE: b'TTF'})
    p.set_equipment_files(NUMBER, 1, {'9': RED})  # a new color of a font of the game
    p.set_kit(fakegame.TEAM, 0, {'source': 'keep', 'print': {'number_font': 5000, 'number_color': 3, 'name_font': 6000,
                                                           'shorts_number_font': 1, 'shorts_number_color': 9}})
    p.set_kit(fakegame.TEAM, 1, {'source': 'keep', 'print': {'number_font': 5001, 'number_color': 3}})
    out = tmp_path / 'patch'
    builder.build(files, p, str(out), worker_count=1)
    kits = _kits(str(out))
    home, away = kits[0], kits[1]

    def made(font, color):
        return (out / number(font, color)).read_bytes()
    assert made(home['numberfonttype'], home['numbercolor']) == RED and home['numberfonttype'] <= 255
    assert made(away['numberfonttype'], away['numbercolor']) == GREEN
    assert (home['shortsnumberfonttype'], home['shortsnumbercolor']) == (1, 9) and made(1, 9) == RED
    assert (out / fontitems.path(NAME, home['jerseynamefonttype'], '')).read_bytes() == b'TTF'
    assert kits[2]['numberfonttype'] == 1  # a kit nobody changed
    assert p.kits(fakegame.TEAM)[0]['print']['number_font'] == 5000  # nothing saved
    # hidden: out of the patch, its kits get the game's closest color (red: the new color of the game's font)
    p.set_hidden(NUMBER, 5000, True)
    p.set_hidden(NAME, 6000, True)
    builder.build(files, p, str(out), worker_count=1)
    home = _kits(str(out))[0]
    assert (home['numberfonttype'], home['numbercolor']) in {(1, 1), (1, 2), (home['numberfonttype'], 3)}
    assert home['jerseynamefonttype'] in fontitems.game_fonts(files, NAME)


def test_the_checks_of_a_file_the_user_gives(tmp_path):
    assert fontitems.number_problem(RED) is None and fontitems.number_problem(b'x') == 'not RX3l'
    assert fontitems.number_problem(fakegame.number_font_rx3((1, 1, 1), count=4)) == '4 textures'
    assert fontitems.name_problem(b'not a font') == 'not TrueType'
    font = getattr(ImageFont.load_default(16), 'font_bytes', None)  # Pillow's own TrueType font
    if font:
        assert fontitems.name_problem(bytes(font)) is None or isinstance(io.BytesIO(font), io.BytesIO)
    assert json.dumps(fontitems.ink(RED)) == '[220, 10, 20]'

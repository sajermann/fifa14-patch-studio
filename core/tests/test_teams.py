"""Teams the user creates or changes: rows, formation, squad and lineup, crest and kits (fake installation only;
the rules were proven in game by test TN1)."""
import io
import os
import struct

import fakegame
import numpy as np
import pytest
from PIL import Image

from f14mod import builder, catalog, fifa14, images, rx3, t3db, teamkits
from f14mod.project import Project

NEW = 131001
P433 = [0, 3, 4, 6, 7, 13, 14, 15, 23, 25, 27]


@pytest.fixture
def installed(tmp_path):
    return fakegame.build_installed(str(tmp_path))


def _png(color, size=(64, 64)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGBA', size, color + (255,)).save(buf, 'PNG')
    return buf.getvalue()


def _build(installed, tmp_path, project):
    patch_dir = str(tmp_path / 'patch')
    summary = builder.build(catalog.open_game(installed), project, patch_dir)
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db-meta.xml'), 'rb') as f:
        meta = t3db.load_meta(f.read())
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db.db'), 'rb') as f:
        tables = {name: t['rows'] for name, t in t3db.read_tables(f.read(), meta).items()}
    return summary, tables, patch_dir


def _file(patch_dir, path):
    with open(os.path.join(patch_dir, *path.split('/')), 'rb') as f:
        return f.read()


def _squad(tables, team):
    return [r['playerid'] for r in tables['teamplayerlinks'] if r['teamid'] == team]


def test_lineup_puts_one_starter_in_each_slot():
    rows = [{'player': i, 'slot': s} for i, s in enumerate([0, 3, 99, 28, 4, 29, 29, 29, 29, 29, 29, 29, 29])]
    rows[2]['slot'] = 5  # a starter in a slot the formation does not have takes a free one
    out = builder.lineup(rows, [0, 3, 4, 6, 7, 13, 14, 15, 23, 25, 27])
    starters = sorted(r['slot'] for r in out if r['slot'] < 28)
    assert starters == [0, 3, 4, 6, 7, 13, 14, 15, 23, 25, 27]
    assert out[2]['slot'] == 6 and out[3]['slot'] == 7  # the starter first, then the bench steps up
    assert len(builder.lineup([{'player': i} for i in range(50)], P433)) == 41  # the rest stays out of the patch


def test_team_made_from_scratch(installed, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('team', NEW, {'full': {'*': 'Free Team United'}},
                   {'teamcolor1': [0, 0, 200], 'teamcolor2': [255, 255, 255], 'formation': 8})
    project.set_team_source(NEW, fakegame.TEAM, False)
    files = catalog.open_game(installed)
    source = __import__('f14mod.fifa14', fromlist=['Fifa14Source']).Fifa14Source(installed, files=files)
    squad = [link['playerid'] for link in source.team_links[fakegame.TEAM]][:14]
    project.set_roster(NEW, [{'player': pid, 'jersey': i + 1, 'slot': 29} for i, pid in enumerate(squad)])
    summary, tables, patch_dir = _build(installed, tmp_path, project)

    team = next(r for r in tables['teams'] if r['teamid'] == NEW)
    assert team['teamname'] == 'Free Team United' and (team['teamcolor1r'], team['teamcolor1b']) == (0, 200)
    assert team['captainid'] in squad
    # no formation of its own (the game takes 899 at most): it points at the generic one chosen (test FM4)
    assert NEW not in {r['teamid'] for r in tables['formations']}
    link = next(r for r in tables['teamformationteamstylelinks'] if r['teamid'] == NEW)
    generic = next(r for r in tables['formations'] if r['formationid'] == link['formationid'])
    assert (generic['teamid'], generic['relativeformationid'], link['teamstyleid']) == (-1, 8, 0)
    assert [generic[f'position{i}'] for i in range(11)] == P433
    links = [r for r in tables['teamplayerlinks'] if r['teamid'] == NEW]
    assert len(links) == 14 and sorted(r['position'] for r in links if r['position'] < 28) == P433
    assert [r['jerseynumber'] for r in links] == list(range(1, 15))
    assert _squad(tables, fakegame.TEAM) == [link['playerid'] for link in source.team_links[fakegame.TEAM]]
    assert {r['teamkittypetechid'] for r in tables['teamkits'] if r['teamtechid'] == NEW} == {0, 1, 2}
    assert summary['database']['created']['team'] == 1

    # generic kits: the mask painted with the team colors (home: color 1 where the mask is red)
    home = rx3.unpack(_file(patch_dir, teamkits.KIT_FILE.format(NEW, 0)))
    px = rx3.to_image(home, rx3.by_name(home, 'jersey_cm')).convert('RGB').getpixel((5, 5))
    assert px == (0, 0, 200)
    away = rx3.unpack(_file(patch_dir, teamkits.KIT_FILE.format(NEW, 1)))
    assert rx3.to_image(away, rx3.by_name(away, 'jersey_cm')).convert('RGB').getpixel((5, 5)) == (255, 255, 255)
    keeper = _file(patch_dir, teamkits.KIT_FILE.format(NEW, 2))
    assert keeper == fakegame.kit_rx3((0, 200, 0))  # the game's plain goalkeeper kit
    crest = images.decode_dds(_file(patch_dir, teamkits.CREST_FILE.format('crest', NEW)))
    assert crest.size == (64, 64)  # the model's size
    assert os.path.exists(os.path.join(patch_dir, *teamkits.MINIKIT.format(0, NEW).split('/')))


def test_team_from_scratch_needs_players(installed, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('team', NEW, {'full': {'*': 'Empty'}})
    with pytest.raises(builder.BuildError) as e:
        builder.build(catalog.open_game(installed), project, str(tmp_path / 'patch'))
    assert e.value.code == 'team_too_few_players'


def test_copied_team_keeps_the_models_squad_crest_and_kits(installed, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('team', NEW, {'full': {'*': 'Copy FC'}})
    project.set_team_source(NEW, fakegame.TEAM, True)
    summary, tables, patch_dir = _build(installed, tmp_path, project)
    assert _squad(tables, NEW) == _squad(tables, fakegame.TEAM)
    files = catalog.open_game(installed)
    assert _file(patch_dir, teamkits.KIT_FILE.format(NEW, 0)) == files.read(teamkits.KIT_FILE.format(fakegame.TEAM, 0))
    assert _file(patch_dir, teamkits.CREST_FILE.format('crest', NEW)) == \
        files.read(teamkits.CREST_FILE.format('crest', fakegame.TEAM))


def test_game_team_squad_crest_and_uploaded_kit(installed, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    files = catalog.open_game(installed)
    source = __import__('f14mod.fifa14', fromlist=['Fifa14Source']).Fifa14Source(installed, files=files)
    squad = [link['playerid'] for link in source.team_links[fakegame.TEAM]]
    small = [link['playerid'] for link in source.team_links[fakegame.SMALL_TEAM]]
    new_squad = squad[:10] + small[:2]
    project.set_roster(fakegame.TEAM, [{'player': pid, 'jersey': 30 + i, 'slot': 28} for i, pid in enumerate(new_squad)])
    project.save('team', fakegame.TEAM, None, {'formation': 8})
    project.set_picture('team', fakegame.TEAM, 'crest', _png((0, 150, 0)))
    project.set_kit(fakegame.TEAM, 0, {'source': 'upload', 'collar': 5})
    project.set_picture('team', fakegame.TEAM, 'kit0_jersey', _png((10, 20, 30)))
    summary, tables, patch_dir = _build(installed, tmp_path, project)

    links = [r for r in tables['teamplayerlinks'] if r['teamid'] == fakegame.TEAM]
    assert [r['playerid'] for r in links] == new_squad
    assert sorted(r['position'] for r in links if r['position'] < 28) == P433
    team = next(r for r in tables['teams'] if r['teamid'] == fakegame.TEAM)
    assert team['captainid'] in new_squad
    kit = rx3.unpack(_file(patch_dir, teamkits.KIT_FILE.format(fakegame.TEAM, 0)))
    assert rx3.to_image(kit, rx3.by_name(kit, 'jersey_cm')).convert('RGB').getpixel((3, 3)) == (10, 20, 30)
    row = next(r for r in tables['teamkits'] if r['teamtechid'] == fakegame.TEAM and r['teamkittypetechid'] == 0
               and r['year'] == 0)
    assert row['jerseycollargeometrytype'] == 5
    crest = images.decode_dds(_file(patch_dir, teamkits.CREST_FILE.format('crest', fakegame.TEAM))).convert('RGB')
    assert crest.getpixel((32, 32)) == (0, 150, 0)
    assert summary['database']['rosters'] == 1 and summary['database']['formations'] == 1


def test_an_imported_kit_takes_the_position_table_of_its_source(installed):
    files = catalog.open_game(installed)
    table = [[0.9, 0.1, 0.8, 0.2]] + [[0.25, 0.5, 0.75, 0.125]] * 7
    picture = {'jersey': Image.new('RGB', (64, 64), (10, 20, 30))}
    data = teamkits.kit_file(files, {'source': 'upload', 'positions': table}, 0, fakegame.TEAM, None, picture)
    assert rx3.positions(data) == table
    model = teamkits.kit_file(files, {'source': 'upload'}, 0, fakegame.TEAM, None, picture)
    assert rx3.positions(model) == fakegame.KIT_POSITIONS  # no table of its own: the model's
    bad = teamkits.kit_file(files, {'source': 'upload', 'positions': [[0.1, 0.1]]}, 0, fakegame.TEAM, None, picture)
    assert rx3.positions(bad) == fakegame.KIT_POSITIONS and len(data) == len(model)


def _kit_with_crest(side=8):
    """A minimal RX3l kit: crest_cm DXT5 and jersey_cm raw, the header list and their names."""
    def texture(fmt, w, levels):
        body = b''.join(struct.pack('<IIII', 0, 0, len(x), 0) + x for x in levels)
        return struct.pack('<IBBBBHHHH', 16 + len(body), 1, fmt, 2, 1, w, w, 1, len(levels)) + body
    crest = texture(2, side, [bytes(max(1, (side >> m) // 4) ** 2 * 16) for m in range(side.bit_length())])
    jersey = texture(7, 4, [bytes([9]) * 64])
    names = b''.join(struct.pack('<II', 0, len(n)) + n for n in (b'crest_cm\0', b'jersey_cm\0'))
    parts = [(teamkits.TEXTURE_HEADERS, struct.pack('<IIII', 2, 0, 0, 0) + crest[:16] + jersey[:16]),
             (rx3.TEXTURE_SECTION, crest), (rx3.TEXTURE_SECTION, jersey),
             (rx3.NAMES_SECTION, struct.pack('<IIII', 0, 2, 0, 0) + names)]
    table, body, first = b'', b'', 16 + 16 * len(parts)
    for kind, blob in parts:
        table += struct.pack('<IIII', kind, first + len(body), len(blob), 0)
        body += blob + bytes(-len(blob) % 16)
    return b'RX3l' + struct.pack('<III', 4, first + len(body), len(parts)) + table + body


def test_uploaded_kit_crest_painted_or_drawn_by_the_game():
    class Files:
        def read(self, path):
            return _kit_with_crest()

    def crest_of(config, pictures, team=None):
        data = teamkits.kit_file(Files(), {'source': 'upload', **config}, 0, 1, team, pictures)
        assert int.from_bytes(data[8:12], 'little') == len(data)
        assert rx3.to_image(data, rx3.by_name(data, 'jersey_cm')).getpixel((0, 0)) == (9, 9, 9, 9)  # untouched
        t = rx3.by_name(data, 'crest_cm')
        assert data[t['off']:t['off'] + 16] in data[:t['off']]  # the header list has the same header
        return t['w'], rx3.to_image(data, t).convert('RGBA').getpixel((t['w'] // 2, t['w'] // 2))
    red, blue = (Image.new('RGBA', (s, s), c) for s, c in ((300, (255, 0, 0, 255)), (8, (0, 0, 255, 255))))
    assert crest_of({}, {'crest': red}, blue) == (8, (0, 0, 0, 0))  # painted on the pictures: nothing over them
    assert crest_of({'crest': True}, {'crest': red}, blue) == (teamkits.CREST_SIDE, (255, 0, 0, 255))
    assert crest_of({'crest': True}, {}, blue) == (8, (0, 0, 255, 255))  # no picture of its own: the team's crest
    assert crest_of({'crest': True}, {}) == (8, (0, 0, 0, 0))


def test_small_mips_keep_the_colors_of_a_kit():
    """A small crest on a plain jersey: the encoder must not spread its colors over the whole 4x4 block."""
    rng = np.random.default_rng(1)
    a = np.full((64, 64, 3), (150, 20, 40), dtype=np.uint8)
    a[20:44, 20:44] = rng.choice(np.array([[255, 255, 255], [0, 80, 190], [190, 30, 40]], dtype=np.uint8), (24, 24))
    img = Image.fromarray(a).convert('RGBA')

    def error(data):
        t = {'fmt': 0, 'levels': [(0, len(data), 64, 64)]}
        return ((np.asarray(rx3.to_image(data, t).convert('RGB')).astype(float) - a) ** 2).mean()
    buf = io.BytesIO()
    img.save(buf, 'DDS', pixel_format='DXT1')
    assert error(teamkits._encode(img, 0, 64, 64)) < error(buf.getvalue()[128:]) * 0.8


def test_paint_mask_keeps_what_is_not_red_or_green():
    img = Image.new('RGB', (3, 1))
    img.putdata([(255, 0, 0), (0, 255, 0), (40, 40, 200)])
    out = teamkits.paint_mask(img, (10, 20, 30), (200, 100, 0))
    assert [out.getpixel((x, 0)) for x in range(3)] == [(10, 20, 30), (200, 100, 0), (40, 40, 200)]


def test_extra_outfield_kit(installed, tmp_path):
    """Types 3 and up are more outfield kits (tests GK1/GK2): a new type gets its file, minikit and teamkits row,
    with the team's home kit file as the model of an uploaded one."""
    project = Project(str(tmp_path / 'p.sqlite'))
    project.set_kit(fakegame.TEAM, 5, {'source': 'generic', 'model': 7500, 'colors': [[255, 0, 200], [255, 255, 255]]})
    project.set_kit(fakegame.TEAM, 7, {'source': 'upload'})
    project.set_picture('team', fakegame.TEAM, 'kit7_jersey', _png((1, 2, 3)))
    summary, tables, patch_dir = _build(installed, tmp_path, project)
    kinds = {r['teamkittypetechid'] for r in tables['teamkits'] if r['teamtechid'] == fakegame.TEAM and r['year'] == 0}
    assert kinds == {0, 1, 2, 5, 7}
    kit = rx3.unpack(_file(patch_dir, teamkits.KIT_FILE.format(fakegame.TEAM, 5)))
    assert rx3.to_image(kit, rx3.by_name(kit, 'jersey_cm')).convert('RGB').getpixel((3, 3)) == (255, 0, 200)
    assert os.path.exists(os.path.join(patch_dir, *teamkits.MINIKIT.format(7, fakegame.TEAM).split('/')))


def test_kit_print_keeps_the_kit_file(installed, tmp_path):
    """'keep': only the name and numbers of the kit change (teamkits); the kit file is not written."""
    project = Project(str(tmp_path / 'p.sqlite'))
    project.set_kit(fakegame.TEAM, 0, {'source': 'keep', 'collar': 9, 'print': {
        'name_color': [10, 20, 30], 'number_color': 5, 'front_number': True, 'shorts_number': False,
        'show_name': False, 'name_layout': 1}})
    summary, tables, patch_dir = _build(installed, tmp_path, project)
    row = next(r for r in tables['teamkits'] if r['teamtechid'] == fakegame.TEAM and r['teamkittypetechid'] == 0
               and r['year'] == 0)
    assert (row['jerseynamecolorr'], row['jerseynamecolorg'], row['jerseynamecolorb']) == (10, 20, 30)
    assert (row['numbercolor'], row['jerseyfrontnumberplacementcode'], row['jerseycollargeometrytype']) == (5, 1, 9)
    assert (row['shortsnumberplacementcode'], row['jerseynamelayouttype']) == (0, 1)
    assert row.get('jerseybacknameplacementcode', 0) == 0
    assert not os.path.exists(os.path.join(patch_dir, *teamkits.KIT_FILE.format(fakegame.TEAM, 0).split('/')))


def test_blank_team_stays_out_until_complete(installed, tmp_path):
    """A team made from scratch (no template) starts blank: out of the patch until it has every required field, a
    stadium and a lineup; then its row has the neutral tactics, not the model team's values."""
    from f14mod import fields
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('team', NEW, {'full': {'*': 'A01 Blank'}})
    project.set_team_source(NEW, None, False)
    project.set_roster(NEW, [])
    project.set_members(fakegame.PLAIN_LEAGUE, [fakegame.SMALL_TEAM, NEW])
    assert project.missing_team_parts(NEW) == {'fields': list(fields.TEAM_REQUIRED), 'stadium': True, 'players': 0}
    assert project.incomplete_teams() == {NEW}
    summary, tables, _ = _build(installed, tmp_path, project)
    assert not any(r['teamid'] == NEW for r in tables['teams'])
    assert not any(r['teamid'] == NEW for r in tables['leagueteamlinks'])

    files = catalog.open_game(installed)
    source = __import__('f14mod.fifa14', fromlist=['Fifa14Source']).Fifa14Source(installed, files=files)
    squad = [link['playerid'] for link in source.team_links[fakegame.TEAM]][:14]
    project.set_roster(NEW, [{'player': pid, 'jersey': i + 1, 'slot': 29} for i, pid in enumerate(squad)])
    project.set_team_stadium(NEW, 3)
    project.save('team', NEW, fields={'teamcolor1': [1, 2, 3], 'teamcolor2': [4, 5, 6], 'teamcolor3': [7, 8, 9],
                                      'domesticprestige': 3, 'internationalprestige': 2,
                                      'rivalteam': fakegame.SMALL_TEAM, 'transferbudget': 1000,
                                      'balltype': fakegame.GAME_BALL, 'formation': 8, 'busbuildupspeed': 70})
    assert project.missing_team_parts(NEW) == {} and project.incomplete_teams() == set()
    summary, tables, _ = _build(installed, tmp_path / 'b', project)
    team = next(r for r in tables['teams'] if r['teamid'] == NEW)
    assert (team['teamcolor1r'], team['teamcolor2b'], team['balltype']) == (1, 6, fakegame.GAME_BALL)
    assert team['captainid'] in squad  # blank: the last starter (builder.write_rosters), not the model's captain
    assert next(r for r in tables['teamstadiumlinks'] if r['teamid'] == NEW)['stadiumid'] == 3
    assert summary['database']['created']['team'] == 1


def test_copy_with_plain_crest(installed, tmp_path):
    """A copy whose copied crest was removed (plain_crest) gets the plain crest, not the copied team's files."""
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('team', NEW, {'full': {'*': 'A01 Copy'}, 'abbr3': {'*': 'ACP'}},
                   {'plain_crest': 1, 'teamcolor1': [0, 0, 200], 'teamcolor2': [255, 255, 255]})
    project.set_team_source(NEW, fakegame.TEAM, True)
    _, _, patch_dir = _build(installed, tmp_path, project)
    files = catalog.open_game(installed)
    copied = files.read(teamkits.CREST_FILE.format('crest', fakegame.TEAM))
    crest = _file(patch_dir, teamkits.CREST_FILE.format('crest', NEW))
    assert crest != copied
    r, g, b = images.decode_dds(crest).convert('RGB').getpixel((32, 20))
    assert r < 10 and g < 10 and b > 180  # color 1 (DXT rounds it)


def _crowd_files(installed):
    """The model team's crowd flags and banner, and its warm-up kit (loose files of the game)."""
    out = {}
    for path in (f'data/sceneassets/flag/flag_{fakegame.TEAM}.rx3', f'data/sceneassets/banner/banner_{fakegame.TEAM}.rx3',
                 f'data/sceneassets/warmup/warmup_{fakegame.TEAM}_0.rx3'):
        full = os.path.join(installed, *path.split('/'))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:  # the flags and the banner: real RX3 files (a created team's are drawn on them)
            f.write(_crowd_rx3(path) if '/warmup/' not in path else path.encode())
        out[path.rsplit('/', 1)[0]] = path
    return out


def _crowd_rx3(path: str) -> bytes:
    """A flag file (4 textures) or a banner (1) of the model team: RX3 files the builder can draw on."""
    return fakegame.number_font_rx3((10, 120, 60), count=4 if '/flag/' in path else 1)


def _made_from(installed, tmp_path, copy):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('team', NEW, {'full': {'*': 'A01'}})
    project.set_team_source(NEW, fakegame.TEAM, copy)
    if not copy:
        source = __import__('f14mod.fifa14', fromlist=['Fifa14Source']).Fifa14Source(
            installed, files=catalog.open_game(installed))
        squad = [link['playerid'] for link in source.team_links[fakegame.TEAM]][:14]
        project.set_roster(NEW, [{'player': pid, 'jersey': i + 1, 'slot': 29} for i, pid in enumerate(squad)])
    return project


def test_created_team_does_not_take_the_models_crowd_flags_or_board(installed, tmp_path):
    _crowd_files(installed)
    summary, tables, patch_dir = _build(installed, tmp_path, _made_from(installed, tmp_path, copy=False))
    exists = lambda folder, name: os.path.exists(os.path.join(patch_dir, *folder.split('/'), name))
    # its own flags, drawn from its crest and colors on the model's file (the game shows missing flags checkered)
    model = _crowd_rx3(f'data/sceneassets/flag/flag_{fakegame.TEAM}.rx3')
    own = _file(patch_dir, f'data/sceneassets/flag/flag_{NEW}.rx3')
    assert len(own) == len(model) and own != model
    assert not exists('data/sceneassets/banner', f'banner_{NEW}.rx3')  # none: the game shows its generic banner
    assert exists('data/sceneassets/warmup', f'warmup_{NEW}_0.rx3')  # the warm-up kit still comes from the model
    team = next(r for r in tables['teams'] if r['teamid'] == NEW)
    assert team['adboardid'] == builder.adboards.DEFAULT_BOARD  # not the model's 7: its league is not in the game's table


def test_copied_team_keeps_the_models_crowd_flags_and_board(installed, tmp_path):
    _crowd_files(installed)
    summary, tables, patch_dir = _build(installed, tmp_path, _made_from(installed, tmp_path, copy=True))
    assert _file(patch_dir, f'data/sceneassets/flag/flag_{NEW}.rx3') == _crowd_rx3(f'data/sceneassets/flag/flag_{fakegame.TEAM}.rx3')
    assert os.path.exists(os.path.join(patch_dir, 'data', 'sceneassets', 'banner', f'banner_{NEW}.rx3'))
    assert next(r for r in tables['teams'] if r['teamid'] == NEW)['adboardid'] == 7


def test_formations_get_ids_in_sequence_and_a_hidden_game_team_frees_its_own(installed, tmp_path):
    """The game takes formations 1-899 only (tests FM1-FM4): the rows get ids 1-N, a hidden game team's row leaves,
    a created team points at the generic formation its model's row was a copy of."""
    project = _made_from(installed, tmp_path, copy=False)
    project.set_hidden('team', fakegame.TEAM, True)
    _, tables, _ = _build(installed, tmp_path, project)
    rows = tables['formations']
    assert [r['formationid'] for r in rows] == list(range(1, len(rows) + 1))
    assert {r['teamid'] for r in rows} == {-1}  # the generic ones stay; the model's row went with its team
    link = next(r for r in tables['teamformationteamstylelinks'] if r['teamid'] == NEW)
    generic = next(r for r in rows if r['formationid'] == link['formationid'])
    assert generic['relativeformationid'] == 13  # the model team's own row is a copy of 13 (4-2-2-2)
    starters = sorted(r['position'] for r in tables['teamplayerlinks'] if r['teamid'] == NEW and r['position'] < 28)
    assert starters == sorted(generic[f'position{i}'] for i in range(11))


def test_more_formations_than_the_game_takes_stop_the_build(installed, tmp_path, monkeypatch):
    """Only the game's own rows count: a created team points at a generic formation."""
    monkeypatch.setattr(builder.fifa14, 'MAX_FORMATIONS', 3)  # the fake game: 2 generic + its team
    project = _made_from(installed, tmp_path, copy=False)
    _build(installed, tmp_path, project)  # the created team takes no row
    monkeypatch.setattr(builder.fifa14, 'MAX_FORMATIONS', 2)
    with pytest.raises(builder.BuildError) as error:
        _build(installed, tmp_path, project)
    assert (error.value.code, error.value.detail) == ('too_many_formations', '1')


def test_a_team_only_in_hidden_leagues_frees_its_formation(installed, tmp_path):
    """Nobody can pick a team whose leagues are all hidden: its formation leaves (the generic ones stay)."""
    project = Project(str(tmp_path / 'p.sqlite'))
    project.set_hidden('league', fakegame.LEAGUE, True)  # the fake game's TEAM is only in it
    _, tables, _ = _build(installed, tmp_path, project)
    rows = tables['formations']
    assert fakegame.TEAM not in {r['teamid'] for r in rows}
    assert [r['formationid'] for r in rows] == list(range(1, len(rows) + 1))


def test_a_team_the_game_uses_by_its_id_keeps_its_formation_when_hidden(installed, tmp_path, monkeypatch):
    """The game builds some teams by their id even when nobody can pick them (World XI from every player, by the
    slots of its formation): their row stays, hidden or in hidden leagues (fifa14.GAME_USED_TEAMS)."""
    monkeypatch.setattr(builder.fifa14, 'GAME_USED_TEAMS', frozenset({fakegame.TEAM}))
    project = Project(str(tmp_path / 'p.sqlite'))
    project.set_hidden('league', fakegame.LEAGUE, True)
    project.set_hidden('team', fakegame.TEAM, True)
    _, tables, _ = _build(installed, tmp_path, project)
    rows = tables['formations']
    assert fakegame.TEAM in {r['teamid'] for r in rows}
    assert [r['formationid'] for r in rows] == list(range(1, len(rows) + 1))


def test_a_created_team_only_in_hidden_leagues_stays_out_of_the_patch(installed, tmp_path):
    """Nobody can pick it: left out like a hidden team (a faster build with leagues put aside), and so is a created
    player who only plays for it; one league still shown is enough to keep both."""
    project = _made_from(installed, tmp_path, copy=False)
    pid = builder.fifa14.FIRST_FREE_PLAYER
    project.create('player', pid, fields={'name.common': 'P01'})
    project.set_roster(NEW, project.roster(NEW) + [{'player': pid, 'jersey': 99, 'slot': 29}])
    project.set_members(fakegame.LEAGUE, [fakegame.TEAM, NEW])
    project.set_hidden('league', fakegame.LEAGUE, True)
    assert project.out_by_hidden_leagues() == ({NEW}, {pid})
    _, tables, _ = _build(installed, tmp_path, project)
    for table, column in (('teams', 'teamid'), ('leagueteamlinks', 'teamid'), ('teamplayerlinks', 'teamid'),
                          ('teamformationteamstylelinks', 'teamid'), ('players', 'playerid')):
        assert not {NEW, pid} & {r[column] for r in tables[table]}, table
    project.set_members(fakegame.PLAIN_LEAGUE, [fakegame.SMALL_TEAM, NEW])
    assert project.out_by_hidden_leagues() == (set(), set())


WM = [0, 3, 5, 7, 10, 12, 16, 18, 23, 25, 26]


def _shape(name='WM', positions=WM):
    return {'name': name, 'base': 8, 'columns': {f'position{i}': p for i, p in enumerate(positions)}}


def test_a_drawing_the_game_lacks_is_one_shared_formation(installed, tmp_path):
    """Teams with the same drawing (f14mod.formation, from a package) share one formation of the project, written as
    a new generic formation made from its base; the teams point at it."""
    project = _made_from(installed, tmp_path, copy=False)
    project.save('team', NEW, {}, {'formation': 8, 'formation_shape': _shape()})
    project.create('team', NEW + 1, {'full': {'*': 'A02'}})
    project.set_team_source(NEW + 1, fakegame.TEAM, False)
    project.set_roster(NEW + 1, project.roster(NEW))
    project.save('team', NEW + 1, {}, {'formation': 8, 'formation_shape': _shape()})
    assert project.absorb_formation_shapes() == 2
    fid = fifa14.FIRST_OWN_FORMATION
    assert project.created('formation') == [fid] and project.formation(fid) == _shape()
    assert project.fields('team', NEW) == {'formation': fid} and project.formation_users(fid) == [NEW, NEW + 1]
    _, tables, _ = _build(installed, tmp_path, project)
    rows = tables['formations']
    drawn = [r for r in rows if r['formationname'] == 'WM']
    assert len(drawn) == 1 and drawn[0]['teamid'] == -1 and drawn[0]['relativeformationid'] == 8
    assert drawn[0]['formationfullnameid'] == -1  # not the base's text: the game shows the row's name
    assert [drawn[0][f'position{i}'] for i in range(11)] == WM
    links = {r['teamid']: r['formationid'] for r in tables['teamformationteamstylelinks']}
    assert links[NEW] == links[NEW + 1] == drawn[0]['formationid']
    for team in (NEW, NEW + 1):
        starters = sorted(r['position'] for r in tables['teamplayerlinks'] if r['teamid'] == team and r['position'] < 28)
        assert starters == sorted(WM)
    assert [r['formationid'] for r in rows] == list(range(1, len(rows) + 1))


def test_a_game_team_with_a_drawing_keeps_it_in_its_own_row(installed, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    fid = project.next_formation_id()
    project.create('formation', fid, fields=_shape('Zona'))
    project.save('team', fakegame.TEAM, {}, {'formation': fid})
    _, tables, _ = _build(installed, tmp_path, project)
    own = next(r for r in tables['formations'] if r['teamid'] == fakegame.TEAM)
    assert own['formationname'] == 'Zona' and [own[f'position{i}'] for i in range(11)] == WM
    assert own['formationfullnameid'] == -1
    assert sum(r['teamid'] == -1 for r in tables['formations']) == 3  # the project's formation is in the patch too
    project.set_hidden('formation', fid, True)  # left out: the team keeps the game's one it is based on
    _, tables, _ = _build(installed, tmp_path, project)
    own = next(r for r in tables['formations'] if r['teamid'] == fakegame.TEAM)
    assert own['formationname'] == '4-3-3' and sum(r['teamid'] == -1 for r in tables['formations']) == 2


def test_an_older_project_turns_its_drawings_into_formations(tmp_path):
    """Schema 16 kept a package's drawing on the team (formation_shape): opened again it is a formation of the
    project, one per drawing."""
    import json
    import sqlite3
    path = str(tmp_path / 'p.sqlite')
    Project(path).save('team', fakegame.TEAM, {}, {'formation': 8})
    con = sqlite3.connect(path)
    con.execute("INSERT INTO fields VALUES ('team', ?, 'formation_shape', ?)", (fakegame.TEAM, json.dumps(_shape())))
    con.execute("UPDATE meta SET value = '16' WHERE key = 'schema'")
    con.commit()
    con.close()
    project = Project(path)
    fid = fifa14.FIRST_OWN_FORMATION
    assert project.formations() == {fid: _shape()} and project.fields('team', fakegame.TEAM) == {'formation': fid}


def test_a_drawing_is_checked():
    from f14mod import fields, formation
    good = fields.clean('team', {'formation_shape': {**_shape(), 'name': 'X' * 40}}, {})['formation_shape']
    assert len(good['name']) == formation.NAME_BYTES and good['columns']['position0'] == 0
    for bad in ({**_shape(), 'base': 40}, _shape(positions=[3, 0, *WM[2:]]), _shape(positions=WM[:10] + [5]),
                {'name': 'X', 'base': 8, 'columns': {**_shape()['columns'], 'attackingrole_1': 9}}):
        with pytest.raises(fields.FieldError):
            fields.clean('team', {'formation_shape': bad}, {})


def test_a_team_marked_as_a_national_team_plays_only_in_the_national_teams_league(installed, tmp_path):
    """The country points at it (nations.teamid and its row of internationals.txt), it leaves its other leagues for
    the national teams' league and stops being a Rest of World club; the country the game gave it no team keeps -1."""
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save('team', fakegame.TEAM, fields={'national_of': 54})
    summary, tables, patch_dir = _build(installed, tmp_path, project)
    assert {r['nationid']: r['teamid'] for r in tables['nations']} == {54: fakegame.TEAM, 52: -1}
    assert {r['leagueid'] for r in tables['leagueteamlinks'] if r['teamid'] == fakegame.TEAM} ==         {fifa14.NATIONAL_LEAGUE}
    assert {r['leagueid'] for r in tables['leagueteamlinks'] if r['teamid'] == fakegame.SMALL_TEAM} ==         {fakegame.PLAIN_LEAGUE}
    text = _file(patch_dir, builder.INTERNATIONALS).decode('latin1')
    assert text.startswith(f'[TIER_AND_OBJECTIVES]\r\n1,54,{fakegame.TEAM},2,SEMI,')
    assert '3,52,' not in text and '[LEAGUE_RANKINGS]\r\n13,1,2,3,4,5' in text


def test_the_game_national_team_a_marked_team_replaces_is_hidden():
    game = {1362: 45, 1318: 14}  # team: country
    assert builder.national_teams(game, {120197: 45}) == {45: 120197, 14: 1318}
    assert builder.national_teams(game, {120198: 45, 120197: 45}) == {45: 120197, 14: 1318}
    assert builder.national_teams(game, {1362: 14}) == {14: 1362}  # moved to another country: 45 has none


def test_kit_colors_follow_the_pictures(installed, tmp_path):
    """The kit colors of the database (the game picks the referee's kit by them) are the ones the kit shows, not the
    ones of the team the row was copied from."""
    striped = Image.new('RGBA', (100, 100), (200, 0, 0, 255))
    striped.paste((0, 0, 0, 255), (0, 0, 40, 100))
    buf = io.BytesIO()
    striped.save(buf, 'PNG')
    project = Project(str(tmp_path / 'p.sqlite'))
    project.set_kit(fakegame.TEAM, 0, {'source': 'upload'})
    project.set_picture('team', fakegame.TEAM, 'kit0_jersey', buf.getvalue())
    project.set_picture('team', fakegame.TEAM, 'kit0_shorts', _png((240, 240, 240)))
    project.set_kit(fakegame.TEAM, 1, {'source': 'game', 'team': fakegame.TEAM, 'kind': 2})
    project.set_kit(fakegame.TEAM, 5, {'source': 'generic', 'model': 7500, 'colors': [[0, 0, 250], [255, 255, 255]]})
    _, tables, _ = _build(installed, tmp_path, project)
    rows = {r['teamkittypetechid']: r for r in tables['teamkits'] if r['teamtechid'] == fakegame.TEAM and r['year'] == 0}

    def color(kind, name):
        return [rows[kind][f'teamcolor{name}{c}'] for c in 'rgb']
    assert [color(0, n) for n in ('prim', 'sec', 'tert')] == [[200, 0, 0], [0, 0, 0], [240, 240, 240]]
    assert color(1, 'prim') == [18, 18, 18]
    assert color(5, 'prim') == [0, 0, 250]
    assert color(2, 'prim') == [18, 18, 18]  # a kit the user did not touch


def test_kit_colors_ignore_what_is_small_or_transparent():
    shirt = Image.new('RGBA', (100, 100), (0, 0, 0, 0))
    shirt.paste((20, 60, 200, 255), (0, 0, 40, 100))
    shirt.paste((255, 255, 0, 255), (0, 0, 3, 100))  # a detail, not a second color
    assert teamkits.kit_colors(shirt, None) == {'teamcolorprim': [20, 60, 200], 'teamcolorsec': [20, 60, 200]}
    assert teamkits.kit_colors(None, None) == {}

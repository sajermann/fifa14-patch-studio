"""The patch's limits (f14mod.patchlimits): the project keeps any number of generic eyes, the patch only what the
game's database field holds; the items over the limit go to the game's most used one for one build only."""
import os

import fakegame
import pytest

from f14mod import builder, catalog, equipment, facefill, patchlimits, t3db
from f14mod.dbedit import LanguageStrings
from f14mod.project import Project

EYES = patchlimits.LIMITS['eyes']


def test_the_most_used_items_go_in_under_the_free_codes():
    # codes 1-8, the game uses 1-7: one free code (8)
    f = patchlimits.fit(EYES, range(1, 8), [9, 10, 11], {9: 1, 10: 5, 11: 2, 3: 40, 5: 12})
    assert f.capacity == 1 and f.codes == {10: 8} and f.over == [11, 9] and f.substitute == 3
    assert f.mapping(substitute=False) is None  # the build cannot go on
    assert f.mapping(substitute=True) == {10: 8, 11: 3, 9: 3}


def test_an_item_whose_code_the_field_holds_keeps_it():
    f = patchlimits.fit(EYES, range(1, 6), [7, 20], {7: 1, 20: 9})  # free: 6, 7, 8
    assert f.codes == {20: 6, 7: 7} and not f.over
    assert f.mapping(substitute=False) == {20: 6, 7: 7}


def test_raising_the_limit_is_enough_to_let_more_in():
    wide = patchlimits.Limit('eyes', 'player', 'eyecolorcode', 1, 100, fill_keys=('eyes',))
    f = patchlimits.fit(wide, range(1, 8), range(9, 50), {})
    assert not f.over and len(f.codes) == 41


def test_the_fitted_project_rewrites_codes_for_the_build_only(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    for code in (9, 10):
        p.create('eyes', code, fields={'name': f'A{code:02d}'})
        p.set_equipment_files('eyes', code, {'texture': f'EYES {code}'.encode()})
    p.save('player', fakegame.STAR, None, {'eyecolorcode': 9})
    p.save('player', fakegame.KEEPER, None, {'eyecolorcode': 10})
    p.save('player', fakegame.BACKUP_KEEPER, None, {'eyecolorcode': 10})
    p.save('player', 8004, None, {'face': {'source': 'pack', 'pack': 'x', 'id': 1, 'fill': {'eyes': 9}}})
    fits = {'eyes': patchlimits.fit(EYES, range(1, 8), [9, 10], {9: 2, 10: 2, 3: 7}, p.created('eyes'))}
    assert fits['eyes'].codes == {9: 8} and fits['eyes'].over == [10]
    with pytest.raises(patchlimits.LimitError):
        patchlimits.apply(p, fits)
    fitted = patchlimits.apply(p, fits, ['eyes:substitute'])
    assert fitted.fields('player', fakegame.STAR)['eyecolorcode'] == 8
    assert fitted.all_fields('player')[fakegame.KEEPER]['eyecolorcode'] == 3  # the game's most used
    assert fitted.fields('player', 8004)['face']['fill'] == {'eyes': 8}
    assert fitted.generic_files() == {'eyes': {8: {'eyes': b'EYES 9'}}}
    assert p.fields('player', fakegame.KEEPER)['eyecolorcode'] == 10  # nothing saved


def test_a_hidden_item_s_wearers_get_the_substitute(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('eyes', 9, fields={'name': 'A09'})
    p.set_equipment_files('eyes', 9, {'texture': b'EYES 9'})
    p.set_hidden('eyes', 9, True)
    p.save('player', fakegame.STAR, None, {'eyecolorcode': 9})
    fits = {'eyes': patchlimits.fit(EYES, range(1, 8), [], {3: 1}, p.created('eyes'))}
    fitted = patchlimits.apply(p.visible(), fits)  # nothing over the limit: no action needed
    assert fitted.fields('player', fakegame.STAR)['eyecolorcode'] == 3
    assert fitted.generic_files() == {'eyes': {}}


def _players(patch_dir):
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db-meta.xml'), 'rb') as f:
        meta = t3db.load_meta(f.read())
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db.db'), 'rb') as f:
        rows = t3db.read_tables(f.read(), meta)['players']['rows']
    return {r['playerid']: r for r in rows}


def test_the_build_refuses_items_over_the_limit_unless_the_user_picks_the_substitute(tmp_path):
    installed = fakegame.build_installed(str(tmp_path / 'game'))
    files = catalog.open_game(installed)
    game_eyes = set(facefill.eyes_codes(files))
    p = Project(str(tmp_path / 'p.sqlite'))
    free = [c for c in EYES.patch_codes() if c not in game_eyes]
    codes = list(range(100, 100 + len(free) + 2))  # two more than the patch holds
    for code in codes:
        p.create('eyes', code, fields={'name': f'A{code}'})
        p.set_equipment_files('eyes', code, {'texture': fakegame.kit_rx3((code % 255, 0, 0))})
    p.save('player', fakegame.KEEPER, None, {'eyecolorcode': codes[-1]})
    with pytest.raises(builder.BuildError) as e:
        builder.build(files, p, str(tmp_path / 'patch'))
    assert e.value.code == 'patch_limit_over'

    builder.build(files, p, str(tmp_path / 'patch'), actions=['eyes:substitute'])
    keeper = _players(str(tmp_path / 'patch'))[fakegame.KEEPER]
    if 'eyecolorcode' in keeper:  # (the fake game's table may not have the column)
        assert keeper['eyecolorcode'] in game_eyes  # over the limit: the game's most used, in this patch only
    assert p.fields('player', fakegame.KEEPER)['eyecolorcode'] == codes[-1]
    written = [c for c in free if os.path.isfile(os.path.join(
        str(tmp_path / 'patch'), *facefill.EYES_PATH.format(c).split('/')))]
    assert written == free  # every free code holds one of the project's eyes


def test_a_code_without_files_the_field_cannot_hold_gets_the_substitute(tmp_path):
    installed = fakegame.build_installed(str(tmp_path / 'game'))
    files = catalog.open_game(installed)
    p = Project(str(tmp_path / 'p.sqlite'))
    p.save('player', fakegame.KEEPER, None, {'hairtypecode': 143})  # no hair 143 anywhere; the field holds 0-127
    p.save('player', fakegame.STAR, None, {'hairtypecode': 127})  # no file either, but the field holds it
    builder.build(files, p, str(tmp_path / 'patch'))
    players = _players(str(tmp_path / 'patch'))
    assert players[fakegame.KEEPER]['hairtypecode'] == builder.limit_fits(files, p)['hair'].substitute
    assert players[fakegame.STAR]['hairtypecode'] == 127
    assert p.fields('player', fakegame.KEEPER)['hairtypecode'] == 143  # nothing saved


@pytest.mark.parametrize('kind,owner,wearer,column', [('boot', 'player', fakegame.KEEPER, 'shoetypecode'),
                                                      ('glove', 'player', fakegame.KEEPER, 'gkglovetypecode'),
                                                      ('ball', 'team', fakegame.TEAM, 'balltype')])
def test_gear_over_the_limit(tmp_path, kind, owner, wearer, column):
    """Boots, gloves and balls: any number in the project; the most used go in under the codes the game has free, the
    others' wearers get the game's most used one when the user picks it."""
    files = catalog.open_game(fakegame.build(str(tmp_path / 'game')))
    limit = patchlimits.LIMITS[kind]
    game = equipment.game_codes(files, kind)
    free = [c for c in limit.patch_codes() if c not in game]
    p = Project(str(tmp_path / 'p.sqlite'))
    mesh = None if kind == 'glove' else files.read(equipment.mesh_path(kind, game[0]))
    texture = fakegame.equipment_textures(kind, (1, 2, 3))
    codes = [c for c in equipment.CODES[kind] if c not in game][:len(free) + 1]
    assert codes[-1] > limit.high
    for code in codes:
        p.create(kind, code, fields={'name': f'A{code}'})
        p.set_equipment_files(kind, code, {'texture': texture, **({'mesh': mesh} if mesh else {})})
    used, unused = codes[-1], codes[-2]
    p.save(owner, wearer, None, {column: used})
    with pytest.raises(builder.BuildError) as e:
        builder.build(files, p, str(tmp_path / 'patch'), worker_count=1)
    assert e.value.code == 'patch_limit_over' and e.value.detail == kind

    fits = builder.limit_fits(files, p)
    assert fits[kind].over == [unused]  # the only one worn goes in, though its code does not fit in the field
    place = fits[kind].codes[used]
    assert place == unused  # the code left free
    fitted = patchlimits.apply(p.visible(), fits, [f'{kind}:substitute'])
    assert fitted.created(kind) == free and fitted.fields(kind, place)['name'] == f'A{used}'
    out = str(tmp_path / 'patch')
    summary = builder.build(files, p, out, worker_count=1, actions=[f'{kind}:substitute'])
    assert summary['equipment'] == {kind: len(free)}
    assert os.path.isfile(os.path.join(out, *equipment.texture_path(kind, place).split('/')))
    assert not os.path.exists(os.path.join(out, *equipment.texture_path(kind, used).split('/')))
    with open(os.path.join(out, 'data', 'loc', 'eng_us.db'), 'rb') as f:
        assert LanguageStrings(f.read()).get(equipment.NAME_STRING[kind].format(place)) == f'A{used}'
    assert _row(out, owner, wearer)[column] == place

    p.save(owner, wearer, None, {column: unused})  # worn and hidden: the game's most used
    p.set_hidden(kind, unused, True)
    builder.build(files, p, out, worker_count=1)
    assert _row(out, owner, wearer)[column] == game[0]
    assert p.fields(owner, wearer)[column] == unused  # nothing saved


def _row(patch_dir, owner, oid):
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db-meta.xml'), 'rb') as f:
        meta = t3db.load_meta(f.read())
    with open(os.path.join(patch_dir, 'data', 'db', 'fifa_ng_db.db'), 'rb') as f:
        rows = t3db.read_tables(f.read(), meta)[f'{owner}s']['rows']
    return next(r for r in rows if r[f'{owner}id'] == oid)

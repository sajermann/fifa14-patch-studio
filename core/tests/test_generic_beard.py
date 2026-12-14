"""The generic beards as items of the screen Beards (kind 'beard'): one skin file per combination of eyebrow, sideburns,
beard color, skin type and tone (f14mod.genericparts), kept by imports, written at the game's generic face paths and
fitted into the codes the database's facialhairtypecode holds (f14mod.patchlimits: 1-15, the game has 0-7)."""
import os

import fakegame
import pytest

from f14mod import builder, catalog, equipment, genericparts, patchlimits
from f14mod.project import Project

BEARD = patchlimits.LIMITS['beard']
SKINS = {'0_0_0_0_4': b'BEARD SKIN 0_0_0_0_4', '2_0_3_1_8': b'BEARD SKIN 2_0_3_1_8'}


def _face(code: int, key: str) -> str:
    e, s, c, k, t = key.split('_')
    return f'data/sceneassets/faces/face_0_1_0_{e}_{s}_{c}_{code}_{k}_{t}_textures.rx3'


def test_a_beard_is_written_at_the_generic_face_paths_and_fills_the_sideburns_it_lacks(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('beard', 9, fields={'name': 'B09'})
    p.set_equipment_files('beard', 9, SKINS)
    kept = p.visible().generic_files()
    assert kept == {'beard': {9: SKINS}}
    paths = genericparts.game_paths(kept)
    assert paths[_face(9, '0_0_0_0_4')] == SKINS['0_0_0_0_4']
    assert paths[_face(9, '2_0_3_1_8')] == SKINS['2_0_3_1_8']
    # a patch's beard without sideburns: the game asks for sideburns 1 too (the skin without them)
    assert paths[_face(9, '0_1_0_0_4')] == SKINS['0_0_0_0_4']
    assert len(paths) == 4
    assert set(p.generic_kept()['beard']) == {9}


def test_hidden_beards_stay_out_of_the_patch_but_are_still_found_by_an_import(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('beard', 9, fields={'name': 'B09'})
    p.set_equipment_files('beard', 9, SKINS)
    p.set_hidden('beard', 9, True)
    assert p.visible().generic_files() == {'beard': {}}
    assert set(p.generic_kept()['beard']) == {9}


def test_an_import_keeps_a_beard_as_an_item_and_completes_the_skins_it_lacked(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    con = p.connect()
    try:
        p.keep_generic(con, 'beard', 9, {'0_0_0_0_4': SKINS['0_0_0_0_4']}, 'mark')
        assert p.complete_generic(con, 'beard', 9, {'0_0_0_0_4': b'OTHER', '2_0_3_1_8': SKINS['2_0_3_1_8']})
        con.commit()
    finally:
        con.close()
    assert p.created('beard') == [9]
    assert p.equipment_files('beard', 9) == SKINS  # the skin it had stays


def test_the_game_s_beards_are_its_codes_with_skins_and_never_free(tmp_path):
    files = catalog.open_game(fakegame.build_installed(str(tmp_path / 'game')))
    assert genericparts.game_codes(files, 'beard') == {0, 5}  # the fake game's two generic faces
    assert equipment.game_codes(files, 'beard') == [5]  # 0 = no beard: not an item
    assert 5 not in equipment.free_codes(files, 'beard')
    game = genericparts.beard_files(files, 5)
    assert genericparts.same_as_game(files, 'beard', 5, game)
    assert not genericparts.same_as_game(files, 'beard', 5, {k: v + b'x' for k, v in game.items()})
    assert genericparts.same_as_game(files, 'beard', 9, SKINS)  # the game has no files of it: nothing to compare


def test_the_build_writes_the_beards_under_free_codes_or_refuses_without_the_substitute(tmp_path):
    files = catalog.open_game(fakegame.build_installed(str(tmp_path / 'game')))
    game = set(equipment.game_codes(files, 'beard'))
    free = [c for c in BEARD.patch_codes() if c not in game]
    p = Project(str(tmp_path / 'p.sqlite'))
    codes = list(range(1000, 1000 + len(free) + 1))  # one more than the patch holds
    for code in codes:
        p.create('beard', code, fields={'name': f'B{code}'})
        p.set_equipment_files('beard', code, {'0_0_0_0_4': b'SKIN ' + str(code).encode()})
    p.save('player', fakegame.KEEPER, None, {'facialhairtypecode': codes[0]})
    with pytest.raises(builder.BuildError) as e:
        builder.build(files, p, str(tmp_path / 'patch'))
    assert e.value.code == 'patch_limit_over'
    fits = builder.limit_fits(files, p)
    assert len(fits['beard'].over) == 1 and fits['beard'].substitute in game
    builder.build(files, p, str(tmp_path / 'patch'), actions=['beard:substitute'])
    written = [c for c in free if os.path.isfile(os.path.join(str(tmp_path / 'patch'),
                                                              *_face(c, '0_0_0_0_4').split('/')))]
    assert written == free  # every free code holds one of the project's beards
    assert p.fields('player', fakegame.KEEPER)['facialhairtypecode'] == codes[0]  # nothing saved

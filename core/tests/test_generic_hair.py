"""The generic hair as items of the screen Hair (kind 'hair', f14mod.project schema 20) and its patch limit (codes
1-127 of the database's hairtypecode; the items left out become the game's closest hair, f14mod.patchlimits)."""
import os
import sqlite3

import fakegame
import pytest

from f14mod import builder, catalog, equipment, genericparts, patchlimits
from f14mod.project import SCHEMA_VERSION, Project

HAIR = patchlimits.LIMITS['hair']
FILES = {'mesh': b'HAIR MESH 01', 'texture': b'HAIR TEX 01', 'lod': b'HAIR LOD 01'}


def _schema_19_with_hair(path: str) -> None:
    """A project as schema 19 left it: hair 125 a package brought, kept in generic_files (model, texture, lod)."""
    p = Project(path)
    con = p.connect()
    try:
        for name, data in (('hair', FILES['mesh']), ('hair_textures', FILES['texture']), ('hairlod', FILES['lod'])):
            rel, size, dig = p.files.put('generic', data, '.rx3')
            con.execute('INSERT INTO generic_files (part, code, name, file, size, digest, part_digest) '
                        "VALUES ('hair', 125, ?, ?, ?, ?, 'mark')", (name, rel, size, dig))
        con.execute("UPDATE meta SET value = '19' WHERE key = 'schema'")
        con.commit()
    finally:
        con.close()


def test_the_hair_an_older_project_kept_becomes_items_of_its_own(tmp_path):
    path = os.path.join(tmp_path, 'old.sqlite')
    _schema_19_with_hair(path)
    p = Project(path)  # opening converts it
    assert p.created('hair') == [125]
    assert p.equipment_files('hair', 125) == FILES
    assert p.generic_files() == {'hair': {125: {'hair': FILES['mesh'], 'hair_textures': FILES['texture'],
                                                'hairlod': FILES['lod']}}}
    assert set(p.generic_kept()['hair']) == {125}
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT COUNT(*) FROM generic_files WHERE part = 'hair'").fetchone()[0] == 0
        assert con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()[0] == str(SCHEMA_VERSION)
    finally:
        con.close()


def test_the_lod_is_optional_but_the_model_and_texture_are_not(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('hair', 200, fields={'name': 'H01'})
    p.set_equipment_files('hair', 200, {'texture': FILES['texture']})
    assert p.visible().generic_files() == {}  # no model yet: out of the patch
    assert 'hair' not in p.generic_kept()
    p.set_equipment_files('hair', 200, {'mesh': FILES['mesh']})
    assert p.visible().generic_files() == {'hair': {200: {'hair': FILES['mesh'], 'hair_textures': FILES['texture']}}}
    assert set(p.generic_kept()['hair']) == {200}
    paths = genericparts.game_paths(p.visible().generic_files())
    assert paths == {'data/sceneassets/hair/hair_200_1_0.rx3': FILES['mesh'],
                     'data/sceneassets/hair/hair_200_1_textures.rx3': FILES['texture']}


def test_hidden_hair_stays_out_of_the_patch_but_is_still_found_by_an_import(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('hair', 200, fields={'name': 'H01'})
    p.set_equipment_files('hair', 200, FILES)
    p.set_hidden('hair', 200, True)
    assert p.visible().generic_files() == {'hair': {}}
    assert set(p.generic_kept()['hair']) == {200}


def test_an_import_keeps_a_hair_as_an_item(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    con = p.connect()
    try:
        p.keep_generic(con, 'hair', 300, {'hair': FILES['mesh'], 'hair_textures': FILES['texture']}, 'mark')
        con.commit()
    finally:
        con.close()
    assert p.created('hair') == [300]
    assert p.equipment_files('hair', 300) == {'mesh': FILES['mesh'], 'texture': FILES['texture']}


def test_items_left_out_get_the_game_s_closest_hair():
    # the game uses 1-125: free 126, 127; three items, the least used is left out
    closest = {500: 7, 501: 9, 502: 11}
    f = patchlimits.fit(HAIR, range(1, 126), [500, 501, 502], {500: 3, 501: 2, 502: 1, 40: 90},
                        nearest=closest.get)
    assert f.codes == {500: 126, 501: 127} and f.over == [502]
    assert f.mapping(substitute=True) == {500: 126, 501: 127, 502: 11}  # not the most used (40)
    assert f.as_dict()['substitutes'] == {'502': 11} and f.as_dict()['rule'] == 'nearest'


def test_the_fitted_project_rewrites_the_hair_of_a_filled_real_face(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('hair', 500, fields={'name': 'H01'})
    p.set_equipment_files('hair', 500, FILES)
    p.save('player', fakegame.KEEPER, None, {'hairtypecode': 500})
    p.save('player', 8004, None, {'face': {'source': 'pack', 'pack': 'x', 'id': 1, 'fill': {'hair': 500}}})
    p.save('player', 8005, None, {'face': {'source': 'pack', 'pack': 'x', 'id': 2, 'fill': {'hairlod': 500}}})
    fits = {'hair': patchlimits.fit(HAIR, range(1, 127), [500], {500: 3}, p.created('hair'))}
    fitted = patchlimits.apply(p.visible(), fits)
    assert fitted.fields('player', fakegame.KEEPER)['hairtypecode'] == 127
    assert fitted.fields('player', 8004)['face']['fill'] == {'hair': 127}
    assert fitted.fields('player', 8005)['face']['fill'] == {'hairlod': 127}
    assert set(fitted.generic_files()['hair']) == {127}


def test_a_new_hair_never_takes_a_code_the_game_has_files_of(tmp_path):
    installed = fakegame.build_installed(str(tmp_path / 'game'))
    files = catalog.open_game(installed)
    assert fakegame.GENERIC_HAIR in equipment.game_codes(files, 'hair')
    assert fakegame.GENERIC_HAIR not in equipment.free_codes(files, 'hair')


def test_the_build_writes_the_hair_under_a_free_code_or_refuses_without_the_substitute(tmp_path):
    installed = fakegame.build_installed(str(tmp_path / 'game'))
    files = catalog.open_game(installed)
    game = set(equipment.game_codes(files, 'hair'))
    free = [c for c in HAIR.patch_codes() if c not in game]
    p = Project(str(tmp_path / 'p.sqlite'))
    codes = list(range(1000, 1000 + len(free) + 1))  # one more than the patch holds
    for code in codes:
        p.create('hair', code, fields={'name': f'H{code}'})
        p.set_equipment_files('hair', code, {'mesh': fakegame.mesh_rx3('player_hair_kk_alphaA', normals=True)
                                             + code.to_bytes(4, 'little'), 'texture': fakegame.hair_textures_rx3()})
    p.save('player', fakegame.KEEPER, None, {'hairtypecode': codes[0]})
    with pytest.raises(builder.BuildError) as e:
        builder.build(files, p, str(tmp_path / 'patch'))
    assert e.value.code == 'patch_limit_over'
    fits = builder.limit_fits(files, p)
    assert len(fits['hair'].over) == 1 and fits['hair'].substitutes[fits['hair'].over[0]] in game
    builder.build(files, p, str(tmp_path / 'patch'), actions=['hair:substitute'])
    written = [c for c in free if os.path.isfile(os.path.join(
        str(tmp_path / 'patch'), *equipment.mesh_path('hair', c).split('/')))]
    assert written == free  # every free code holds one of the project's hair
    assert p.fields('player', fakegame.KEEPER)['hairtypecode'] == codes[0]  # nothing saved


def test_the_same_hair_with_or_without_its_lod_is_the_same_hair():
    model, textures = fakegame.mesh_rx3('player_hair_kk_alphaA', normals=True), fakegame.hair_textures_rx3()
    whole = {'hair': model, 'hair_textures': textures}
    assert genericparts.digest('hair', whole) == genericparts.digest('hair', {**whole, 'hairlod': b'LOD'})
    assert genericparts.digest('hair', whole) != genericparts.digest('hair', {**whole, 'hair': model + b'x'})


def test_a_package_s_hair_drawn_differently_from_the_game_s_of_its_code_is_not_the_game_s(tmp_path):
    files = catalog.open_game(fakegame.build_installed(str(tmp_path / 'game')))
    code = fakegame.GENERIC_HAIR
    game = {k: files.read(p) for k, p in genericparts.paths('hair', code).items()}
    assert genericparts.same_as_game(files, 'hair', code, game)
    assert not genericparts.same_as_game(files, 'hair', code, {**game, 'hair': game['hair'] + b'x'})


def test_an_import_completes_the_lod_the_project_s_same_hair_lacked(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('hair', 300, fields={'name': 'H01'})
    p.set_equipment_files('hair', 300, {'mesh': FILES['mesh'], 'texture': FILES['texture']})
    con = p.connect()
    try:
        assert p.complete_generic(con, 'hair', 300, {'hair': b'OTHER', 'hair_textures': b'OTHER',
                                                     'hairlod': FILES['lod']})
        con.commit()
    finally:
        con.close()
    assert p.equipment_files('hair', 300) == FILES  # the model and texture it had stay

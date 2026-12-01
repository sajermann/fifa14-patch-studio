"""The generic eyes as items of the screen Eyes (kind 'eyes', f14mod.project schema 19)."""
import os
import sqlite3

from f14mod import genericparts
from f14mod.project import SCHEMA_VERSION, Project


def _schema_18_with_eyes(path: str) -> None:
    """A project as schema 18 left it: eyes 8 a package brought, kept in generic_files."""
    p = Project(path)
    con = p.connect()
    try:
        rel, size, dig = p.files.put('generic', b'EYES P01', '.rx3')
        con.execute('INSERT INTO generic_files (part, code, name, file, size, digest, part_digest) '
                    "VALUES ('eyes', 8, 'eyes', ?, ?, ?, 'mark')", (rel, size, dig))
        con.execute("UPDATE meta SET value = '18' WHERE key = 'schema'")
        con.commit()
    finally:
        con.close()


def test_the_eyes_an_older_project_kept_become_items_of_their_own(tmp_path):
    path = os.path.join(tmp_path, 'old.sqlite')
    _schema_18_with_eyes(path)
    p = Project(path)  # opening converts it
    assert p.created('eyes') == [8]
    assert p.equipment_files('eyes', 8) == {'texture': b'EYES P01'}
    assert p.generic_files() == {'eyes': {8: {'eyes': b'EYES P01'}}}
    assert set(p.generic_kept()['eyes']) == {8}
    con = sqlite3.connect(path)
    try:
        assert con.execute("SELECT COUNT(*) FROM generic_files WHERE part = 'eyes'").fetchone()[0] == 0
        assert con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()[0] == str(SCHEMA_VERSION)
    finally:
        con.close()


def test_hidden_eyes_stay_out_of_the_patch_but_are_still_found_by_an_import(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('eyes', 8, fields={'name': 'A01'})
    p.set_equipment_files('eyes', 8, {'texture': b'EYES P01'})
    assert p.visible().generic_files() == {'eyes': {8: {'eyes': b'EYES P01'}}}
    p.set_hidden('eyes', 8, True)
    assert p.visible().generic_files() == {'eyes': {}}
    assert set(p.generic_kept()['eyes']) == {8}  # the same eyes imported again take code 8, not a new one


def test_eyes_without_their_texture_are_not_written(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('eyes', 8, fields={'name': 'A01'})
    assert p.visible().generic_files() == {} and 'eyes' not in p.generic_kept()


def test_the_game_s_eyes_given_a_new_file_are_written_at_the_game_s_path(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.set_equipment_files('eyes', 3, {'texture': b'EYES P01'})
    paths = genericparts.game_paths(p.visible().generic_files())
    assert paths == {'data/sceneassets/heads/eyes_3_1_textures.rx3': b'EYES P01'}

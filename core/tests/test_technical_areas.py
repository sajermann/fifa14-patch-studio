"""Where the coaches stand: the game's attribute database read and written, and which areas each stadium takes."""
import json
import os
import struct

import fakegame
import pytest

from f14mod import attribdb, builder, catalog, fields, stadium_files, technical_areas
from f14mod.project import Project

NEW = 266
OF_3 = {'home': [1880, -3560, 800, -4150], 'away': [-800, -3620, -1880, -4150],
        'warmup_home': [4500, -3600, 2200, -4150], 'warmup_away': [-2200, -3620, -4500, -4150]}
SCENE = {'data/sceneassets/stadium/stadium_#.rx3': b'S01'}


def _chunk(tag, body):
    body += bytes(-(8 + len(body)) % 16)
    return tag[::-1] + struct.pack('<I', 8 + len(body)) + body


def database(stadiums, empty=()):
    """A small attribute database: the class, one collection per stadium ({id: areas}), and the ones without areas."""
    start = 0x40  # Vers, StrN and DepN before it
    kind, name = attribdb.hash64(attribdb.COLLECTION_TYPE), attribdb.hash64(attribdb.CLASS)
    data = struct.pack('<QII', name, len(stadiums) + len(empty), 160) + bytes(8 + 16)
    entries = [(name, attribdb.hash64('Attrib::ClassLoadData'), 0x28, start + 8)]
    pointers, binary = b'', bytearray(b'Attrib::Type\0\0\0\0')
    for sid, areas in [*stadiums.items(), *((s, {}) for s in empty)]:
        at = start + 8 + len(data)
        entries.append((attribdb.hash64(f'{attribdb.CLASS}/stadium_{sid}'), kind, 0x40 + 16 * len(areas), at))
        data += struct.pack('<QQQIIIHHQ', attribdb.hash64(f'stadium_{sid}'), name, attribdb.hash64('stadium'),
                            len(areas), 0, len(areas), 1, 2 if areas else 0, 0)
        if areas:
            data += bytes(16)
        for i, area in enumerate(areas):
            pointers += struct.pack('<IHHII', at + 0x48 + 16 * i, 3, 1, len(binary), 0)
            binary += struct.pack('<4f', *areas[area])
            data += struct.pack('<QQ', attribdb.AREAS[area], 0)
    exports = struct.pack('<II', len(entries), 0) + b''.join(struct.pack('<QQII', *e) for e in entries)
    head = _chunk(b'Vers', bytes(8)) + _chunk(b'StrN', bytes(8)) + _chunk(b'DepN', bytes(24))
    assert len(head) == start
    return (head + _chunk(b'DatN', data) + _chunk(b'ExpN', exports) + _chunk(b'PtrN', pointers + bytes(24))
            + _chunk(b'EndC', bytes(8))), bytes(binary)


class Game:
    """The files the areas are read from: stadium 3 has its own, 7 an empty collection."""

    def __init__(self, scenes=()):
        self.files = dict(scenes)
        self.files[attribdb.VLT], self.files[attribdb.BIN] = database({3: OF_3}, empty=[7])

    def read(self, path):
        return self.files.get(path)


def _areas(files):
    return attribdb.stadium_areas(files[attribdb.VLT], files[attribdb.BIN], range(512))


@pytest.fixture
def project(tmp_path):
    return Project(str(tmp_path / 'project.sqlite'))


def test_database_read_and_written():
    vlt, binary = database({3: OF_3}, empty=[7])
    assert attribdb.stadium_areas(vlt, binary, range(512)) == {3: OF_3}
    other = {a: [v + 1 for v in r] for a, r in OF_3.items()}
    many = {sid: other for sid in (3, 7, *range(NEW, 512))}  # as many as fit: changed, empty and new
    new_vlt, new_binary = attribdb.with_areas(vlt, binary, many)
    assert attribdb.stadium_areas(new_vlt, new_binary, range(512)) == many
    assert new_binary.startswith(binary)
    entries, name = attribdb.exports(new_vlt), attribdb.hash64(attribdb.CLASS)
    assert set(attribdb.exports(vlt)) < set(entries)
    assert struct.unpack_from('<I', new_vlt, entries[name][2] + 8)[0] > len(many)  # room for them
    assert all(pos % 16 == 0 and size % 16 == 0 for pos, size in attribdb.chunks(new_vlt).values())
    for bad in (b'', vlt[:-4], vlt[:200]):
        with pytest.raises(attribdb.AttribDbError):
            attribdb.stadium_areas(bad, binary, [3])
    with pytest.raises(attribdb.AttribDbError):
        attribdb.stadium_areas(vlt, binary[:20], [3])


def test_which_areas_a_stadium_takes(project):
    game = Game({'data/sceneassets/stadium/stadium_3.rx3': b'S01', 'data/sceneassets/stadium/stadium_7.rx3': b'S07'})
    none = (None, None, None)
    assert technical_areas.patch(game, project) == {}
    assert technical_areas.current(game, project, 3) == (OF_3, 'game', None)
    assert technical_areas.current(game, project, 7) == none

    project.create('stadium', NEW)
    project.set_stadium_source(NEW, 3)  # a copy without a 3D of its own
    assert technical_areas.current(game, project, NEW) == (OF_3, 'copy', 3)
    assert _areas(technical_areas.patch(game, project)) == {3: OF_3, NEW: OF_3}
    for scene in (b'other', b'S01'):  # a 3D that came without areas stays without them, even the game's
        project.set_stadium_scene(NEW, {'data/sceneassets/stadium/stadium_#.rx3': scene})
        assert technical_areas.current(game, project, NEW) == none
        assert technical_areas.patch(game, project) == {}
    odd = {**OF_3, 'home': [500, -100, 100, -9000]}  # wrong ones go as they came
    project.set_stadium_scene(NEW, {**SCENE, technical_areas.SETTINGS: json.dumps(odd).encode()})
    assert technical_areas.current(game, project, NEW) == (odd, 'package', None)
    assert _areas(technical_areas.patch(game, project)) == {3: OF_3, NEW: odd}

    own = [900, -3500, 600, -3650, 300, -3500, 100, -3650]
    project.save('stadium', NEW, {}, {technical_areas.FIELD: own})
    project.save('stadium', 7, {}, {technical_areas.FIELD: own})
    found = _areas(technical_areas.patch(game, project))
    assert found[NEW] == {**odd, 'home': own[:4], 'away': own[4:]} and found[3] == OF_3
    assert found[7]['away'] == own[4:]
    project.set_stadium_scene(NEW, {**SCENE, technical_areas.SETTINGS: b'{"home": [1]}'})  # damaged: not used
    assert technical_areas.current(game, project, NEW) == none
    assert technical_areas.patch(type('Old', (), {'read': lambda self, p: None})(), project) == {}


def test_areas_proposed(project):
    game = Game({'data/sceneassets/stadium/stadium_3.rx3': b'S01'})
    project.create('stadium', NEW)
    project.set_stadium_source(NEW, 3)
    project.set_stadium_scene(NEW, SCENE)  # the very same 3D as the game's stadium 3
    assert technical_areas.automatic(game, project, NEW) == (OF_3, 'game')
    project.set_stadium_scene(NEW, {'data/sceneassets/stadium/stadium_#.rx3': b'other'})
    assert technical_areas.automatic(game, project, NEW) == (technical_areas.DEFAULT, 'default')
    near, _ = technical_areas.automatic(game, project, NEW, [0, 0, 0, 3900, 0] * 2)  # the benches on the other side
    assert near['home'][1] > near['home'][3] > 3400 and near['home'][0] == technical_areas.DEFAULT['home'][0]


def test_field_is_checked():
    def clean(value):
        return fields.clean('stadium', {technical_areas.FIELD: value}, {}).get(technical_areas.FIELD)
    assert clean([600, -3700, 900, -3500, 300, 3500, 100, 3650]) == [900, -3500, 600, -3700, 300, 3650, 100, 3500]
    assert clean([900, -3300, 890, -9000, 0, 0, 0, 0]) == [900, -3300, 890, -9000, 0, 0, 0, 0]  # odd, but as it came
    assert clean(None) is None
    for bad in ([1, 2], 'x', [float('nan')] * 8, [10 ** 6] * 8, [True] * 8):
        with pytest.raises(fields.FieldError):
            clean(bad)


def test_patch_has_the_areas(tmp_path, project):
    """Written by the build, as loose files the game reads instead of the archive's."""
    installed = fakegame.build_installed(str(tmp_path))
    vlt, binary = database({3: OF_3})
    folder = os.path.join(catalog.open_game(installed).root, 'data', 'attribdb2')
    os.makedirs(folder, exist_ok=True)
    for name, data in (('attribdb.vlt', vlt), ('attribdb.bin', binary)):
        with open(os.path.join(folder, name), 'wb') as f:
            f.write(data)
    own = [900, -3500, 600, -3650, 300, -3500, 100, -3650]
    project.save('stadium', 3, {}, {technical_areas.FIELD: own})
    patch_dir = str(tmp_path / 'patch')
    builder.build(catalog.open_game(installed), project, patch_dir)
    files = {}
    for path in (attribdb.VLT, attribdb.BIN):
        with open(os.path.join(patch_dir, *path.split('/')), 'rb') as f:
            files[path] = f.read()
    assert _areas(files) == {3: {**OF_3, 'home': own[:4], 'away': own[4:]}}


def test_settings_are_not_game_files(project):
    project.set_stadium_scene(3, {**SCENE, technical_areas.SETTINGS: b'{}', stadium_files.LIGHTING: b'{}'})
    assert list(stadium_files.game_stadium_files(Game(), project, 3)) == ['data/sceneassets/stadium/stadium_3.rx3']

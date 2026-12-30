"""Where the substitutes sit: the markers of a stadium's scene read, moved and added, and the places proposed."""
import struct

import pytest

from f14mod import bench_seats, fields, rx3mesh, stadium_files
from f14mod.project import Project
from fakebench import FRONT, markers, scene

Z = -FRONT + bench_seats.FRONT_GAP
RIGHT = [-700, -600, -500, Z, 0, 500, 600, 700, Z, 0]
SCENE = stadium_files.SCENE.replace('{id}', '#')
NEW = 266


def _all(data):
    return bench_seats._markers(data)  # noqa: SLF001


def _others(data):
    """Every section but the markers and the names, with its bytes."""
    return [(kind, data[off:off + size]) for kind, off, size, _ in bench_seats._table(data)  # noqa: SLF001
            if kind not in (bench_seats.MARKER, bench_seats.NAMES)]


def test_the_markers_are_read_and_moved():
    data = scene(markers(z=-4200, y=30))
    now = [-700, -600, -500, -4200, 30, 500, 600, 700, -4200, 30]
    assert bench_seats.read(data) == now
    assert bench_seats.write(data, now) == data
    moved = bench_seats.write(data, RIGHT)
    assert bench_seats.read(moved) == RIGHT and len(moved) == len(data) and _others(moved) == _others(data)
    assert [p for _, p in _all(moved)['home']] == [(-600, 0, Z), (-500, 0, Z), (-700, 0, Z), (-800, 0, Z)]


@pytest.mark.parametrize('some', [(), markers()[:4], markers()[:1] + markers()[4:6]])
def test_missing_markers_are_added(some):
    data = scene(some)
    assert bench_seats.read(data) is None or len(some) == 3
    new = bench_seats.write(data, RIGHT)
    assert bench_seats.read(new) == RIGHT and _others(new) == _others(data)
    assert struct.unpack_from('<I', new, 8)[0] == len(new)
    table = bench_seats._table(new)  # noqa: SLF001
    assert all(off % 16 == 0 for _, off, _, _ in table)
    assert all(a[1] + a[2] == b[1] for a, b in zip(table, table[1:]))
    assert rx3mesh.meshes(new) == rx3mesh.meshes(data)
    assert all(len(v) >= 3 for v in _all(new).values())


def test_places_proposed():
    assert bench_seats.find(scene()) == RIGHT  # no markers: the chairs
    assert bench_seats.find(scene(markers(z=-4200))) == RIGHT  # off the chairs: brought to them
    good = scene(markers(z=Z - 3, y=2))
    assert bench_seats.find(good) == bench_seats.read(good)  # already in front of them
    assert bench_seats.find(scene(chairs=False)) is None
    for bad in (b'', b'S01', scene()[:200]):
        assert bench_seats.read(bad) is None and bench_seats.find(bad) is None
        with pytest.raises(ValueError):
            bench_seats.write(bad, RIGHT)


def test_the_long_rows_are_the_benches_not_the_officials():
    """Two sunken rows of twelve chairs far out, and three chairs on each side of the halfway line."""
    rows = [(side * x, -26) for side in (-1, 1) for x in (*range(300, 501, 70), *range(1200, 2000, 70))]
    found = bench_seats.find(scene(rows=rows))
    assert all(-2000 < x < -1200 for x in found[:3]) and all(1200 < x < 2000 for x in found[5:8])
    assert found[4] == found[9] == -26 - bench_seats.SEAT_HEIGHT


def test_field_is_checked():
    def clean(value):
        return fields.clean('stadium', {bench_seats.FIELD: value}, {}).get(bench_seats.FIELD)
    assert clean([-500, -700, -600.4, *RIGHT[3:]]) == RIGHT
    assert clean(None) is None
    for bad in ([1], 'x', [float('nan'), *RIGHT[1:]], [True, *RIGHT[1:]], [10 ** 6, *RIGHT[1:]]):
        with pytest.raises(fields.FieldError):
            clean(bad)


def test_the_patch_has_the_users_places(tmp_path):
    project = Project(str(tmp_path / 'project.sqlite'))
    path = stadium_files.SCENE.format(id=3)

    class Game:
        def read(self, p):
            return scene(markers(z=-4200)) if p == path else None
    assert stadium_files.game_stadium_files(Game(), project, 3) == {}
    project.save('stadium', 3, {}, {bench_seats.FIELD: RIGHT})
    out = stadium_files.game_stadium_files(Game(), project, 3)
    assert list(out) == [path] and bench_seats.read(out[path]) == RIGHT

    project.create('stadium', NEW)
    project.set_stadium_source(NEW, 3)
    for own in (scene(markers(z=-4200)), scene()):
        project.set_stadium_scene(NEW, {SCENE: own})
        project.save('stadium', NEW, {}, {})
        kept = stadium_files.patch_files(Game(), project, NEW)[stadium_files.SCENE.format(id=NEW)]
        assert kept.read() == own  # nothing set: as it came
        project.save('stadium', NEW, {}, {bench_seats.FIELD: RIGHT})
        assert bench_seats.read(stadium_files.patch_files(Game(), project, NEW)[stadium_files.SCENE.format(id=NEW)]) == RIGHT
    project.set_stadium_scene(NEW, {SCENE: b'not a scene'})
    assert stadium_files.patch_files(Game(), project, NEW)[stadium_files.SCENE.format(id=NEW)].read() == b'not a scene'

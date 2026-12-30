"""The coaches' areas read from the dashed lines on the ground of a stadium's 3D."""
import numpy as np
import pytest

from f14mod import coach_lines, stadium_files, technical_areas


def lines(*areas, side=-1, front=3500, back=3900) -> np.ndarray:
    """Points of dashed areas [(left, right)]: the front line and the two sides of each."""
    out = []
    for left, right in areas:
        out += [(x, side * front) for x in range(left, right + 1, 4) if x // 40 % 2 == 0]
        out += [(x + w, side * z) for x in (left, right) for w in (0, 5)
                for z in range(front, back + 1, 4) if (z - front) // 40 % 2 == 0]
    return np.asarray(out, dtype=float)


@pytest.fixture
def painted(monkeypatch):
    def use(*meshes):
        monkeypatch.setattr(coach_lines, '_paint', lambda scene, textures: list(meshes))
    return use


def near(found, expected):
    return found is not None and np.abs(np.asarray(found) - np.asarray(expected)).max() <= 12


def test_two_areas(painted):
    painted(lines((-200, 440), (770, 1410)))  # not symmetric: each stays where it is painted
    assert near(coach_lines.find(b'', b''), [[1380, -3530, 800, -3890], [410, -3530, -170, -3890]])
    painted(lines((-1600, -400)), lines((400, 1600)))  # a mesh for each
    assert near(coach_lines.find(b'', b''), [[1570, -3530, 430, -3890], [-430, -3530, -1570, -3890]])
    painted(lines((-900, 0), (0, 900)))  # the side between them is shared
    assert near(coach_lines.find(b'', b''), [[870, -3530, 30, -3890], [-30, -3530, -870, -3890]])


def test_the_side_and_the_depth_come_from_the_benches(painted):
    painted(lines((-900, -200), (200, 900), side=1, back=4900))
    found = coach_lines.find(b'', b'', 4000)
    assert [a[1] for a in found] == [3900, 3900] and near([[a[3]] for a in found], [[3530], [3530]])
    assert coach_lines.find(b'', b'', -4000) is None  # painted on the side without the benches
    far = coach_lines.find(b'', b'')
    assert abs(far[0][1] - far[0][3] - coach_lines.MAX_DEPTH) <= 1


def test_nothing_that_looks_like_two_areas(painted):
    for meshes in ((), (lines((-900, 900)),), (lines((-900, -500), (100, 1500)),), (lines((-300, -200), (200, 300)),)):
        painted(*meshes)
        assert coach_lines.find(b'', b'') is None


def test_the_texture_says_where_the_paint_is():
    alpha = np.zeros((10, 10), 'uint8')
    alpha[:, 5:] = 255  # the right half of the texture
    points = coach_lines._painted_points(np.array([[0, 0, -3500], [100, 0, -3500], [0, 0, -3600], [100, 0, -3600.]]),
                                         np.array([[0, 0], [1, 0], [0, 1], [1, 1.]]), np.array([[0, 1, 2], [1, 3, 2]]), alpha)
    assert len(points) and points[:, 0].min() >= 49 and points[:, 0].max() > 90


def test_a_damaged_scene_uses_the_default(tmp_path, monkeypatch):
    class Own:
        def __init__(self, *a):
            pass

        def read(self, path):
            return b'damaged'
    monkeypatch.setattr(stadium_files, 'CreatedStadiumFiles', Own)
    assert technical_areas._painted(None, None, 300, None) is None
    monkeypatch.setattr(coach_lines, 'find', lambda scene, textures, bench: [[900, bench, 500, -3900], [-500, -3500, -900, -3900]])
    found = technical_areas._painted(None, None, 300, [0, 0, 0, -4100, 0, 0, 0, 0, -4000, 0])
    assert found['home'][:2] == [900, -4000] and found['away'][0] == -500 and set(found) == set(technical_areas.DEFAULT)

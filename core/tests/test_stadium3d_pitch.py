"""The standard pitch and the paint on the ground of the stadium's 3D preview."""
import io

import numpy as np
from PIL import Image

from f14mod import stadium3d


def test_pitch_lines_are_where_the_games_are():
    points, indices = stadium3d._pitch_lines()
    assert indices.max() < len(points) and len(indices) % 3 == 0
    half = stadium3d.LINE / 2
    assert np.allclose([points[:, 0].min(), points[:, 0].max()], [-52.5 - half, 52.5 + half])
    assert np.allclose([points[:, 2].min(), points[:, 2].max()], [-34 - half, 34 + half])  # the sideline: 34 m


def test_the_coaches_area_is_drawn_as_strong_as_in_the_game():
    paint = np.zeros((8, 8, 4), 'uint8')
    paint[:, :, :3] = 240
    paint[2, :, 3] = 127  # a dashed line: half transparent in the file
    strong = np.asarray(stadium3d.marking(Image.fromarray(paint, 'RGBA')))
    assert strong[2, 0, 3] >= 254 and strong[0, 0, 3] == 0
    paint[:, :, :3] = 165  # a light grey one, and one that is almost not there
    assert np.asarray(stadium3d.marking(Image.fromarray(paint, 'RGBA')))[2, 0, 3] >= 254
    paint[2, :, 3] = 45
    assert np.asarray(stadium3d.marking(Image.fromarray(paint, 'RGBA')))[2, 0, 3] > 250
    drain = np.full((8, 8, 4), (20, 20, 20, 255), 'uint8')
    assert stadium3d.marking(Image.fromarray(drain, 'RGBA')) is None
    assert stadium3d.marking(Image.new('RGBA', (8, 8))) is None  # nothing to see


def test_grass_is_the_same_every_time():
    assert stadium3d._grass(True) == stadium3d._grass(True) != stadium3d._grass(False)
    assert Image.open(io.BytesIO(stadium3d._grass(True))).size == (256, 256)

"""Game patches of the Patches screen (Project.game_patches): the custom scoreboard (f14mod.overlays) and how it goes
into the patch."""
import os
import struct

import fakegame
import pytest

from f14mod import apt, builder, overlays
from f14mod.big import BigArchive
from f14mod.gamefs import GameFiles
from f14mod.project import Project, ProjectError


@pytest.fixture
def game(tmp_path):
    return fakegame.build(str(tmp_path / 'game'))


def test_game_patches_start_off_and_are_kept(tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    assert project.game_patches() == {'custom_scoreboard': False}
    project.save_game_patches({'custom_scoreboard': True})
    assert Project(str(tmp_path / 'p.sqlite')).game_patches() == {'custom_scoreboard': True}
    assert project.counts() == {'game_patch': 1}  # the Patches screen's count
    project.save_game_patches({'custom_scoreboard': False})
    assert project.game_patches() == {'custom_scoreboard': False} and project.counts() == {}
    with pytest.raises(ProjectError):
        project.save_game_patches({'unknown': True})


def test_cleared_project_has_the_patches_off(tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_game_patches({'custom_scoreboard': True})
    project.clear()
    assert project.game_patches() == {'custom_scoreboard': False}


def test_scoreboard_is_an_apt_archive_with_its_class(tmp_path):
    data = overlays.scoreboard()
    path = tmp_path / 'overlay.big'
    path.write_bytes(data)
    archive = BigArchive(str(path))
    assert data[:4] == b'BIG4' and {'0', '1', 'sg1', 'sg2'} <= set(archive.entries)
    movie = archive.read('0')
    assert movie.startswith(apt.APT_MAGIC)
    constants = archive.read('1')
    assert constants.startswith(apt.CONST_MAGIC)
    movie_at = struct.unpack_from('<I', constants, 20)[0]
    assert struct.unpack_from('<2I', movie, movie_at) == (apt.MOVIE, apt.SIG)
    for name in (b'game.overlays.overlay_minimal', b'mcClassOverlay', b'homeCrest', b'awayCrest', b'ImageLoader'):
        assert name in movie or name in constants
    assert overlays.scoreboard() == data  # the same bytes every build


def test_patch_gets_the_scoreboard_of_every_broadcast_style(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    files = GameFiles(game)
    off = str(tmp_path / 'off')
    assert 'game_patches' not in builder.build(files, project, off, worker_count=1)
    assert not os.path.exists(os.path.join(off, 'data', 'ui', 'game', 'overlays'))
    project.save_game_patches({'custom_scoreboard': True})
    out = str(tmp_path / 'patch')
    summary = builder.build(files, project, out, worker_count=1)
    assert summary['game_patches'] == ['custom_scoreboard']
    data = overlays.scoreboard()
    assert len(overlays.SCOREBOARD_PATHS) == 7
    for path in overlays.SCOREBOARD_PATHS:
        with open(os.path.join(out, *path.split('/')), 'rb') as f:
            assert f.read() == data

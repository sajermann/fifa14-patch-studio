"""The custom scoreboard setting and the broadcast files it adds to a build."""
import io
import os
import struct
from pathlib import Path

import fakegame
import pytest
from PIL import Image

from f14mod import adboards, apt, bh, broadcast, builder, cards, closeup, comparisons, crashlog, installer, name_bars, overlays, player_highlight, substitution
from f14mod.big import BigArchive
from f14mod.gamefs import GameFiles
from f14mod.project import Project, ProjectError

MATCH_OFF = {'more_substitutions': False, 'bigger_bench': False, 'background_sound': False}


@pytest.fixture
def game(tmp_path):
    return fakegame.build(str(tmp_path / 'game'))


def test_game_patches_start_off_and_are_kept(tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    assert project.game_patches() == {'custom_scoreboard': False, 'close_up_heads': False, **MATCH_OFF, 'crash_log': False}
    project.save_game_patches({'custom_scoreboard': True})
    assert Project(str(tmp_path / 'p.sqlite')).game_patches() == {'custom_scoreboard': True, 'close_up_heads': False, **MATCH_OFF, 'crash_log': False}
    assert project.counts() == {'game_patch': 1}  # the Patches screen's count
    project.save_game_patches({'custom_scoreboard': False})
    assert project.game_patches() == {'custom_scoreboard': False, 'close_up_heads': False, **MATCH_OFF, 'crash_log': False} and project.counts() == {}
    with pytest.raises(ProjectError):
        project.save_game_patches({'unknown': True})


def test_cleared_project_has_the_patches_off(tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_game_patches({'custom_scoreboard': True})
    project.clear()
    assert project.game_patches() == {'custom_scoreboard': False, 'close_up_heads': False, **MATCH_OFF, 'crash_log': False}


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


def test_substitution_swaps_the_rows_and_fades_the_photos_in_both_layouts(tmp_path):
    path = tmp_path / 'overlay.big'
    path.write_bytes(substitution.overlay())
    archive = BigArchive(str(path))
    movie, constants = archive.read('0'), archive.read('1')

    def words(offset, count):
        return struct.unpack_from(f'<{count}I', movie, offset)

    movie_at, = struct.unpack_from('<I', constants, 20)
    count, table = words(movie_at + 28, 2)
    characters = words(table, count)
    timelines = [at for at in characters if at and words(at, 1) == (apt.SPRITE,) and words(at + 16, 1)[0] > 1]
    assert len(timelines) == 2  # one for each side of the screen

    def items(frames, frame):
        size, offsets = words(frames + frame * 8, 2)
        return words(offsets, size)

    for timeline, row_x in zip(timelines, (0, substitution.WIDTH)):
        frame_count, frames = words(timeline + 16, 2)
        assert frame_count == 59
        for frame, name in ((0, b'off\0'), (1, b'open\0')):
            label, = [at for at in items(frames, frame) if words(at, 1) == (2,)]
            _, string, flags, target = words(label, 4)
            assert movie[string:string + len(name)] == name
            assert (flags, target) == (0x00070000, frame)

        # Depths: the player leaving, the player coming in and their photos in the same order.
        for frame, heights, photo_alphas in ((0, [14, 30], [255, 0]), (frame_count - 1, [30, 14], [0, 255])):
            places = [at for at in items(frames, frame) if words(at, 1) == (3,)]
            assert [words(at + 8, 1)[0] for at in places] == [1, 2, 3, 4]
            assert [struct.unpack_from('<2f', movie, at + 32) for at in places[:2]] == [(row_x, y) for y in heights]
            assert [words(at + 40, 1)[0] >> 24 for at in places[2:]] == photo_alphas
            if frame == 0:
                assert all(words(characters[words(at + 12, 1)[0]], 1) == (apt.SPRITE,) for at in places)
            else:
                assert all(words(at + 4, 1)[0] & 1 and words(at + 12, 1) == (0xFFFFFFFF,) for at in places)


def test_custom_scoreboard_setting_builds_the_custom_broadcast_overlays(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    game_folder = Path(game) / 'Game'
    data1 = game_folder / 'data1.bh'
    untouched = 'data/ui/game/overlays/overlay_2003.big'
    families = ((overlays.SCOREBOARD_PATHS, overlays.scoreboard()), (cards.PATHS, cards.overlay()),
                (substitution.PATHS, substitution.overlay()),
                (comparisons.PATHS, comparisons.overlay()),
                (player_highlight.PATHS, player_highlight.overlay()),
                *(([path], name_bars.overlay(right)) for right, path in name_bars.PATHS.items()), *broadcast.overlays())
    paths = [path for family, _ in families for path in family]
    indexed = [*paths, untouched]
    fakegame.write_big(game_folder / 'data1.big', {path: b'original' for path in indexed})
    fakegame.write_bh(data1, indexed)
    original_index = data1.read_bytes()
    files = GameFiles(game)
    off = str(tmp_path / 'off')
    assert 'game_patches' not in builder.build(files, project, off, worker_count=1)
    assert not os.path.exists(os.path.join(off, 'data', 'ui', 'game', 'overlays'))
    assert not (Path(off) / data1.name).exists()
    project.save_game_patches({'custom_scoreboard': True})
    out = tmp_path / 'patch'
    summary = builder.build(files, project, str(out), worker_count=1)
    assert summary['game_patches'] == ['custom_scoreboard']
    assert [len(family) for family, _ in families] == [7, 8, 8, 8, 8, 1, 1, *[8] * 9]
    for family, payload in families:
        for path in family:
            assert (out / path).read_bytes() == payload
    assert set(summary['loose']) == set(paths)
    assert summary['indexes'] == {'data1.bh': 113}
    assert (out / data1.name).read_bytes() == bh.zero(original_index, range(len(paths)))
    assert data1.read_bytes() == original_index


@pytest.mark.parametrize('panel', broadcast.PANELS.values(), ids=lambda panel: panel.name)
def test_presentation_panel_is_an_apt_archive_with_its_class(panel, tmp_path):
    path = tmp_path / 'overlay.big'
    path.write_bytes(panel.overlay())
    archive = BigArchive(str(path))
    movie, constants = archive.read('0'), archive.read('1')
    assert {'sg1', 'sg2'} <= set(archive.entries) and movie.startswith(apt.APT_MAGIC) and constants.startswith(apt.CONST_MAGIC)
    for name in (panel.full.encode(), b'mcClassOverlay', b'gAnimator', b'signature'):
        assert name in movie or name in constants
    assert panel.overlay() == path.read_bytes()  # the same bytes every build
    assert len(panel.paths) == 8 and f'data/ui/game/overlays/overlay_{panel.family}.big' in panel.paths


def test_lineup_cuts_the_photos_to_a_disc():
    movie, *_ = broadcast.PANELS[18].build_movie()
    cuts = [(places, k) for kind in movie.chars if kind and kind[0] == 'sprite' for places in [kind[1]]
            for k, place in enumerate(places) if getattr(place, 'clip', None)]
    (places, k), = cuts
    assert places[k].clip == places[k + 1].depth and places[k + 1].name == 'face'
    disc = broadcast.kit.disc_geometry(58)
    assert struct.unpack_from('<I', disc)[0] == len(disc) == 0x60 + 32 * 3 * struct.unpack_from('<I', disc, 0x58)[0]


def test_panel_texture_keeps_the_outside_clear():
    art = broadcast.kit.plain_panel((256, 64), (7, 7, 240, 57))
    alpha = Image.open(io.BytesIO(broadcast.kit.texture_file(art))).convert('RGBA').getchannel('A')
    outside = alpha.crop((0, 0, 256, 5)), alpha.crop((243, 0, 256, 64))  # past the smoothed edge
    assert [part.getextrema() for part in outside] == [(0, 0), (0, 0)]
    low, high = alpha.crop((20, 12, 220, 52)).getextrema()
    assert overlays.FILL[3] - 1 <= low and high <= overlays.FILL[3]


def test_close_up_heads_go_at_the_end_of_the_stadium_script(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_game_patches({'close_up_heads': True})
    files, out = GameFiles(game), tmp_path / 'patch'
    original = files.read(closeup.SCRIPT)
    summary = builder.build(files, project, str(out), worker_count=1)
    assert summary['game_patches'] == ['close_up_heads'] and closeup.SCRIPT in summary['loose']
    script = (out / closeup.SCRIPT).read_bytes()
    assert script == original + '\r\n'.join([*closeup.LINES, '']).encode()
    assert closeup.script(script) == script  # once only
    # with the advertising boards, which change the same script
    project.set_adboard_link('team', fakegame.TEAM, adboards.game_boards(files)[0])
    builder.build(files, project, str(out), worker_count=1)
    both = (out / closeup.SCRIPT).read_text('latin-1')
    assert adboards.MARK in both and both.rstrip().endswith(closeup.LINES[-1])


def test_close_up_heads_need_a_readable_script():
    with pytest.raises(closeup.CloseUpError):
        closeup.script(b'EASF' + bytes(60))


def test_crash_log_goes_beside_the_executable_and_comes_out(game, tmp_path, monkeypatch):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_game_patches({'crash_log': True})
    out, game_folder = tmp_path / 'patch', Path(game) / 'Game'
    monkeypatch.setattr(crashlog, 'library', lambda: None)
    with pytest.raises(builder.BuildError) as error:
        builder.build(GameFiles(game), project, str(out), worker_count=1)
    assert error.value.code == 'crash_log_missing'
    monkeypatch.setattr(crashlog, 'library', lambda: b'crash log')
    summary = builder.build(GameFiles(game), project, str(out), worker_count=1)
    assert summary['game_patches'] == ['crash_log'] and (out / 'dinput8.dll').read_bytes() == b'crash log'
    installer.install(str(out), str(game_folder))
    assert (game_folder / 'dinput8.dll').read_bytes() == b'crash log'
    project.save_game_patches({'crash_log': False})
    builder.build(GameFiles(game), project, str(out), worker_count=1)
    (out / 'other.txt').write_text('an empty patch does not install')
    installer.install(str(out), str(game_folder))  # off: the next install takes it out
    assert not (game_folder / 'dinput8.dll').exists() and not (game_folder / 'f14_patches.ini').exists()


@pytest.mark.parametrize('on', [['more_substitutions'], ['bigger_bench'], ['background_sound'],
                                ['crash_log', 'more_substitutions', 'bigger_bench', 'background_sound']])
def test_match_options_are_switched_on_by_themselves(game, tmp_path, monkeypatch, on):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_game_patches({name: True for name in on})
    monkeypatch.setattr(crashlog, 'library', lambda: b'library')
    out = tmp_path / 'patch'
    summary = builder.build(GameFiles(game), project, str(out), worker_count=1)
    assert sorted(summary['game_patches']) == sorted(on) and (out / 'dinput8.dll').read_bytes() == b'library'
    lines = (out / 'f14_patches.ini').read_text().split()
    assert lines == ['[patches]'] + [f'{name}={int(name in on)}' for name in crashlog.OPTIONS]


def test_lineup_shows_a_bench_of_12():
    movie, *_ = broadcast.PANELS[18].build_movie()
    names = {place.name for kind in movie.chars if kind and kind[0] == 'sprite' for place in kind[1]}
    assert {f'row{i}' for i in range(23)} <= names and 'row23' not in names


@pytest.mark.skipif(crashlog.library() is None, reason='crash log library not built (tools/build_crashlog.py)')
def test_crash_log_library_is_32_bits_like_the_game():
    data = crashlog.library()
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    assert data[pe:pe + 4] == b'PE\0\0' and struct.unpack_from('<H', data, pe + 4)[0] == 0x14C

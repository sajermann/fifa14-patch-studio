"""The interface's pictures (f14mod.interface): what the game folder has, how the user's picture goes in and what the
patch gets (fake game with a few tiles and one background)."""
import io
import os
import struct

import fakegame
import numpy as np
import pytest
from PIL import Image

from f14mod import builder, images, interface
from f14mod.gamefs import GameFiles
from f14mod.project import Project

TILE = 'data/ui/imgassets/tiles/careerhub/tile_1_a01_med.dds'
BACKGROUND = 'data/ui/game/background/backgroundcareer.big'
MAIN_MENU = 'data/ui/game/background/backgroundfifa.big'
LOADING = 'data/fifarna/splash.fsh'
SHAPES = {'25': 1680, '28': 288, '31': 288, '34': 288, '38': 288}


def _dds(size) -> bytes:
    """A tile as the game's: clear until x 64, then a fade."""
    w, h = size
    img = Image.new('RGBA', size, (90, 90, 90, 0))
    if w > 64:
        alpha = np.zeros((h, w), np.uint8)
        alpha[:, 64:] = np.linspace(40, 255, w - 64).astype(np.uint8)
        img.putalpha(Image.fromarray(alpha))
    return images.dds(img)


def _background() -> bytes:
    entries = {'0': b'Apt Data' + bytes(32)}
    entries.update({name: bytes([7]) * size for name, size in SHAPES.items()})
    entries.update({'2': _dds((128, 128)), '24': _dds((128, 128))})
    return entries


@pytest.fixture
def game(tmp_path):
    root = fakegame.build(str(tmp_path / 'game'))

    def put(path, data):
        full = os.path.join(root, 'Game', *path.split('/'))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:
            f.write(data)

    put(TILE, _dds((512, 128)))
    put('data/ui/imgassets/tiles/careerhub/arrow_up.dds', _dds((128, 64)))  # not an item
    put('data/ui/imgassets/tiles/careerhub/tile_2_a02_sml.dds', _dds((16, 16)))  # an icon
    put('data/ui/imgassets/tiles/careerhub/countryshapes/c1.dds', _dds((512, 256)))
    put('data/ui/imgassets/tiles/mainhub/tile_1_a03_lrg.dds', _dds((512, 256)))  # the Menus screen's
    put('data/ui/imgassets/cmintro/cmintro_1.dds', _dds((512, 512)))
    full = os.path.join(root, 'Game', *BACKGROUND.split('/'))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    fakegame.write_big(full, _background())
    fakegame.write_big(os.path.join(root, 'Game', *MAIN_MENU.split('/')), {'0': b'the main menu movie'})
    put(LOADING, b'EASF' + bytes(60))  # encrypted, as the game's
    return root


def _png(color, size=(800, 450)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'PNG')
    return buf.getvalue()


def test_catalog_lists_items_pictures_and_backgrounds(game):
    found = interface.catalog(GameFiles(game))
    assert [p.preview for p in found[:2]] == [False, True]
    assert [(p.group, p.slot, p.size) for p in found] == [
        ('backgrounds', LOADING, (1920, 1080)),
        ('backgrounds', MAIN_MENU, (1280, 720)),
        ('backgrounds', BACKGROUND, (1280, 720)),
        ('career', 'data/ui/imgassets/cmintro/cmintro_1.dds', (512, 512)),
        ('career', TILE, (512, 128)),
        ('countries', 'data/ui/imgassets/tiles/careerhub/countryshapes/c1.dds', (512, 256))]


def test_background_gets_the_picture_and_the_screen_shape(game):
    raw = GameFiles(game).read(BACKGROUND)
    made = images._big_entries(interface.patch_file(raw, BACKGROUND, _png((200, 0, 0))))
    before = images._big_entries(raw)
    assert list(made) == list(before) and made['0'] == before['0'] and made['2'] == before['2']
    texture = images.decode_dds(made['24'])
    assert texture.size == (2048, 1024) and texture.getpixel((2000, 1000))[0] > 150
    shape = made['25']
    value = lambda at: struct.unpack_from('<f', shape, at)[0]  # noqa: E731
    assert value(84) == pytest.approx(1.6) and value(96) == pytest.approx(127.4804, abs=1e-4)
    assert [value(at) for at in (132, 260, 292)] == [720] * 3
    assert [value(at) for at in (192, 224, 256)] == [1280] * 3
    assert shape[320:368] == before['25'][320:368] and not any(shape[368:592]) and not any(shape[1456:])
    for name in ('28', '31', '34', '38'):
        assert made[name][:64] == before[name][:64] and not any(made[name][64:])


def test_loading_screen_becomes_one_plain_picture(game):
    files = GameFiles(game)
    with pytest.raises(ValueError):
        interface.game_picture(files.read(LOADING), LOADING)
    made = interface.patch_file(files.read(LOADING), LOADING, _png((200, 0, 0)))
    assert made[:4] == b'SHPI' and len(made) == 48 + 1920 * 1080 // 2
    assert struct.unpack_from('<I', made, 4)[0] == len(made) and made[16:20] == b'fifa'
    assert struct.unpack_from('<IHH', made, 32) == (0x60 | (len(made) - 32) << 8, 1920, 1080)
    shown = interface.game_picture(made, LOADING)
    assert shown.size == (1920, 1080) and shown.getpixel((1900, 1060))[0] > 150


def test_main_menu_is_made_from_the_career_archive(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_interface({MAIN_MENU: _png((200, 0, 0))})
    out = str(tmp_path / 'patch')
    builder.build(GameFiles(game), project, out, worker_count=1)
    with open(os.path.join(out, *MAIN_MENU.split('/')), 'rb') as f:
        made = images._big_entries(f.read())
    assert made['2'] == _background()['2'] and images.decode_dds(made['24']).size == (2048, 1024)


def test_game_background_is_put_together_from_its_shape(game):
    """Each fill of the shape draws its texture's rectangle at its place on the screen."""
    shape = bytearray(1680)
    for base, corners in ((36, 128), *((s, s + 80) for s in interface.FILL_STARTS)):
        struct.pack_into('<I', shape, base + 36, 23 if base == 36 else 99)  # texture 24; the others are not there
        struct.pack_into('<6f', shape, base + 48, 1, 0, 0, 1, -100, 0)
        for i, point in enumerate(((100, 0), (228, 0), (228, 128), (228, 128), (100, 128), (100, 0))):
            struct.pack_into('<2f', shape, corners + 32 * i, *point)
    tmp = os.path.join(os.path.dirname(game), 'bg.big')
    fakegame.write_big(tmp, {'25': bytes(shape), '24': images.dds(Image.new('RGBA', (128, 128), (0, 200, 0, 255)))})
    with open(tmp, 'rb') as f:
        made = interface.game_picture(f.read(), BACKGROUND)
    assert made.size == (1280, 720) and made.getpixel((160, 60))[1] > 150
    assert made.getpixel((50, 60))[:3] == made.getpixel((300, 60))[:3] == interface.SKY


def test_patch_gets_the_replaced_pictures_and_restore_takes_them_out(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    files = GameFiles(game)
    project.save_interface({TILE: _png((200, 0, 0)), BACKGROUND: _png((0, 0, 200)),
                            'data/ui/imgassets/tiles/careerhub/tile_9_gone_med.dds': _png((1, 2, 3))})
    assert project.counts() == {'ui': 1}
    out = str(tmp_path / 'patch')
    summary = builder.build(files, project, out, worker_count=1)
    assert summary['interface'] == {'pictures': 2}  # the one this game does not have is left out
    with open(os.path.join(out, *TILE.split('/')), 'rb') as f:
        tile = images.decode_dds(f.read())
    assert tile.size == (512, 128) and tile.getpixel((400, 64))[0] > 150 and tile.getpixel((10, 64))[3] == 0
    assert os.path.exists(os.path.join(out, *BACKGROUND.split('/')))
    assert not os.path.exists(os.path.join(out, 'data', 'ui', 'imgassets', 'tiles', 'careerhub', 'tile_9_gone_med.dds'))
    project.save_interface({TILE: None})
    assert BACKGROUND in project.interface_pictures() and TILE not in project.interface_pictures()
    project.reset_interface()
    assert project.interface_pictures() == {} and project.counts() == {}
    again = str(tmp_path / 'again')
    assert 'interface' not in builder.build(files, project, again, worker_count=1)
    assert not os.path.exists(os.path.join(again, 'data', 'ui'))

"""Stadium dressing: the fallbacks in the stadium script, the transparent dressing and a stadium's own (fake game)."""
import io
import os

import fakegame
import pytest
from PIL import Image

from f14mod import builder, dressing, rx3
from f14mod.gamefs import GameFiles
from f14mod.project import Project

SCRIPT = os.path.join('data', 'fifarna', 'lua', 'assets', 'stadium.lua')
FOLDER = os.path.join('data', 'sceneassets', 'tournament')
GAME_STADIUM = 3  # a stadium of the fake game


@pytest.fixture
def game(tmp_path):
    return fakegame.build(str(tmp_path / 'game'))


def _png(color, size=(1024, 512)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'PNG')
    return buf.getvalue()


def _picture(path: str):
    with open(path, 'rb') as f:
        data = f.read()
    texture = rx3.textures(data)[0]
    return texture, rx3.to_image(data, texture).convert('RGBA')


def test_patch_without_stadiums_leaves_the_script_alone(game, tmp_path):
    out = str(tmp_path / 'patch')
    builder.build(GameFiles(game), Project(str(tmp_path / 'p.sqlite')), out, worker_count=1)
    assert not os.path.exists(os.path.join(out, SCRIPT)) and not os.path.exists(os.path.join(out, FOLDER))


def test_created_stadium_brings_the_fallbacks_and_the_transparent_dressing(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.create('stadium', 2000, names={'full': {'eng_us': 'A01 Arena'}})
    project.set_stadium_source(2000, GAME_STADIUM)
    out = str(tmp_path / 'patch')
    summary = builder.build(GameFiles(game), project, out, worker_count=1)
    assert 'dressings' not in summary  # no stadium with a dressing of the user's
    with open(os.path.join(out, SCRIPT), 'rb') as f:
        script = f.read().decode()
    assert ('"data/sceneassets/tournament/tournament_${db.stadium[?].dressingAssetID}_0.rx3;'
            'data/sceneassets/tournament/studiodressing_${db.stadium[?].stadiumID}.rx3;'
            'data/sceneassets/tournament/studiodressing_none.rx3", priority)') in script
    assert '\n' not in script.replace('\r\n', '')  # the game's line endings
    assert os.listdir(os.path.join(out, FOLDER)) == ['studiodressing_none.rx3']
    texture, img = _picture(os.path.join(out, FOLDER, 'studiodressing_none.rx3'))
    assert (texture['name'], texture['w'], texture['h'], texture['fmt']) == ('tournament_999', 16, 16, 0)
    assert img.getchannel('A').getextrema() == (0, 0)


def test_stadium_dressing_goes_under_its_id(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    project.set_picture('stadium', GAME_STADIUM, dressing.SLOT, _png((200, 0, 0)))
    out = str(tmp_path / 'patch')
    summary = builder.build(GameFiles(game), project, out, worker_count=1)
    assert summary['dressings'] == {'stadiums': 1}
    texture, img = _picture(os.path.join(out, FOLDER, f'studiodressing_{GAME_STADIUM}.rx3'))
    assert (texture['name'], texture['w'], texture['h']) == ('tournament_999', 32, 16)  # the game's file
    r, g, b = img.convert('RGB').getpixel((8, 8))
    assert r > 190 and g < 10 and b < 10  # DXT1


def test_boards_and_dressing_share_the_script(game, tmp_path):
    from f14mod.project import ADBOARD_PICTURE
    project = Project(str(tmp_path / 'p.sqlite'))
    board = project.next_adboard_id()
    project.create('adboard', board, fields={'name': 'A01'})
    project.set_picture('adboard', board, ADBOARD_PICTURE, _png((0, 0, 200), (512, 1024)))
    project.set_adboard_link('team', fakegame.TEAM, board)
    project.set_picture('stadium', GAME_STADIUM, dressing.SLOT, _png((200, 0, 0)))
    out = str(tmp_path / 'patch')
    builder.build(GameFiles(game), project, out, worker_count=1)
    with open(os.path.join(out, SCRIPT), 'rb') as f:
        script = f.read().decode()
    assert 'StudioAdboardSrc' in script and 'studiodressing_none.rx3' in script


def test_script_without_the_dressing_path():
    other = b'function StadiumAssetBind(stadium)\r\nend\r\n'
    with pytest.raises(dressing.DressingError):
        dressing.script(other)
    done = dressing.script(fakegame.STADIUM_SCRIPT)
    assert dressing.script(done) == done  # already has the fallbacks: as it is
    patch_copy = fakegame.STADIUM_SCRIPT.replace(b'"data/sceneassets/tournament/', b'"${Other(?)}data/sceneassets/tournament/')
    assert b'${Other(?)}data/sceneassets/tournament/tournament_' in dressing.script(patch_copy)


def test_picture_is_stretched_to_the_game_size():
    assert dressing.picture(_png((1, 2, 3), (300, 100))).size == dressing.SIZE

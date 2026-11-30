"""The game's menus (f14mod.menus): reading the main menu's layout, the user's changes on it, the pictures of its
items and what the patch gets (fake game with a small layout)."""
import difflib
import io
import os

import fakegame
import numpy as np
import pytest
from PIL import Image

from f14mod import builder, dbedit, images, menus
from f14mod.gamefs import GameFiles
from f14mod.project import MENU_ANIMATED, MENU_PAGE, MENU_PICTURE, Project

# a main menu as the game writes it (CRLF, tabs in the indentation): Home (one big item, one item the game swaps by
# itself, one with pages), Play (two small items and an animated one), a sub menu and the live content panel, whose
# item lands in Home under A04
LAYOUT = '''<?xml version="1.0" encoding="us-ascii"?>
<root DATE="16/04/2013 11:14:54">
  <panel_set>
    <entries numberofpanels="6" />
    <panel PANEL_ID="0" NAME="MM_TAB_HOME" IS_TAB="TRUE" ICON_PATH="0" />
    <panel PANEL_ID="1" NAME="MM_TAB_PLAY" IS_TAB="TRUE" ICON_PATH="1" />
    <panel PANEL_ID="2" NAME="MM_TAB_FOOTBALLCLUB" IS_TAB="TRUE" ICON_PATH="2" />
    <panel PANEL_ID="3" NAME="MM_TAB_CUSTOMISE" IS_TAB="TRUE" ICON_PATH="3" />
    <panel PANEL_ID="4" NAME="MM_TAB_LIVE_CONTENT" IS_TAB="FALSE" ICON_PATH="4" />
    <panel PANEL_ID="5" NAME="MM_PLAY_8MORE" IS_TAB="FALSE" ICON_PATH="5" />
  </panel_set>
  <panel_0 DESCRIPTION="MM_TAB_HOME">
    <entries numberoftiles="4" />
    <tile>
      <tileid tileid="16" PARAM="10" NAME="A01" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="278" X="-6" Y="15" />
      <main_tile FG_PATH="tile_1_A01_Lrg" DESTINATION="KickOffLocalMatch" />
      <number_of_subtiles LENGTH="0" />
    </tile>
    <tile>
      <tileid tileid="48" PARAM="" NAME="A02" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="278" X="562" Y="15" />
      <main_tile FG_PATH="tile_2_A02_Lrg" DESTINATION="A02" />
      <number_of_subtiles LENGTH="0" />
      <data ID="TITLE" TYPE="title" PARAM="T_A02" FORMAT="HS" TRANSLATE="TRUE" WIDTH="560" HEIGHT="50" X="12" Y="8" />
      <data ID="TITLE" TYPE="title" PARAM="T_A02" FORMAT="HS||right" TRANSLATE="TRUE" WIDTH="560" HEIGHT="50" X="12" Y="8" LANG="ara" />
    </tile>
\t<tile>
\t  <tileid tileid="4800" PARAM="" NAME="A02_OFFLINE" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="278" X="562" Y="15" />
      <main_tile FG_PATH="tile_2_A02_Lrg" DESTINATION="A02_Offline" />
      <number_of_subtiles LENGTH="0" />
      <data ID="TITLE" TYPE="title" PARAM="T_A02" FORMAT="HS" TRANSLATE="TRUE" WIDTH="560" HEIGHT="50" X="12" Y="8" />
    </tile>
    <tile>
      <tileid tileid="32" PARAM="4" NAME="A03" />
      <settings FILE_PATH="TILE_NESTED" WIDTH="562" HEIGHT="136" X="-6" Y="299" />
      <main_tile FG_PATH="tile_3_A03_Med" DESTINATION="A03" SUBTILE_TYPE="TILE" ID="32" />
      <number_of_subtiles LENGTH="3" />
\t  <data TYPE="title" PARAM="T_A03" FORMAT="HS" WIDTH="400" HEIGHT="40" X="12" Y="8" />
      <subtile1 SUBTILE_TYPE="TILE" DESTINATION="A03_PAGE" FG_PATH="tile_3_A03b_Med" PARAM="20" NAME="" ID="33" >
\t    <data ID="title" TYPE="title" PARAM="T_A03B" FORMAT="HS" WIDTH="300" HEIGHT="40" X="12" Y="8" />
      </subtile1>
\t  <subtile2 SUBTILE_TYPE="TILE" DESTINATION="A03_PAGE2" FG_PATH="tile_3_A03b_Med" PARAM="" NAME="" ID="34">
        <data ID="title" TYPE="title" PARAM="T_A03C" FORMAT="HS" WIDTH="300" HEIGHT="40" X="12" Y="8" />
      </subtile2>
      <subtile3 SUBTILE_TYPE="TILE" DESTINATION="A03_PAGE3" FG_PATH="" PARAM="10" NAME="" ID="35">
      </subtile3>
    </tile>
    <tile>
      <tileid tileid="64" PARAM="12" NAME="A04" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="136" X="562" Y="299" />
      <main_tile FG_PATH="tile_1_A04_Med" DESTINATION="NonNavigableDestination" />
      <number_of_subtiles LENGTH="0" />
    </tile>
  </panel_0>
  <panel_1 DESCRIPTION="MM_TAB_PLAY">
    <entries numberoftiles="3" />
    <tile>
      <tileid tileid="112" PARAM="" NAME="B01" />
      <settings FILE_PATH="TILE" WIDTH="278" HEIGHT="136" X="-6" Y="299" />
      <main_tile FG_PATH="tile_5_B01_Sml" DESTINATION="B01" />
      <number_of_subtiles LENGTH="0" />
      <data ID="title" TYPE="title" PARAM="T_B01" FORMAT="HS" TRANSLATE="TRUE" WIDTH="278" HEIGHT="28" X="12" Y="8" />
    </tile>
    <tile>
      <tileid tileid="144" PARAM="" NAME="B02" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="136" X="562" Y="15" />
      <main_tile FG_PATH="" DESTINATION="LaunchFUT" />
      <number_of_subtiles LENGTH="0" />
      <data ID="animation" TYPE="component" PATH="external/fake/FluxTile_Small.swf" WIDTH="562" HEIGHT="136" X="0" Y="0" />
      <data ID="title" TYPE="title" PARAM="T_B02" FORMAT="HS" WIDTH="300" HEIGHT="28" X="12" Y="8" />
    </tile>
    <tile>
      <tileid tileid="192" PARAM="" NAME="B03" />
      <settings FILE_PATH="TILE" WIDTH="278" HEIGHT="136" X="846" Y="299" />
      <main_tile FG_PATH="tile_8_B03_Sml" DESTINATION="ACTION_FLUX_TAB_CHANGED" SUBPANEL_ID="5" />
      <number_of_subtiles LENGTH="0" />
      <data ID="title" TYPE="title" PARAM="T_B03" FORMAT="HS" TRANSLATE="TRUE" WIDTH="278" HEIGHT="28" X="12" Y="8" />
    </tile>
  </panel_1>
  <panel_2 DESCRIPTION="MM_TAB_FOOTBALLCLUB">
    <entries numberoftiles="0" />
  </panel_2>
  <panel_3 DESCRIPTION="MM_TAB_CUSTOMISE">
    <entries numberoftiles="0" />
  </panel_3>
  <panel_4 DESCRIPTION="MM_TAB_LIVE_CONTENT">
    <entries numberoftiles="1" />
    <tile>
      <tileid tileid="384" PARAM="" NAME="C01" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="136" X="562" Y="299" />
      <main_tile FG_PATH="tile_4_C01_Med" DESTINATION="C01" />
      <number_of_subtiles LENGTH="0" />
    </tile>
  </panel_4>
  <panel_5 DESCRIPTION="MM_PLAY_8MORE">
    <entries numberoftiles="1" />
    <tile>
      <tileid tileid="464" PARAM="" NAME="D01" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="136" X="-6" Y="15" />
      <main_tile FG_PATH="tile_3_D01_Med" DESTINATION="D01" />
      <number_of_subtiles LENGTH="0" />
      <data ID="title" TYPE="title" PARAM="T_D01" FORMAT="HS" WIDTH="300" HEIGHT="28" X="12" Y="8" />
    </tile>
  </panel_5>
</root>
'''.replace('\\t', '\t').replace('\n', '\r\n')

# the pictures: a game tile has a fade (alpha from 0 on the left to 255) and draws only from x 64 on
PICTURES = {'tile_1_a01_lrg': (512, 256), 'tile_2_a02_lrg': (512, 256), 'tile_3_a03_med': (512, 128),
            'tile_3_a03b_med': (512, 128), 'tile_1_a04_med': (512, 128), 'tile_5_b01_sml': (512, 128),
            'tile_8_b03_sml': (512, 128), 'tile_3_d01_med': (512, 128), 'tile_1_kickoff_lrg': (512, 256),
            'tile_3_kickoff_med': (512, 128), 'tile_4_c01_med': (512, 128), 'icon': (16, 16)}


def _tile(size) -> Image.Image:
    w, h = size
    img = Image.new('RGBA', size, (90, 90, 90, 0))
    alpha = np.zeros((h, w), np.uint8)
    if w > 64:
        alpha[:, 64:] = np.linspace(40, 255, w - 64).astype(np.uint8)
        alpha[: h // 4, 300:340] = 0  # a cut-out in the game's picture (a player's shape): not the user's alpha
    img.putalpha(Image.fromarray(alpha))
    return img


@pytest.fixture
def game(tmp_path):
    root = fakegame.build(str(tmp_path / 'game'))
    data = os.path.join(root, 'Game', 'data', 'ui')
    os.makedirs(os.path.join(data, 'layout'), exist_ok=True)
    with open(os.path.join(data, 'layout', 'mainhubcfg.xml'), 'wb') as f:
        f.write(LAYOUT.encode('ascii'))
    folder = os.path.join(data, 'imgAssets', 'tiles', 'mainHub')
    os.makedirs(folder, exist_ok=True)
    for name, size in PICTURES.items():
        with open(os.path.join(folder, f'{name}.dds'), 'wb') as f:
            f.write(images.dds(_tile(size)))
    return root


def _png(color, size=(800, 300)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'PNG')
    return buf.getvalue()


def test_reads_tabs_items_and_pictures(game):
    files = GameFiles(game)
    xml = files.read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    assert [(p['panel'], p['is_tab']) for p in menus.panels(xml)] == [
        (0, True), (1, True), (2, True), (3, True), (4, False), (5, False)]
    home = menus.items(xml, 0)
    assert [it['id'] for it in home] == ['0:16', '0:48', '0:32', '0:64']
    assert home[1]['tiles'] == ['48', '4800']  # swapped by the game: one item
    assert home[0]['cell'] == {'col': 0, 'row': 0, 'cols': 2, 'rows': 2} and home[0]['title'] is None
    assert home[2]['files'] == ['tile_3_a03_med', 'tile_3_a03b_med'] and home[2]['titles'] == ['T_A03', 'T_A03B', 'T_A03C']
    assert [(p['key'], p['title'], p['file']) for p in home[2]['pages']] == [
        ('32.1', 'T_A03B', 'tile_3_a03b_med'), ('32.2', 'T_A03C', 'tile_3_a03b_med'), ('32.3', None, None)]
    assert menus.animated_items(xml).keys() == {'1:144'}
    listed = menus.picture_list(files, xml)
    assert 'tile_3_a03b_med' in listed and 'tile_4_c01_med' not in listed  # only the items of tabs and sub menus


def test_changes_touch_only_their_lines(game):
    xml = GameFiles(game).read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    edits = menus.clean_edits({
        'tab_order': [1, 0, 2, 3], 'tabs_hidden': [2], 'tab_names': {'1': 'A05'},  # a plain text: every language
        'items': {'0:48': {'hidden': True}, '1:112': {'col': 1}, '1:192': {'title': {'eng_us': 'B03 new', 'xx': ' '}},
                  '0:16': {'title': 'not renamable', 'col': 0},  # no title of its own; the same place: nothing
                  'nope': {'hidden': True}}}, xml)
    assert edits == {'tab_order': [1, 0, 2, 3], 'tabs_hidden': [2], 'tab_names': {'1': {'*': 'A05'}},
                     'items': {'0:48': {'hidden': True}, '1:112': {'col': 1, 'row': 2, 'cols': 1, 'rows': 1},
                               '1:192': {'title': {'eng_us': 'B03 new'}}}}
    new = menus.apply(xml, edits, {'1:144'})
    assert '\n' not in new.replace('\r\n', '')  # CRLF kept
    old_lines, new_lines = xml.split('\r\n'), new.split('\r\n')
    changed = [ln for ln in difflib.unified_diff(old_lines, new_lines, lineterm='', n=0)
               if ln[:1] in '+-' and not ln.startswith(('+++', '---'))]
    assert len(new_lines) == len(old_lines) - 1  # only the animation line left
    tabs = [ln.strip() for ln in new_lines if ln.strip().startswith('<panel PANEL_ID')]
    assert tabs[:4] == ['<panel PANEL_ID="1" NAME="STUDIO_MENU_TAB_1" IS_TAB="TRUE" ICON_PATH="1" />',
                        '<panel PANEL_ID="0" NAME="MM_TAB_HOME" IS_TAB="TRUE" ICON_PATH="0" />',
                        '<panel PANEL_ID="2" NAME="MM_TAB_FOOTBALLCLUB" IS_TAB="FALSE" ICON_PATH="2" />',
                        '<panel PANEL_ID="3" NAME="MM_TAB_CUSTOMISE" IS_TAB="TRUE" ICON_PATH="3" />']
    assert new.count('WIDTH="0" HEIGHT="0" X="1562" Y="15"') == 2  # both tiles of the item
    assert '<settings FILE_PATH="TILE" WIDTH="278" HEIGHT="136" X="278" Y="299" />' in new
    assert new.count('PARAM="STUDIO_MENU_1_192"') == 1
    assert '<main_tile FG_PATH="studio_menu_1_144" DESTINATION="LaunchFUT" />' in new
    assert 'FluxTile_Small' not in new
    # tab bar: 4 (Play moved up and renamed, Football Club hidden); hidden item: 2 tiles x 2; moved: 2;
    # animated: 2 + its line gone; title: 2
    assert 'T_A03B' in new and len(changed) == 4 + 4 + 2 + 3 + 2
    assert {sid: (old, names) for sid, (old, names) in menus.named(xml, edits).items()} == {
        'STUDIO_MENU_TAB_1': ('MM_TAB_PLAY', {'*': 'A05'}), 'STUDIO_MENU_1_192': ('T_B03', {'eng_us': 'B03 new'})}


def test_language_without_a_name_keeps_the_games(game):
    """The layout points to the new stringid in every language: one without a text of its own (nor one for every
    language) gets the game's text of the stringid it replaces, found whatever its case, the _upd one first."""
    files = GameFiles(game)
    base, upd = files.read('data/loc/eng_us.db'), files.read('data/loc/eng_us_upd.db')
    key = f'TeamName_{fakegame.TEAM}'
    menu = (('STUDIO_MENU_TAB_1', key.lower(), (('por_br', 'A08'),)), ('STUDIO_MENU_1_192', 'T_NONE', ()),
            ('STUDIO_MENU_1_112', 'T_B01', (('*', 'A09'), ('eng_us', 'A10'))))
    out = builder.language_files('eng_us', base, upd, {}, {}, menu)
    strings = dbedit.LanguageStrings(out['data/loc/eng_us.db'])
    assert strings.get('STUDIO_MENU_TAB_1') == dbedit.LanguageStrings(upd).get(key) != 'A08'
    assert strings.get('STUDIO_MENU_1_192') == 'T_NONE'  # the game has no text: its key, as the game shows it
    assert strings.get('STUDIO_MENU_1_112') == 'A10'


def test_freed_home_place_hides_the_live_content(game):
    xml = GameFiles(game).read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    new = menus.apply(xml, menus.clean_edits({'items': {'0:64': {'hidden': True}}}, xml))
    live = new[new.index('<panel_4 '):new.index('</panel_4>')]
    assert 'WIDTH="0" HEIGHT="0" X="1562" Y="299"' in live  # nothing comes up under the hidden item
    # a change that keeps the item at its place leaves the game's tiles there (hidden, the place would stay empty)
    paged = menus.apply(xml, menus.clean_edits({'items': {'0:64': {'new_pages': {'50': '1:112'},
                                                                   'pages': {'64': [50]}}}}, xml))
    assert paged[paged.index('<panel_4 '):] == xml[xml.index('<panel_4 '):]
    untouched = menus.apply(xml, menus.clean_edits({'items': {'1:112': {'hidden': True}}}, xml))
    assert untouched[untouched.index('<panel_4 '):] == xml[xml.index('<panel_4 '):]


def test_bad_changes_are_refused(game):
    xml = GameFiles(game).read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    with pytest.raises(menus.MenuError):
        menus.clean_edits({'tabs_hidden': [0, 1, 2, 3]}, xml)  # no tab left
    with pytest.raises(menus.MenuError):
        menus.clean_edits({'items': {'1:112': {'col': 3, 'cols': 2}}}, xml)  # off the grid
    with pytest.raises(menus.MenuError):
        menus.clean_edits({'tab_names': {'1': {'xx_yy': 'A05'}}}, xml, {'eng_us'})  # a language the game lacks


def test_tile_picture_keeps_the_games_fade():
    original = _tile((512, 128))
    out = menus.tile_picture(original, Image.new('RGB', (100, 100), (200, 0, 0)))
    assert out.size == (512, 128)
    a = np.array(out)
    assert a[:, :64, 3].max() == 0  # where the game draws nothing, nothing
    assert a[0, 320, 3] == a[127, 320, 3] > 0  # one alpha per column: the game's cut-out is not copied
    assert tuple(a[64, 400, :3]) == (200, 0, 0)
    assert menus.visible_range(original)[0] > 64


def test_project_keeps_the_menu(tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    assert project.menu_edits(menus.MAIN) == {} and 'menu' not in project.counts()
    project.save_menu(menus.MAIN, {'tabs_hidden': [2]}, {MENU_PICTURE + 'tile_5_b01_sml': _png((1, 2, 3))})
    assert project.menu_edits(menus.MAIN) == {'tabs_hidden': [2]}
    assert list(project.menu_pictures(menus.MAIN)) == [MENU_PICTURE + 'tile_5_b01_sml']
    assert project.counts() == {'menu': 1}
    project.save_menu(menus.MAIN, None)  # the picture alone keeps it changed
    assert project.counts() == {'menu': 1}
    project.reset_menu(menus.MAIN)
    assert project.menu_edits(menus.MAIN) == {} and project.menu_pictures(menus.MAIN) == {}
    assert 'menu' not in project.counts()


def test_patch_gets_the_layout_names_and_pictures(game, tmp_path):
    project = Project(str(tmp_path / 'p.sqlite'))
    files = GameFiles(game)
    xml = files.read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    edits = menus.clean_edits({'tabs_hidden': [2], 'tab_names': {'0': {'eng_us': 'A06'}},
                               'items': {'1:192': {'title': {'*': 'B03 new'}}}}, xml)
    project.save_menu(menus.MAIN, edits, {MENU_PICTURE + 'tile_5_b01_sml': _png((200, 0, 0)),
                                          MENU_ANIMATED + '1:144': _png((0, 0, 200))})
    out = str(tmp_path / 'patch')
    summary = builder.build(files, project, out, worker_count=1)
    assert summary['menus'] == {'pictures': 2, 'layout': 'data/ui/layout/mainhubcfg.xml'}
    with open(os.path.join(out, 'data', 'ui', 'layout', 'mainhubcfg.xml'), 'rb') as f:
        layout = f.read().decode('ascii')
    assert 'IS_TAB="FALSE" ICON_PATH="2"' in layout and 'FG_PATH="studio_menu_1_144"' in layout
    tiles = os.path.join(out, 'data', 'ui', 'imgassets', 'tiles', 'mainhub')
    assert sorted(os.listdir(tiles)) == ['studio_menu_1_144.dds', 'tile_5_b01_sml.dds']
    with open(os.path.join(tiles, 'tile_5_b01_sml.dds'), 'rb') as f:
        made = images.decode_dds(f.read())
    assert made.size == (512, 128) and made.getpixel((400, 64))[0] > 150 and made.getpixel((10, 64))[3] == 0
    with open(os.path.join(tiles, 'studio_menu_1_144.dds'), 'rb') as f:
        assert images.decode_dds(f.read()).size == (512, 128)  # the size of the item's game picture
    with open(os.path.join(out, 'data', 'loc', 'eng_us.db'), 'rb') as f:
        strings = dbedit.LanguageStrings(f.read())
    assert strings.get('STUDIO_MENU_1_192') == 'B03 new' and strings.get('STUDIO_MENU_TAB_0') == 'A06'
    project.reset_menu(menus.MAIN)  # nothing changed: nothing of the menus in the patch
    again = str(tmp_path / 'again')
    assert 'menus' not in builder.build(files, project, again, worker_count=1)
    assert not os.path.exists(os.path.join(again, 'data', 'ui', 'layout'))


def test_pages_hide_turn_rename_and_get_own_pictures(game, tmp_path):
    """An item's pages: the ones shown, in the user's order (renumbered, LENGTH = how many), the hidden ones gone;
    a page's name and its own picture touch only that page (pages share pictures)."""
    files = GameFiles(game)
    xml = files.read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    edits = menus.clean_edits({'items': {'0:32': {'pages': {'32': [3, 2]},
                                                  'page_titles': {'32.2': {'*': 'A11'}, '32.3': {'*': 'no name'}}}}},
                              xml)
    assert edits == {'items': {'0:32': {'pages': {'32': [3, 2]}, 'page_titles': {'32.2': {'*': 'A11'}}}}}
    assert menus.clean_edits({'items': {'0:32': {'pages': {'32': [1, 2, 3]}}}}, xml) == {}  # the game's
    with pytest.raises(menus.MenuError):
        menus.clean_edits({'items': {'0:32': {'pages': {'32': [4]}}}}, xml)
    # every page hidden: a simple item (a TILE_NESTED without pages is a grey box in the game)
    bare = menus.apply(xml, menus.clean_edits({'items': {'0:32': {'pages': {'32': []}}}}, xml))
    bare = bare[bare.index('<tileid tileid="32"'):]
    bare = bare[:bare.index('</tile>')]
    assert 'FILE_PATH="TILE" ' in bare and '<number_of_subtiles LENGTH="0" />' in bare and '<subtile' not in bare
    new = menus.apply(xml, edits, set(), {'0:32.3'})
    tile = new[new.index('<tileid tileid="32"'):]
    tile = tile[:tile.index('</tile>')]
    assert '<number_of_subtiles LENGTH="2" />' in tile and 'A03_PAGE"' not in tile
    assert tile.index('DESTINATION="A03_PAGE3" FG_PATH="studio_menu_0_32_3"') < tile.index('DESTINATION="A03_PAGE2"')
    assert '<subtile1 SUBTILE_TYPE="TILE" DESTINATION="A03_PAGE3"' in tile and '</subtile1>' in tile
    assert '<subtile2 SUBTILE_TYPE="TILE" DESTINATION="A03_PAGE2"' in tile and 'PARAM="STUDIO_MENU_0_32_2"' in tile
    assert '</subtile3>' not in tile and 'T_A03B' not in new
    assert '\n' not in new.replace('\r\n', '')  # CRLF kept
    assert menus.named(xml, edits) == {'STUDIO_MENU_0_32_2': ('T_A03C', {'*': 'A11'})}
    # the patch: the pages' own pictures (a page without one in the game takes the size of the item's)
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_menu(menus.MAIN, edits, {MENU_PAGE + '0:32.3': _png((0, 200, 0)),
                                          MENU_PAGE + '0:32.2': _png((0, 0, 200))})
    out = str(tmp_path / 'patch')
    builder.build(files, project, out, worker_count=1)
    tiles = os.path.join(out, 'data', 'ui', 'imgassets', 'tiles', 'mainhub')
    assert sorted(os.listdir(tiles)) == ['studio_menu_0_32_2.dds', 'studio_menu_0_32_3.dds']
    for name in os.listdir(tiles):
        with open(os.path.join(tiles, name), 'rb') as f:
            assert images.decode_dds(f.read()).size == (512, 128)
    with open(os.path.join(out, 'data', 'ui', 'layout', 'mainhubcfg.xml'), 'rb') as f:
        layout = f.read().decode('ascii')
    assert 'FG_PATH="studio_menu_0_32_2"' in layout and 'FG_PATH="studio_menu_0_32_3"' in layout
    assert 'FG_PATH="tile_3_A03_Med"' in layout  # the first page keeps the game's
    with open(os.path.join(out, 'data', 'loc', 'eng_us.db'), 'rb') as f:
        assert dbedit.LanguageStrings(f.read()).get('STUDIO_MENU_0_32_2') == 'A11'


def test_copy_goes_to_another_tab_and_leaves_the_original(game, tmp_path):
    """A copy of an item in another tab: the original's first tile with a new tileid at the end of the panel
    (numberoftiles + 1); it moves, gets a name, pages and a picture of its own, and the original stays as it was."""
    files = GameFiles(game)
    xml = files.read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    edits = menus.clean_edits({'copies': {'1:9000': '0:32'},
                               'items': {'1:9000': {'col': 0, 'row': 0, 'title': {'*': 'A13'},
                                                    'pages': {'9000': [1]}}}}, xml)
    assert edits == {'copies': {'1:9000': '0:32'},
                     'items': {'1:9000': {'col': 0, 'row': 0, 'cols': 2, 'rows': 1, 'title': {'*': 'A13'},
                                          'pages': {'9000': [1]}}}}
    copied = menus.with_copies(xml, edits)
    play = menus.items(copied, 1)
    assert [it['id'] for it in play] == ['1:112', '1:144', '1:192', '1:9000']
    assert '1:9000' in menus.animated_items(copied)  # gets a picture of its own name
    for bad in ({'1:9001': 'nope'}, {'1:16': '0:32'}, {'7:9001': '0:32'}, {'1:9001': '0:16x'}):
        with pytest.raises(menus.MenuError):
            menus.clean_edits({'copies': bad}, xml)
    new = menus.apply(xml, edits, {'1:9000'})
    assert '\n' not in new.replace('\r\n', '')  # CRLF kept
    panel = new[new.index('<panel_1 '):new.index('</panel_1>')]
    assert '<entries numberoftiles="4" />' in panel
    tile = panel[panel.index('<tileid tileid="9000"'):]
    assert '<settings FILE_PATH="TILE_NESTED" WIDTH="562" HEIGHT="136" X="-6" Y="15" />' in tile
    assert 'FG_PATH="studio_menu_1_9000" DESTINATION="A03"' in tile and 'PARAM="STUDIO_MENU_1_9000"' in tile
    assert '<number_of_subtiles LENGTH="1" />' in tile and 'A03_PAGE2' not in tile
    home = new[new.index('<panel_0 '):new.index('</panel_0>')]
    assert home == xml[xml.index('<panel_0 '):xml.index('</panel_0>')]  # the original as it was
    assert menus.named(xml, edits) == {'STUDIO_MENU_1_9000': ('T_A03', {'*': 'A13'})}
    # the patch: the copy's picture takes the original's size and fade
    project = Project(str(tmp_path / 'p.sqlite'))
    project.save_menu(menus.MAIN, edits, {MENU_ANIMATED + '1:9000': _png((0, 200, 0))})
    out = str(tmp_path / 'patch')
    builder.build(files, project, out, worker_count=1)
    tiles = os.path.join(out, 'data', 'ui', 'imgassets', 'tiles', 'mainhub')
    assert os.listdir(tiles) == ['studio_menu_1_9000.dds']
    with open(os.path.join(tiles, 'studio_menu_1_9000.dds'), 'rb') as f:
        made = images.decode_dds(f.read())
    assert made.size == (512, 128) and made.getpixel((10, 64))[3] == 0
    with open(os.path.join(out, 'data', 'ui', 'layout', 'mainhubcfg.xml'), 'rb') as f:
        assert f.read().decode('ascii') == new
    with open(os.path.join(out, 'data', 'loc', 'eng_us.db'), 'rb') as f:
        assert dbedit.LanguageStrings(f.read()).get('STUDIO_MENU_1_9000') == 'A13'


def test_new_page_does_what_another_item_does(game, tmp_path):
    """A page added to a simple item: a <subtile> in the user's order that does what the chosen item does (its
    destination, picture and title); the item becomes TILE_NESTED; one taken out of the order is dropped; at most
    MAX_OPTIONS options (the item and its pages)."""
    files = GameFiles(game)
    xml = files.read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    edits = menus.clean_edits({'items': {'1:112': {'new_pages': {'50': '0:32', '51': '0:16'}, 'pages': {'112': [50]},
                                                   'page_titles': {'112.50': {'*': 'A14'}}}}}, xml)
    assert edits == {'items': {'1:112': {'pages': {'112': [50]}, 'new_pages': {'50': '0:32'},
                                         'page_titles': {'112.50': {'*': 'A14'}}}}}
    for bad in ({'49': '0:16'}, {'50': 'nope'}, {'x': '0:16'}):
        with pytest.raises(menus.MenuError):
            menus.clean_edits({'items': {'1:112': {'new_pages': bad, 'pages': {'112': [49, 50]}}}}, xml)
    with pytest.raises(menus.MenuError):  # the item and 4 pages
        menus.clean_edits({'items': {'1:112': {'new_pages': {str(n): '0:16' for n in range(50, 54)},
                                               'pages': {'112': [50, 51, 52, 53]}}}}, xml)
    item = next(it for it in menus.items(menus.with_copies(xml, edits), 1) if it['id'] == '1:112')
    assert [(p['key'], p['destination'], p['file'], p['shown_in_game']) for p in item['pages']] == [
        ('112.50', 'A03', 'tile_3_a03_med', False)]
    new = menus.apply(xml, edits)
    assert '\n' not in new.replace('\r\n', '')  # CRLF kept
    tile = new[new.index('<tileid tileid="112"'):]
    tile = tile[:tile.index('</tile>')]
    assert 'FILE_PATH="TILE_NESTED"' in tile and '<number_of_subtiles LENGTH="1" />' in tile
    assert ('<subtile1 SUBTILE_TYPE="TILE" DESTINATION="A03" FG_PATH="tile_3_A03_Med" PARAM="4" NAME="A03" ID="32">'
            ) in tile and '</subtile1>' in tile and 'T_A03B' not in tile  # its own title, not its pages'
    assert '<data TYPE="title" PARAM="STUDIO_MENU_1_112_50"' in tile
    assert menus.named(xml, edits) == {'STUDIO_MENU_1_112_50': ('T_A03', {'*': 'A14'})}
    rest = new.replace(tile, '')
    assert rest == xml.replace(xml[xml.index('<tileid tileid="112"'):][:xml[xml.index('<tileid tileid="112"'):].index('</tile>')], '')


CONTINUE = """  <panel_6 DESCRIPTION="Continue_Tile">
    <entries numberoftiles="2" />
    <tile>
      <tileid tileid="736" PARAM="10" NAME="K01" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="278" X="-6" Y="15" />
      <main_tile FG_PATH="tile_1_K01_Lrg" DESTINATION="KickOffLocalMatch" />
      <number_of_subtiles LENGTH="0" />
      <data ID="title" TYPE="title" PARAM="T_K01" FORMAT="HL" WIDTH="380" HEIGHT="28" X="12" Y="5" />
    </tile>
    <tile>
      <tileid tileid="784" PARAM="13" NAME="K02" />
      <settings FILE_PATH="TILE" WIDTH="562" HEIGHT="278" X="-6" Y="15" />
      <main_tile FG_PATH="tile_1_K02_Lrg" DESTINATION="SkillGamesHub" />
      <number_of_subtiles LENGTH="0" />
    </tile>
  </panel_6>
""".replace('\n', '\r\n')


def test_any_change_turns_the_continue_tile_off(game):
    """The big top place of Home is the continue tile's (one tile per mode; without its tiles the game crashes, with a
    page it hangs): any change of the menus makes every continue tile the one shown without a profile, its own tileid
    line kept; Home's item at that place keeps its place and gets no pages; without changes nothing moves."""
    xml = GameFiles(game).read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    at = xml.index('</panel_5>') + len('</panel_5>\r\n')
    xml = xml[:at] + CONTINUE + xml[at:]
    assert menus.continue_places(xml) == {(-6, 15)}
    # Home's item there (0:16): no pages, no new place, not deleted
    assert menus.clean_edits({'items': {'0:16': {'hidden': True, 'col': 2, 'new_pages': {'50': '1:112'},
                                                 'pages': {'16': [50]}}}}, xml) == {}
    assert menus.apply(xml, {}) == xml
    new = menus.apply(xml, menus.clean_edits({'items': {'1:112': {'hidden': True}}}, xml))
    assert '\n' not in new.replace('\r\n', '')  # CRLF kept
    panel = new[new.index('<panel_6 '):new.index('</panel_6>')]
    assert panel.count('<tile>') == 2 and panel.count('DESTINATION="KickOffLocalMatch"') == 2
    assert '<tileid tileid="784" PARAM="13" NAME="K02" />' in panel and 'SkillGamesHub' not in panel
    assert panel.count('PARAM="T_K01"') == 2 and 'X="1562"' not in panel
    # moving another Home item never hides the continue tile
    moved = menus.apply(xml, menus.clean_edits({'items': {'0:64': {'col': 0, 'row': 2}}}, xml))
    assert 'X="1562"' not in moved[moved.index('<panel_6 '):moved.index('</panel_6>')]


def test_a_page_of_the_game_goes_anywhere(game):
    """A page of the game (not only an item) as a copy (a simple tile made of the page, its item's size) and as a new
    option of another item (the page itself)."""
    xml = GameFiles(game).read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    assert '0:32.2' in menus.game_sources(xml) and '0:32' in menus.game_sources(xml)
    edits = menus.clean_edits({'copies': {'1:9000': '0:32.2'},
                               'items': {'1:9000': {'col': 0, 'row': 0},
                                         '1:112': {'new_pages': {'50': '0:32.2'}, 'pages': {'112': [50]}}}}, xml)
    assert edits['copies'] == {'1:9000': '0:32.2'} and edits['items']['1:112']['new_pages'] == {'50': '0:32.2'}
    with pytest.raises(menus.MenuError):
        menus.clean_edits({'copies': {'1:9001': '0:32.9'}}, xml)
    new = menus.apply(xml, edits)
    assert '\n' not in new.replace('\r\n', '')  # CRLF kept
    copy = new[new.index('<tileid tileid="9000"'):]
    copy = copy[:copy.index('</tile>')]
    assert '<settings FILE_PATH="TILE" WIDTH="562" HEIGHT="136" X="-6" Y="15" />' in copy
    assert 'DESTINATION="A03_PAGE2"' in copy and '<subtile' not in copy and 'T_A03' not in copy.replace('T_A03C', '')
    item = new[new.index('<tileid tileid="112"'):]
    item = item[:item.index('</tile>')]
    assert '<subtile1 SUBTILE_TYPE="TILE" DESTINATION="A03_PAGE2"' in item and 'PARAM="T_A03C"' in item


def test_console_only_tiles_are_off_the_grid(game):
    """The console layout's tiles (the PC never draws them) are no item of the screen nor a source of a copy."""
    xml = GameFiles(game).read(menus.LAYOUTS[menus.MAIN]).decode('ascii')
    tile = ('    <tile>\r\n      <tileid tileid="1808" PARAM="" NAME="" />\r\n'
            '      <settings FILE_PATH="TILE" WIDTH="278" HEIGHT="136" X="278" Y="15" />\r\n'
            '      <main_tile FG_PATH="tile_2_A20_Sml" DESTINATION="" SUBPANEL_ID="9" />\r\n'
            '      <number_of_subtiles LENGTH="0" />\r\n    </tile>\r\n')
    at = xml.index('</panel_3>')
    at = xml.rfind('\n', 0, at) + 1
    xml = xml[:at] + tile + xml[at:]
    item = next(it for it in menus.items(xml, 3) if it['id'] == '3:1808')
    assert item['cell'] is None and item['hidden_in_game']
    assert '3:1808' not in menus.game_sources(xml)
    assert menus.clean_edits({'items': {'3:1808': {'col': 0, 'row': 0}}}, xml) == {}

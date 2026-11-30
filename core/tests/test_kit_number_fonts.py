"""Kit number fonts a package brings that the game lacks (f14mod.kitnumberfonts): kept by their files, not their ids."""
import os

import fakegame
from f14mod import genericparts, kitnumberfonts, share
from f14mod.project import Project
from test_share import FakeDest
from test_share_package import _package, _rewrite

WHITE, DARK = fakegame.number_font_rx3((250, 250, 250)), fakegame.number_font_rx3((10, 10, 10))


class _GameFonts:
    """A game with number font 1 in colors 1 (white) and 2 (dark), and font 26 in color 1."""

    def __init__(self):
        self.own = {kitnumberfonts.path(1, 1): WHITE, kitnumberfonts.path(1, 2): DARK,
                    kitnumberfonts.path(26, 1): WHITE}

    def list(self, prefix):
        return sorted(p for p in self.own if p.startswith(prefix))

    def exists(self, path):
        return path in self.own

    def read(self, path):
        return self.own.get(path)


def _fonts(jersey: dict, shorts: dict, files: dict[str, bytes], patch='P01'):
    """Team 1043's home kit with these number fonts (extractor format) and the font files of the package."""
    def change(manifest, zipped):
        manifest['source']['patch_name'] = patch
        manifest['teams'][0]['kits'][0].update(number_font=jersey, shorts_number_font=shorts)
        zipped.update(files)
    return change


def _import(tmp_path, dst, name, change):
    folder = os.path.join(tmp_path, name)
    os.makedirs(folder)
    path = _package(folder)
    _rewrite(path, change)
    bundle = share.read(path)
    dest = FakeDest(dst)
    ids = share.as_new(share.plan(bundle, dest), list(share.plan(bundle, dest)))
    chosen = {k for k, v in ids.items() if v['default']}
    share.apply(dst, bundle, ids, chosen, dest, game_files=_GameFonts())
    return dst.kits(ids['team:1043']['id'])[0]['print']


def test_a_font_the_game_lacks_comes_in_with_its_file_and_the_game_ones_stay(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    shown = _import(tmp_path, dst, 'a', _fonts({'id': 201, 'color': 0, 'file': 'fonts/201_0.rx3'},
                                               {'id': 26, 'color': 1, 'file': 'fonts/26_1.rx3'},
                                               {'fonts/201_0.rx3': b'FONT 201 C0', 'fonts/26_1.rx3': WHITE}))
    # 201 is free in the game: it keeps its id; 26 in color 1 is the game's (its file is not kept)
    assert (shown['number_font'], shown['number_color']) == (201, 0)
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (26, 1)
    assert dst.kit_number_fonts() == {201: [0]}
    paths = genericparts.game_paths(dst.generic_files())
    assert paths == {'data/sceneassets/kitnumbers/kitnumbers_201_0.rx3': b'FONT 201 C0'}
    assert kitnumberfonts.Overlay(_GameFonts(), dst).read(kitnumberfonts.path(201, 0)) == b'FONT 201 C0'


def test_same_file_same_id_other_color_joins_its_font_and_another_patch_gets_a_free_id(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    font = {'id': 201, 'color': 0, 'file': 'fonts/a.rx3'}
    _import(tmp_path, dst, 'a', _fonts(font, font, {'fonts/a.rx3': b'P01 201 C0'}))
    # the same file again (another import): the same id, nothing new
    shown = _import(tmp_path, dst, 'b', _fonts(font, font, {'fonts/a.rx3': b'P01 201 C0'}))
    assert shown['number_font'] == 201 and dst.kit_number_fonts() == {201: [0]}
    # another color of the same font of the same patch: joins font 201
    shown = _import(tmp_path, dst, 'c', _fonts({'id': 201, 'color': 4, 'file': 'fonts/a.rx3'}, {},
                                               {'fonts/a.rx3': b'P01 201 C4'}))
    assert (shown['number_font'], shown['number_color']) == (201, 4) and dst.kit_number_fonts() == {201: [0, 4]}
    # another patch with its own font 201: the first id free in the game and in the project
    shown = _import(tmp_path, dst, 'd', _fonts(font, font, {'fonts/a.rx3': b'P02 201 C0'}, patch='P02'))
    assert shown['number_font'] == 2 and dst.kit_number_fonts() == {2: [0], 201: [0, 4]}


def test_a_font_without_its_file_takes_the_game_color_whose_digits_look_closest(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    shown = _import(tmp_path, dst, 'a', _fonts({'id': 230, 'color': 0, 'ink_color': [20, 15, 12]},
                                               {'id': 231, 'color': 7, 'ink_color': [240, 240, 235]}, {}))
    assert (shown['number_font'], shown['number_color']) == (1, 2)  # dark digits
    assert (shown['shorts_number_font'], shown['shorts_number_color']) == (1, 1)  # white digits
    assert dst.kit_number_fonts() == {}


def test_resolve_with_no_id_left_is_missing():
    game = {(f, 1) for f in range(0, kitnumberfonts.MAX_FONT + 1)}
    assert kitnumberfonts.resolve(300, 0, b'x', 'P#300', game, {}) == ('missing', -1)

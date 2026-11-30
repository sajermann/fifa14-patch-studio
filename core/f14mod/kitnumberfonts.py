"""Kit number fonts a package brings that the game does not have (a patch of the source added fonts of its own).

The digits of a kit are data/sceneassets/kitnumbers/kitnumbers_<font>_<color>.rx3 (teamkits.numberfonttype /
shortsnumberfonttype + numbercolor / shortsnumbercolor). The clean game has fonts 0-59; patches add their own fonts
(other ids, and colors the game's fonts lack, such as 0), so a kit of such a patch points at a file the clean game does
not have: the digits come out checkered or not at all.

Like the generic eyes and hair (f14mod.genericparts), a font file is known by its content, never by its id (two
patches may use the same id for different fonts):
  - the game has the (font, color) file: the kit uses the game's;
  - the project already keeps the same file (same digest, same color) under some font id: the kit takes that id;
  - the project keeps the same font of the same source (`mark` = source + the font's id there) under some id that does
    not have this color yet: the color is added to it (one font id per font, not per file);
  - else the file goes into the project under the first font id free in the game and in the project (the package's own
    id when it is free), and the kit's font is rewritten to it;
  - no file in the package, or no id left (the database field has 8 bits in the clean game: ids up to MAX_FONT): the
    game's font 1 in the color whose digits look closest (the ink color the package read from the file).
The project keeps them in `generic_files` (part KIT_NUMBERS, code = font id, name = the color); the patch writes them
at the game's path and every screen reads them through genericparts.Overlay, as the game's own.
"""
import re

from . import filestore
from .teamkits import NUMBER_FONT

KIT_NUMBERS = 'kitnumbers'  # generic_files.part of a number font of the project
MAX_FONT = 255  # teamkits.numberfonttype: 8 bits in the clean game
FALLBACK_FONT = 1  # the game's font with every color 1-19
COLORS = range(0, 20)  # numbercolor palette


def path(font: int, color: int) -> str:
    return NUMBER_FONT.format(font, color)


def game_fonts(files) -> set[tuple[int, int]]:
    """(font, color) of every number font file the game has."""
    out = set()
    for p in files.list('data/sceneassets/kitnumbers/'):
        m = re.search(r'kitnumbers_(\d+)_(\d+)\.rx3$', p)
        if m:
            out.add((int(m.group(1)), int(m.group(2))))
    return out


def kept(con) -> dict[int, dict]:
    """{font: {'mark', 'colors': {color: digest}}} of the number fonts the project keeps."""
    out: dict[int, dict] = {}
    for code, name, dig, mark in con.execute('SELECT code, name, digest, part_digest FROM generic_files WHERE part = ?',
                                             (KIT_NUMBERS,)):
        entry = out.setdefault(code, {'mark': mark, 'colors': {}})
        entry['colors'][int(name)] = dig
    return out


def resolve(font: int, color: int, data: bytes | None, mark: str, game: set[tuple[int, int]],
            own: dict[int, dict]) -> tuple[str, int]:
    """Where a (font, color) of the package goes (see the module): ('game', font), ('same', the project's font),
    ('add', the project's font of the same source: the file goes in under it), ('new', free id: likewise) or
    ('missing', -1: no file / no id left, nearest() decides). game = game_fonts(); own = kept()."""
    if (font, color) in game:
        return 'game', font
    if not data:
        return 'missing', -1
    dig = filestore.digest(data)
    for f, entry in sorted(own.items()):
        if entry['colors'].get(color) == dig:
            return 'same', f
    for f, entry in sorted(own.items()):
        if entry['mark'] == mark and color not in entry['colors']:
            return 'add', f
    used = {f for f, _ in game} | set(own)
    if 0 < font <= MAX_FONT and font not in used:
        return 'new', font
    for f in range(1, MAX_FONT + 1):
        if f not in used:
            return 'new', f
    return 'missing', -1


def nearest(ink, color: int, game_inks: dict[int, list[int]]) -> int:
    """The color of the game's font FALLBACK_FONT whose digits look closest to `ink` (the package's [r, g, b]);
    without it, the kit's own color when the game has it, else 1. game_inks = {color: [r, g, b]}."""
    if isinstance(ink, list) and len(ink) == 3 and game_inks:
        return min(game_inks, key=lambda c: sum((a - b) ** 2 for a, b in zip(ink, game_inks[c])))
    return color if color in game_inks else 1


class Overlay:
    """The game's files with the project's number fonts as if the game had them, each read when asked for (a project
    may keep hundreds: the kit print preview reads one or two)."""

    def __init__(self, files, project):
        self.files, self.project = files, project
        self.stamp = project.generic_stamp()  # equal overlays are equal: kitprint.digits keeps its cache

    def __hash__(self):
        return hash((id(self.files), id(self.project), self.stamp))

    def __eq__(self, other):
        return isinstance(other, Overlay) and other.files is self.files and other.project is self.project \
            and other.stamp == self.stamp

    def __getattr__(self, name):
        return getattr(self.files, name)

    def read(self, p: str):
        m = re.search(r'kitnumbers/kitnumbers_(\d+)_(\d+)\.rx3$', p.lower())
        if m:
            own = self.project.kit_number_file(int(m.group(1)), int(m.group(2)))
            if own is not None:
                return own
        return self.files.read(p)

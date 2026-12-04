"""Kit fonts as items of the project: number fonts (kind NUMBER) and name fonts (kind NAME), as the generic eyes and
hair are (the screen Fonts lists, edits, hides and deletes them).

In the game:
  number font  data/sceneassets/kitnumbers/kitnumbers_<font>_<color>.rx3: ten textures, one per digit, with the color
               painted in. teamkits.numberfonttype + numbercolor (shirt) and shortsnumberfonttype + shortsnumbercolor
               (shorts) pick the file. So the color a number shows is the file's, whatever its color code says.
  name font    data/sceneassets/jerseyfonts/font_<font>.ttf, picked by teamkits.jerseynamefonttype. The color of the
               name is a color of the database (jerseynamecolorr/g/b): changing the font never changes it.

An item of the project keeps its files in `equipment_files`: a number font one file per color code it has (name = the
code, '0'-'19'), a name font one (NAME_FILE). The game's own fonts are edited by giving them new files.

What a package brings (Incoming) is known by its content, never by its id (two patches use the same id for different
fonts, and some patches redraw the game's):
  - it looks the same as the game's file of that font (and color): the kit uses the game's;
  - the project already keeps the same file: the kit takes that font (and the color code it is under);
  - a number file of a font that came before (`mark` = the patch + its font there, kept in the item's field 'marks'):
    it joins that item, under its own color code when it is free, else the first free one;
  - else a new item, under the package's own id when nobody uses it, else the first free one.
  - no file in the package, or a font the user left out of the import (Incoming.leave_out): the game's number file
    whose digits look closest (closest); for a name font left out, the game's most used one.

What fits in the patch: f14mod.patchlimits (number fonts: fit_numbers below; name fonts: the rule of the other kinds).
"""
import functools
import io
import json
import re

from PIL import Image, ImageDraw, ImageFont

from . import chunk, kitfonts, rx3
from .filestore import digest
from .teamkits import NAME_FONT, NUMBER_FONT

NUMBER, NAME = 'numberfont', 'namefont'
KINDS = (NUMBER, NAME)
COLORS = range(20)  # the color codes of a number font
NAME_FILE = 'font'  # the file of a name font
MARKS = 'marks'  # the item's field with where its files came from
FALLBACK_FONT = 1  # a plain number font of the game, with every color 1-19
JUST_AS_CLOSE = 1.5  # a difference of color nobody sees: the plain font is picked among the files this close
COLOR_OFF = 10.0  # from this difference on (CIE Lab distance) the eye sees another color
# teamkits.PRINT keys of each font: (font, color)
NUMBER_KEYS = (('number_font', 'number_color'), ('shorts_number_font', 'shorts_number_color'))
NAME_KEY = 'name_font'
TTF = (b'\0\1\0\0', b'true')


def path(kind: str, font: int, name) -> str:
    """The game path of a file of a font (name: a color code, or anything for a name font)."""
    return NUMBER_FONT.format(font, int(name)) if kind == NUMBER else NAME_FONT.format(font)


def game_fonts(files, kind: str) -> dict[int, list[int]]:
    """{font: [color codes]} of the game's own fonts (a name font: no codes)."""
    folder, rx = (('data/sceneassets/kitnumbers/', r'/kitnumbers_(\d+)_(\d+)\.rx3$') if kind == NUMBER
                  else ('data/sceneassets/jerseyfonts/', r'/font_(\d+)\.ttf$'))
    out: dict[int, list[int]] = {}
    for p in files.list(folder):
        if m := re.search(rx, p):
            colors = out.setdefault(int(m.group(1)), [])
            if kind == NUMBER:
                colors.append(int(m.group(2)))
    return {font: sorted(colors) for font, colors in sorted(out.items())}


def plain(data: bytes) -> bytes:
    """The file out of its container (patches keep some files compressed)."""
    return bytes(chunk.decode(data)) if data[:4] == b'chun' else bytes(data)


def number_problem(data: bytes) -> str | None:
    """Why the bytes are not a number file the game can use (None = they are)."""
    if data[:4] != b'RX3l':
        return 'not RX3l'
    try:
        found = rx3.textures(data)
        for t in found[:10]:
            rx3.to_image(data, t)
    except Exception as e:  # noqa: BLE001 - any parse error: not a number file
        return f'{type(e).__name__}: {e}'
    return None if len(found) == 10 else f'{len(found)} textures'


def name_problem(data: bytes) -> str | None:
    """Why the bytes are not a TrueType font the game can use (None = they are)."""
    if data[:4] not in TTF:
        return 'not TrueType'
    try:
        ImageFont.truetype(io.BytesIO(data), 16).getbbox('A0')
    except Exception as e:  # noqa: BLE001 - any broken font file
        return f'{type(e).__name__}: {e}'
    return None


# ---------------------------------------------------------------- colors

_inks: dict[str, list[int] | None] = {}
_missing: dict[str, list[int]] = {}  # the files with digits the game does not find (filled with _inks)


def ink(data, dig: str | None = None) -> list[int] | None:
    """The color [r, g, b] the digits of a number file show (kitfonts.ink_color), read once per content. data = its
    bytes, or (with its digest) a function that reads them, None when there is no file."""
    dig = dig or digest(data)
    if dig not in _inks:
        if callable(data):
            data = data()
            if data is None:
                return None
        _inks[dig] = kitfonts.ink_color(data)
        if missing := kitfonts.missing_digits(data):
            _missing[dig] = missing
    return _inks[dig]


def missing(data, dig: str | None = None) -> list[int]:
    """The digits the game does not find in a number file (kitfonts.missing_digits); the arguments of ink."""
    dig = dig or digest(data)
    ink(data, dig)
    return _missing.get(dig, [])


@functools.lru_cache(maxsize=8192)
def _lab(r: int, g: int, b: int) -> tuple[float, float, float]:
    def linear(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    r, g, b = linear(r), linear(g), linear(b)
    x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505)
    y = f(0.2126 * r + 0.7152 * g + 0.0722 * b)
    z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def difference(a, b) -> float:
    """How different two [r, g, b] colors look (CIE Lab distance: about 2 = the smallest the eye sees)."""
    return sum((x - y) ** 2 for x, y in zip(_lab(*a), _lab(*b))) ** 0.5


def closest(color, inks: dict[tuple[int, int], list[int]]) -> tuple[tuple[int, int], float] | None:
    """((font, color code), difference) of the number file whose digits look closest to `color`; among the ones that
    look just as close, the plain font (FALLBACK_FONT), else the lowest. None = nothing to compare."""
    if not isinstance(color, (list, tuple)) or len(color) != 3 or not inks:
        return None
    seen: dict[tuple, float] = {}
    for found in inks.values():
        key = tuple(found)
        if key not in seen:
            seen[key] = difference(color, key)
    best = min(seen.values())
    pair = min((p for p, found in inks.items() if seen[tuple(found)] <= best + JUST_AS_CLOSE),
               key=lambda p: (p[0] != FALLBACK_FONT, seen[tuple(inks[p])], p))
    return pair, seen[tuple(inks[pair])]


_game_inks: tuple | None = None  # (files, fonts, their inks, the digits the game does not find in them)


def game_inks(files, fonts: dict[int, list[int]]) -> dict[tuple[int, int], list[int]]:
    """{(font, color code): [r, g, b]} of the game's number files (the last game's are kept: about 1000 files)."""
    global _game_inks
    if _game_inks is not None and _game_inks[0] is files and _game_inks[1] == fonts:
        return _game_inks[2]
    out, lost = {}, {}
    for font, colors in fonts.items():
        for color in colors:
            data = files.read(path(NUMBER, font, color))
            if not data:
                continue
            dig = digest(data)
            if found := ink(data, dig):
                out[font, color] = found
            if found := missing(data, dig):
                lost[font, color] = found
    _game_inks = (files, fonts, out, lost)
    return out


def game_missing(files, fonts: dict[int, list[int]]) -> dict[tuple[int, int], list[int]]:
    """{(font, color code): the digits the game does not find} of the game's number files that have some."""
    game_inks(files, fonts)
    return _game_inks[3]


# ---------------------------------------------------------------- pictures

SAMPLE_TEXT = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
DARK, LIGHT = (38, 42, 48, 255), (226, 229, 233, 255)  # behind the digits: the one they stand out from


def _behind(color) -> tuple[int, int, int, int]:
    return DARK if color is None or difference(color, DARK[:3]) >= difference(color, LIGHT[:3]) else LIGHT


def digits_sample(data: bytes, size: int = 96) -> Image.Image | None:
    """0 to 9 side by side, on a background they stand out from (an empty place = the game does not find the digit)."""
    glyphs = kitfonts.digits(data)
    if not glyphs:
        return None
    img = Image.new('RGBA', (size * 10, size + 16), _behind(ink(data)))
    for i, glyph in enumerate(glyphs):
        if glyph is not None:
            img.alpha_composite(glyph.resize((size, size), Image.LANCZOS), (i * size, 8))
    return img


def name_sample(data: bytes, text: str, size: int = 72) -> Image.Image | None:
    """A text in a name font, white on dark."""
    try:
        font = ImageFont.truetype(io.BytesIO(data), size)
        left, top, right, bottom = font.getbbox(text)
        img = Image.new('RGBA', (max(1, right - left) + 32, max(1, bottom - top) + 32), DARK)
        ImageDraw.Draw(img).text((16 - left, 16 - top), text, font=font, fill=(255, 255, 255, 255))
        return img
    except Exception:  # noqa: BLE001 - any broken font file
        return None


def thumbnail(kind: str, data: bytes, width: int = 256) -> Image.Image | None:
    """The list's picture: a number, or the first letters of a name font."""
    if kind == NUMBER:
        glyphs = kitfonts.digits(data)
        if not glyphs or not any(glyphs[:2]):
            return None
        half = width // 2
        img = Image.new('RGBA', (width, half), _behind(ink(data)))
        for i, digit in enumerate((1, 0)):
            if glyphs[digit] is not None:
                img.alpha_composite(glyphs[digit].resize((half, half), Image.LANCZOS), (i * half, 0))
        return img
    sample = name_sample(data, 'ABC', width)
    if sample is None:
        return None
    img = Image.new('RGBA', (width, width // 2), DARK)
    sample.thumbnail(img.size, Image.LANCZOS)
    img.alpha_composite(sample, ((width - sample.width) // 2, (img.height - sample.height) // 2))
    return img


# ---------------------------------------------------------------- what an import brings

def _looks(data: bytes) -> list | None:
    """The pictures of a number file's digits, or None (not a file the app reads)."""
    try:
        return [(img.size, img.tobytes()) for t in rx3.textures(data)
                if (img := rx3.to_image(data, t).convert('RGBA'))]
    except Exception:  # noqa: BLE001 - any parse error
        return None


class Incoming:
    """Where each font file an import brings goes (see the module); the items it makes are known to the next ones.
    con = the import's transaction; project = the Project (its file store keeps the files; None = nothing is kept, only
    worked out: share.font_preview); files = the game's; leave_out = the digests of the files the user left out,
    (kind, digest); default_name = the game's name font that takes the place of one left out."""

    def __init__(self, con, project, files, leave_out=frozenset(), default_name: int | None = None):
        self.leave_out, self.default_name = leave_out, default_name
        self.con, self.project, self.files = con, project, files
        self.game = {kind: game_fonts(files, kind) for kind in KINDS}
        self.items: dict[str, dict[int, dict[str, str]]] = {kind: {} for kind in KINDS}  # {font: {file name: digest}}
        self.found: dict[tuple[str, str], tuple[int, str]] = {}  # (kind, digest) -> (font, file name)
        self.marked: dict[tuple[str, str], list[int]] = {}  # (kind, mark) -> fonts
        self.same: dict[tuple, bool] = {}
        self.added: dict[str, set[int]] = {kind: set() for kind in KINDS}  # the items this import made
        self.kept: set[tuple[str, int, str]] = set()  # the files this import keeps: (kind, font, file name)
        self._inks: dict | None = None
        for kind in KINDS:
            for (font,) in con.execute('SELECT id FROM created WHERE kind = ? ORDER BY id', (kind,)):
                self.items[kind][font] = {}
            for font, name, dig in con.execute('SELECT id, name, digest FROM equipment_files WHERE kind = ? '
                                               'ORDER BY id, name', (kind,)):
                if font in self.items[kind]:
                    self.items[kind][font][name] = dig
                    self.found.setdefault((kind, dig), (font, name))
            for font, value in con.execute('SELECT id, value FROM fields WHERE kind = ? AND field = ? ORDER BY id',
                                           (kind, MARKS)):
                for mark in json.loads(value) or []:
                    self.marked.setdefault((kind, mark), []).append(font)

    def _same_as_game(self, kind: str, font: int, color: int | None, data: bytes, dig: str) -> bool:
        key = (kind, font, color, dig)
        if key not in self.same:
            theirs = self.files.read(path(kind, font, color or 0))
            theirs = plain(theirs) if theirs else None
            same = theirs == data
            if not same and theirs is not None and kind == NUMBER:
                mine = _looks(data)
                same = mine is not None and mine == _looks(theirs)
            self.same[key] = same
        return self.same[key]

    def _keep(self, kind: str, font: int, name: str, data: bytes, dig: str, mark: str | None, title: str | None) -> None:
        if self.project is not None:
            self.project.keep_font(self.con, kind, font, name, data, mark, title)
        self.kept.add((kind, font, name))
        if font not in self.items[kind]:
            self.items[kind][font] = {}
            self.added[kind].add(font)
        self.items[kind][font][name] = dig
        self.found.setdefault((kind, dig), (font, name))
        if mark and font not in self.marked.setdefault((kind, mark), []):
            self.marked[kind, mark].append(font)

    def _new(self, kind: str, wanted) -> int:
        taken = self.items[kind].keys() | self.game[kind].keys()
        if isinstance(wanted, int) and 0 < wanted and wanted not in taken:
            return wanted
        return next(f for f in range(1, len(taken) + 2) if f not in taken)

    def number(self, font, color, data: bytes | None, mark: str | None, shown=None, title: str | None = None
               ) -> tuple[int, int] | None:
        """The (font, color code) a kit gets for the number file `data`. font = its id in the source when the file is
        one of a font (else None: a file made for a team), color = its color code there (None = any free one), shown =
        the color its digits show ([r, g, b], when the package gives no file), title = the name of a new item. None =
        nothing to go by."""
        if not data:
            if isinstance(font, int) and color in self.game[NUMBER].get(font, ()):
                return font, color
            return self.instead(shown, color)
        data = plain(data)
        dig = digest(data)
        if isinstance(font, int) and color in self.game[NUMBER].get(font, ()) \
                and self._same_as_game(NUMBER, font, color, data, dig):
            return font, color
        if (NUMBER, dig) in self.leave_out:
            return self.instead(shown or ink(data, dig), color)
        if (NUMBER, dig) in self.found:
            known, name = self.found[NUMBER, dig]
            return known, int(name)
        for known in self.marked.get((NUMBER, mark), []):
            have = self.items[NUMBER].get(known)
            if have is None:
                continue
            free = [c for c in COLORS if str(c) not in have]
            if free:
                code = color if color in free else free[0]
                self._keep(NUMBER, known, str(code), data, dig, mark, title)
                return known, code
        new = self._new(NUMBER, font)
        code = color if color in COLORS else 0
        self._keep(NUMBER, new, str(code), data, dig, mark, title)
        return new, code

    def name(self, font, data: bytes | None, mark: str | None, title: str | None = None) -> int | None:
        """The font a kit gets for the name font file `data` (font = its id in the source, None = a file made for a
        team); None = the package has no file and the game no such font: the kit keeps the one it has."""
        if not data:
            return font if font in self.game[NAME] else None
        data = plain(data)
        dig = digest(data)
        if font in self.game[NAME] and self._same_as_game(NAME, font, None, data, dig):
            return font
        if (NAME, dig) in self.leave_out:
            return self.default_name
        if (NAME, dig) in self.found:
            return self.found[NAME, dig][0]
        new = self._new(NAME, font)
        self._keep(NAME, new, NAME_FILE, data, dig, mark, title or kitfonts.family_name(data))
        return new

    def instead(self, shown, color: int | None = None) -> tuple[int, int] | None:
        """The game's number file (font, color code) for digits that show the color `shown` and have no file of their
        own: the closest color; without a color to go by, the plain font."""
        near = closest(shown, self.game_inks())
        if near is not None:
            return near[0]
        plain_colors = self.game[NUMBER].get(FALLBACK_FONT) or []
        return (FALLBACK_FONT, color if color in plain_colors else plain_colors[0]) if plain_colors else None

    def game_inks(self) -> dict[tuple[int, int], list[int]]:
        if self._inks is None:
            self._inks = game_inks(self.files, self.game[NUMBER])
        return self._inks


# ---------------------------------------------------------------- the project's fonts as if the game had them

class Overlay:
    """The game's files with the project's fonts as if the game had them (number and name fonts of a kit's preview),
    each read when asked for (a project may keep hundreds). Equal overlays are equal: kitprint keeps its cache."""

    def __init__(self, files, project):
        self.files, self.project = files, project
        self.stamp = project.font_stamp()

    def __hash__(self):
        return hash((id(self.files), id(self.project), self.stamp))

    def __eq__(self, other):
        return isinstance(other, Overlay) and other.files is self.files and other.project is self.project \
            and other.stamp == self.stamp

    def __getattr__(self, name):
        return getattr(self.files, name)

    def read(self, p: str):
        if m := re.search(r'kitnumbers/kitnumbers_(\d+)_(\d+)\.rx3$', p.lower()):
            own = self.project.equipment_file(NUMBER, int(m.group(1)), m.group(2))
        elif m := re.search(r'jerseyfonts/font_(\d+)\.ttf$', p.lower()):
            own = self.project.equipment_file(NAME, int(m.group(1)), NAME_FILE)
        else:
            own = None
        return own if own is not None else self.files.read(p)

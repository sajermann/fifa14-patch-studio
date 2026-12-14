"""What the patch can hold of the items the project may keep more of than the game's database stores.

The project keeps as many items of a limited kind as the user wants (generic eyes and hair, boots, goalkeeper gloves,
balls), each under a code of the project (any number up to PROJECT_MAX). The game's database field that points at them
is small (the eyes' `eyecolorcode`: 1-8; the hair's `hairtypecode`: 0-127, of which the game itself uses 122; the beard's
`facialhairtypecode`: 0-15 seen working, of which the game uses 0-7; boots and
balls: 1-255; gloves: 1-127), so the patch can only hold the items that fit in the codes the game does not use itself.

Each build fits the visible items into those codes (`fit`):
  - the most used items go in (who uses them: `uses`), each under a code the field holds (its own code when it is
    free there), and their wearers get that code in the patch;
  - the rest are over the limit: the build refuses them, unless the user picks the build action SUBSTITUTE for that
    kind, which gives their wearers a game's own item for that build only (nothing is saved: the player keeps his
    item in the project): the game's most used one, or, for a kind whose Limit says `nearest` (the hair), the game's
    item that looks closest to each one left out (Fit.substitutes; the most used when it cannot tell);
  - wearers of an item of the project left out of the patch (hidden, or still without its files) get the substitute
    too; so do wearers of a code nobody keeps that the field cannot hold (a package of a patch with a wider field may
    bring one without its files); a code nobody keeps that fits stays as it is (the issues say so).

The kit fonts (f14mod.fontitems) are worn by kits, not by players (owner KIT):
  - a name font is a limited kind like the others (SUBSTITUTE: the game's most used font; the name's color is in the
    database, so it never changes);
  - a number font is not one item per code: every font id holds 20 color codes, each a file of its own, and a kit asks
    for a (font, color). While there is a free id for each font they go in whole, under an id each. When there are more
    fonts than ids (NumberFit), only the files some kit uses go in, and fonts share an id, each under color codes the
    others left free: the same files, so the same digits and the same colors. Only past that (free ids x 20 files) is
    something over the limit, and SUBSTITUTE gives each of those kits the file of the patch whose digits show the
    closest color, whatever its font.
`FittedProject` is the project as the builder reads it with a fit applied (codes rewritten in the saved fields, the
generic files and the boots, gloves and balls under their patch codes).

To let the patch hold more (a wider database field), raise the limit's `high` in LIMITS: everything follows.
"""
from dataclasses import dataclass, field
from typing import Callable

from . import fontitems

PROJECT_MAX = 9999  # codes the project may give its own items (only the patch is limited)
GEAR = ('boot', 'glove', 'ball')  # limited kinds whose items the builder reads one by one (FittedProject)
KIT = 'kit'  # Limit.owner of the kit fonts: the teams' kits (their `print`) point at them
SUBSTITUTE = 'substitute'  # build action: the items over the limit become the game's most used one, for one build


@dataclass(frozen=True)
class Limit:
    kind: str  # the project's kind of the items (Project.created(kind))
    owner: str  # who wears them: the kind whose saved fields point at them
    column: str  # the field of `owner` holding the item's code
    low: int  # the codes the game's database field holds
    high: int
    fill_keys: tuple[str, ...] = ()  # the keys of a real face's fill (facefill) that may point at one too: rewritten
    # the same way
    nearest: bool = False  # SUBSTITUTE gives each item left out the game's closest one (fit's `nearest`)

    def patch_codes(self) -> range:
        return range(self.low, self.high + 1)


LIMITS: dict[str, Limit] = {
    'eyes': Limit('eyes', 'player', 'eyecolorcode', 1, 8, fill_keys=('eyes',)),
    'hair': Limit('hair', 'player', 'hairtypecode', 1, 127, fill_keys=('hair', 'hairlod'), nearest=True),
    # the database holds 0-31, but only 0-15 were seen working in the game (a commercial patch's beards 8-15)
    'beard': Limit('beard', 'player', 'facialhairtypecode', 1, 15),
    'boot': Limit('boot', 'player', 'shoetypecode', 1, 255),
    'glove': Limit('glove', 'player', 'gkglovetypecode', 1, 127),
    'ball': Limit('ball', 'team', 'balltype', 1, 255),
    'numberfont': Limit('numberfont', KIT, 'numberfonttype', 0, 255),
    'namefont': Limit('namefont', KIT, 'jerseynamefonttype', 0, 255),
}


@dataclass
class Fit:
    """How the visible items of one limited kind go into the patch (see the module)."""
    kind: str
    capacity: int  # codes the patch has for the project's items
    codes: dict[int, int] = field(default_factory=dict)  # item code -> patch code (the items that go in)
    over: list[int] = field(default_factory=list)  # visible items left out by the limit (most used first)
    substitute: int | None = None  # the game's most used code
    game: frozenset = frozenset()  # the game's own codes (never rewritten)
    known: frozenset = frozenset()  # every item code of the project (visible or not)
    substitutes: dict[int, int] = field(default_factory=dict)  # item code -> the game's closest (a `nearest` limit)
    nearest: bool = False  # the limit's rule (Limit.nearest)
    high: int | None = None  # the highest code the game's field holds (Limit.high; None = not checked)

    def substitute_of(self, code: int) -> int | None:
        """The game's item that takes the place of an item left out of the patch."""
        return self.substitutes.get(code, self.substitute)

    def as_dict(self, uses: dict[int, int] | None = None) -> dict:
        uses = uses or {}
        return {'kind': self.kind, 'capacity': self.capacity, 'fits': sorted(self.codes), 'over': list(self.over),
                'substitute': self.substitute, 'over_uses': sum(uses.get(c, 0) for c in self.over),
                'substitutes': {str(c): self.substitute_of(c) for c in self.over},
                'rule': 'nearest' if self.nearest else 'most_used'}

    def mapping(self, substitute: bool) -> dict[int, int] | None:
        """{project code: patch code} for one build; None when items are over the limit and the user did not pick
        SUBSTITUTE (the build cannot go on)."""
        if self.over and not substitute:
            return None
        out = dict(self.codes)
        out.update((c, self.substitute_of(c)) for c in self.over if self.substitute_of(c) is not None)
        return out

    def patch_code(self, code, mapping: dict[int, int]):
        """The code a wearer gets in the patch: the game's own stay, the project's as mapped (an item left out of the
        patch, or a code the field cannot hold: the substitute), any other as it is."""
        if not isinstance(code, int) or code in self.game:
            return code
        if code in mapping:
            return mapping[code]
        outside = self.high is not None and code > self.high
        if (code in self.known or outside) and self.substitute_of(code) is not None:
            return self.substitute_of(code)
        return code


def fit(limit: Limit, game_codes, items, uses: dict[int, int], known=(), nearest=None) -> Fit:
    """The fit of the visible items (their codes) of `limit`'s kind. game_codes: the codes the game has its own
    item of; uses: {code: how many wear it} (the game's codes too: the substitute is the most used of those);
    known: every item code of the project (the hidden ones too); nearest(code) -> the game's code that looks
    closest to that item, or None (a `nearest` limit: asked for every item left out)."""
    game = frozenset(game_codes)
    free = [c for c in limit.patch_codes() if c not in game]
    ranked = sorted(dict.fromkeys(items), key=lambda c: (-uses.get(c, 0), c))
    going, over = ranked[:len(free)], ranked[len(free):]
    codes = {c: c for c in going if c in free}  # an item whose own code the field holds keeps it
    left = iter(c for c in free if c not in codes)
    for c in going:
        if c not in codes:
            codes[c] = next(left)
    substitute = min(game, key=lambda c: (-uses.get(c, 0), c)) if game else None
    known = frozenset(known) | frozenset(items)
    substitutes = {}
    if limit.nearest and nearest is not None:
        for c in sorted(known - set(codes) - game):
            found = nearest(c)
            if found is not None and found in game:
                substitutes[c] = found
    return Fit(limit.kind, len(free), codes, over, substitute, game, known, substitutes, limit.nearest,
               limit.high)


@dataclass
class NumberFit:
    """How the project's number fonts go into the patch (see the module). A file = (font of the project, color code);
    files: where each one that goes in is in the patch. The rest as Fit, so the issues, the screens and the build
    treat every kind the same way."""
    kind: str
    capacity: int  # files the patch has room for: free font ids x color codes
    files: dict[tuple[int, int], tuple[int, int]] = field(default_factory=dict)
    over: list[int] = field(default_factory=list)  # visible fonts with a file some kit uses left out (most used first)
    over_files: list[tuple[int, int]] = field(default_factory=list)
    game: dict[int, list[int]] = field(default_factory=dict)  # {font: [color codes]} of the game's own
    known: frozenset = frozenset()
    total: int = 0  # files of the visible fonts that want in
    ink_of: Callable = lambda font, color: None  # the color the digits of a file of the project show ([r, g, b])
    game_inks: Callable = dict  # () -> {(font, color code): [r, g, b]} of the game's files
    high: int = 255
    _close: dict = field(default_factory=dict)
    _inks: dict | None = None  # {(font, color code) of the patch: the color its digits show}

    nearest = True

    @property
    def codes(self) -> dict[int, int]:
        """{font of the project: its id in the patch} (the first one, when its files are under more than one id)."""
        out: dict[int, int] = {}
        for (font, _), (patch_font, _) in self.files.items():
            out.setdefault(font, patch_font)
        return {font: patch_font for font, patch_font in out.items() if font not in self.over}

    def closest(self, font: int, color: int) -> tuple[tuple[int, int], float | None]:
        """((font, color code) of the patch, how different its color looks) that takes the place of a file left out:
        the closest of the game's and of the project's that go in."""
        if (font, color) not in self._close:
            if self._inks is None:
                self._inks = dict(self.game_inks())
                self._inks.update((place, found) for file, place in self.files.items()
                                  if (found := self.ink_of(*file)))
            near = fontitems.closest(self.ink_of(font, color), self._inks)
            if near is None:  # nothing to compare: the plain font, in the same color code when it has it
                codes = self.game.get(fontitems.FALLBACK_FONT) or [color]
                near = ((fontitems.FALLBACK_FONT, color if color in codes else codes[0]), None)
            self._close[font, color] = near
        return self._close[font, color]

    def substitute_of(self, font: int) -> int | None:
        left = next((f for f in self.over_files if f[0] == font), None)
        return self.closest(*left)[0][0] if left else None

    def as_dict(self, uses: dict | None = None) -> dict:
        """As Fit.as_dict (uses: {(font, color code): kits}); substitutes: {font: the game's}; color_off: the files
        whose closest color the eye tells apart (fontitems.COLOR_OFF)."""
        uses = uses or {}
        off = [f for f in self.over_files if (d := self.closest(*f)[1]) is None or d > fontitems.COLOR_OFF]
        return {'kind': self.kind, 'capacity': self.capacity, 'fits': sorted(self.codes), 'over': list(self.over),
                'substitute': None, 'over_uses': sum(uses.get(f, 0) for f in self.over_files),
                'substitutes': {str(f): self.substitute_of(f) for f in self.over}, 'rule': 'color',
                'files': self.total, 'over_files': len(self.over_files), 'color_off': len(off)}

    def mapping(self, substitute: bool) -> dict | None:
        if self.over_files and not substitute:
            return None
        return {**self.files, **{f: self.closest(*f)[0] for f in self.over_files}}

    def patch_file(self, font, color, mapping: dict) -> tuple:
        """The (font, color code) a kit gets in the patch: the game's own stay, the project's as mapped; a font left
        out of the patch (hidden, without that color) or one no field can hold: the closest color."""
        if font in self.game and (font, color) not in mapping:
            return font, color
        if (font, color) in mapping:
            return mapping[font, color]
        if font in self.known or font > self.high:
            return self.closest(font, color)[0]
        return font, color


def fit_numbers(game: dict[int, list[int]], items: dict[int, list[int]], uses: dict[tuple[int, int], int], known=(),
                ink_of=None, game_inks=None, limit: Limit = LIMITS['numberfont']) -> NumberFit:
    """The fit of the project's number fonts (see the module). game: {font: [color codes]}; items: the visible ones
    with their files' color codes; uses: {(font, color code): how many kits show it}."""
    free = [f for f in limit.patch_codes() if f not in game]
    ranked = sorted(items, key=lambda f: (-sum(uses.get((f, c), 0) for c in items[f]), f))
    out = NumberFit('numberfont', len(free) * len(fontitems.COLORS), game=game, known=frozenset(known) | set(items),
                    total=sum(len(c) for c in items.values()), high=limit.high)
    out.ink_of = ink_of or out.ink_of
    out.game_inks = game_inks or out.game_inks
    if len(ranked) <= len(free):  # an id each: every file goes, under its own color code
        own = {f: f for f in ranked if f in free}
        left = iter(f for f in free if f not in own)
        for f in ranked:
            place = own[f] if f in own else next(left)
            out.files.update(((f, c), (place, c)) for c in items[f])
        return out
    room = {f: set(fontitems.COLORS) for f in free}  # {patch font: color codes still free}

    def put(font: int, colors: list[int]) -> None:
        empty = [f for f in room if len(room[f]) == len(fontitems.COLORS)]
        started = [f for f in room if f not in set(empty)]
        place = next((f for f in started if room[f].issuperset(colors)), None)  # the same color codes are free there
        if place is None:
            place = font if font in empty else empty[0] if empty else None
        if place is None:  # enough room for all of them, under other codes
            place = next((f for f in started if len(room[f]) >= len(colors)), None)
        for c in colors:
            where = place if place is not None else next((f for f in started if room[f]), None)
            if where is None:
                out.over_files.append((font, c))
                continue
            code = c if c in room[where] else min(room[where])
            room[where].discard(code)
            out.files[font, c] = (where, code)
    for used in (True, False):  # the files some kit shows first; the others while there is room
        for font in ranked:
            colors = [c for c in items[font] if bool(uses.get((font, c))) == used]
            if used and colors:
                put(font, colors)
            elif colors:
                before = len(out.over_files)
                put(font, colors)
                del out.over_files[before:]  # nobody shows them: left out and nothing changes in the game
    out.over = list(dict.fromkeys(f for f, _ in out.over_files))
    return out


class FittedProject:
    """A read view of the project with fits applied (`mappings`: {kind: {project code: patch code}}): the wearers'
    saved codes rewritten, the generic files and the boots, gloves and balls under their patch codes (the ones left out
    are not written)."""

    def __init__(self, project, fits: dict[str, Fit], mappings: dict[str, dict[int, int]]):
        self._project = project
        self._fits = fits
        self._mappings = mappings
        # {kind: {patch code: project code}} of the boots, gloves and balls that go in
        self._gear = {k: {patch: code for code, patch in fits[k].codes.items()} for k in GEAR if k in fits}

    def __getattr__(self, name):
        return getattr(self._project, name)

    def _values(self, kind: str, values: dict) -> dict:
        out = values
        for name, mapping in self._mappings.items():
            limit, f = LIMITS[name], self._fits[name]
            if limit.owner != kind:
                continue
            if limit.column in out:
                code = f.patch_code(out[limit.column], mapping)
                if code != out[limit.column]:
                    out = {**out, limit.column: code}
            for key in limit.fill_keys:  # (the kit fonts are in no entity's fields: patch_print)
                face = out.get('face')
                if isinstance(face, dict) and key in (face.get('fill') or {}):
                    old = face['fill'][key]
                    code = f.patch_code(old, mapping)
                    if code != old:
                        out = {**out, 'face': {**face, 'fill': {**face['fill'], key: code}}}
        return out

    def _source(self, kind: str, oid: int) -> int:
        """The project's code of the item a patch code holds (any other id as it is)."""
        return self._gear.get(kind, {}).get(oid, oid)

    def created(self, kind: str) -> list[int]:
        if kind not in self._gear:
            return self._project.created(kind)
        return sorted(self._gear[kind])

    def edited(self, kind: str) -> list[int]:
        return [c for c in self._project.edited(kind) if c not in self._gear.get(kind, ())]

    def picture(self, kind: str, oid: int, slot: str):
        return self._project.picture(kind, self._source(kind, oid), slot)

    def equipment_files(self, kind: str, oid: int) -> dict[str, bytes]:
        return self._project.equipment_files(kind, self._source(kind, oid))

    def fields(self, kind: str, oid: int) -> dict:
        return self._values(kind, self._project.fields(kind, self._source(kind, oid)))

    def all_fields(self, kind: str) -> dict[int, dict]:
        return {i: self._values(kind, v) for i, v in self._project.all_fields(kind).items()}

    def generic_files(self, parts: tuple[str, ...] | None = None) -> dict[str, dict[int, dict[str, bytes]]]:
        out = self._project.generic_files(parts)
        for name, mapping in self._mappings.items():
            if name in out:
                game = self._fits[name].game
                kept = {c: v for c, v in out[name].items() if c in game}  # the game's own given a new file
                kept.update((mapping[c], v) for c, v in out[name].items()
                            if c not in game and c in mapping and c in self._fits[name].codes)
                out[name] = kept
        return out


    def patch_print(self, values: dict) -> dict:
        """The fonts of a kit (fontitems.NUMBER_KEYS and NAME_KEY of teamkits.PRINT) under the ids of the patch; only
        the ones that change."""
        out = {}
        numbers, names = self._fits.get('numberfont'), self._fits.get('namefont')
        if numbers is not None:
            for font_key, color_key in fontitems.NUMBER_KEYS:
                old = values.get(font_key), values.get(color_key)
                if isinstance(old[0], int) and isinstance(old[1], int):
                    new = numbers.patch_file(*old, self._mappings['numberfont'])
                    if new != old:
                        out[font_key], out[color_key] = new
        if names is not None:
            old = values.get(fontitems.NAME_KEY)
            new = names.patch_code(old, self._mappings['namefont'])
            if new != old:
                out[fontitems.NAME_KEY] = new
        return out

    def patch_fonts(self) -> list[tuple[str, str, int, str]]:
        """[(game path, kind, font, file name)] of every font file the patch takes from the project: the items that
        go in, under their ids of the patch, and the game's own fonts given new files."""
        out = []
        for kind in fontitems.KINDS:
            f = self._fits.get(kind)
            if f is None:
                continue
            for font, names in self._project.equipment_names(kind).items():
                for name in names:
                    if font in f.game:
                        out.append((fontitems.path(kind, font, name), kind, font, name))
                    elif kind == fontitems.NUMBER and (font, int(name)) in f.files:
                        out.append((fontitems.path(kind, *f.files[font, int(name)]), kind, font, name))
                    elif kind == fontitems.NAME and font in f.codes:
                        out.append((fontitems.path(kind, f.codes[font], name), kind, font, name))
        return sorted(out)


class LimitError(ValueError):
    """Items over the patch's limit and the user did not pick SUBSTITUTE for them; `kinds` names the kinds."""

    def __init__(self, kinds: list[str]):
        super().__init__('patch_limit_over: ' + ', '.join(kinds))
        self.kinds = kinds


def apply(project, fits: dict[str, Fit], actions=()) -> 'FittedProject':
    """The project as the builder reads it (FittedProject). actions: the build actions the user picked
    ('<kind>:substitute'). Raises LimitError when a kind is over its limit without SUBSTITUTE."""
    mappings, refused = {}, []
    for name, f in fits.items():
        mapping = f.mapping(f'{name}:{SUBSTITUTE}' in set(actions))
        if mapping is None:
            refused.append(name)
        else:
            mappings[name] = mapping
    if refused:
        raise LimitError(refused)
    return FittedProject(project, fits, mappings)

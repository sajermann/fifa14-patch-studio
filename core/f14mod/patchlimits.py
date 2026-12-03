"""What the patch can hold of the items the project may keep more of than the game's database stores.

The project keeps as many items of a limited kind as the user wants (generic eyes and hair today; boots next), each
under a code of the project (any number up to PROJECT_MAX). The game's database field that points at them is small (the
eyes' `eyecolorcode`: 1-8; the hair's `hairtypecode`: 0-127, of which the game itself uses 122), so the patch can only
hold the items that fit in the codes the game does not use itself.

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
`FittedProject` is the project as the builder reads it with a fit applied (codes rewritten in the saved fields, the
generic files under their patch codes).

To let the patch hold more (a wider database field), raise the limit's `high` in LIMITS: everything follows.
"""
from dataclasses import dataclass, field

PROJECT_MAX = 9999  # codes the project may give its own items (only the patch is limited)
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


class FittedProject:
    """A read view of the project with fits applied (`mappings`: {kind: {project code: patch code}}): the wearers'
    saved codes rewritten, the generic files under their patch codes (the ones left out are not written)."""

    def __init__(self, project, fits: dict[str, Fit], mappings: dict[str, dict[int, int]]):
        self._project = project
        self._fits = fits
        self._mappings = mappings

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
            for key in limit.fill_keys:
                face = out.get('face')
                if isinstance(face, dict) and key in (face.get('fill') or {}):
                    old = face['fill'][key]
                    code = f.patch_code(old, mapping)
                    if code != old:
                        out = {**out, 'face': {**face, 'fill': {**face['fill'], key: code}}}
        return out

    def fields(self, kind: str, oid: int) -> dict:
        return self._values(kind, self._project.fields(kind, oid))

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

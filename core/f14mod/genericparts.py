"""Generic eyes, hair and beards a package brings that the game does not have (a patch of the source added its own
codes).

A player with a generic head (headclasscode 1) is drawn from codes: his eyes are heads/eyes_<eyecolorcode>_1_textures
and his hair hair/hair_<hairtypecode>_1_0 + hair_<hairtypecode>_1_textures (+ hairlod/hairlod_<hairtypecode>_1_0 seen
from afar). A patch may add codes of its own (a new eye color 8, a new hair 123); a player exported from it keeps that
code, and a game without the file shows the eyes checkered and the player bald.
A beard (facialhairtypecode) is drawn into the skin of the generic head: faces/face_0_1_0_<eyebrowcode>_
<sideburnscode>_<facialhaircolorcode>_<facialhairtypecode>_<skintypecode>_<skintonecode>_textures, one file per
combination (BEARD_KEYS; FIFA 14 has beards 0-7, 630 files each). A game without the files of a player's combination
shows his whole face and neck checkered. A patch's own beard may lack some combinations (the commercial patch's beards
8-15 have no sideburns: 315 files each): the patch writes the one without sideburns in their place (game_paths).

Two patches may add the same code with different files, so a file is known by its content, never by its code (a
texture by its pictures, so the same part saved again by another tool is still the same; hair: its model and texture
only, the hair seen from afar is an extra a patch may lack: kept when it comes, completed when the project's lacked it):
  - the game already has the code: the player uses the game's file (the code stays; the game's codes are never
    replaced, a project has few free codes), only when it looks the same as the game's (a patch that redrew the
    game's eyes 3 or hair 50 brings other ones: they go on as below);
  - the project already keeps the same files (same digest) under some code: the player takes that code;
  - else the files go into the project under the first code free in the game and in the project (the package's own
    code when it is free), and the player's code is rewritten to it;
  - no code left (the project's codes go up to patchlimits.PROJECT_MAX): the game's code that looks closest (eyes:
    the nearest average color; hair: the model of the nearest size), and the import says so.
The project keeps them as items of the screens Eyes and Hair (f14mod.project.GENERIC_ITEMS) and the patch writes them
at the game's generic paths, under the codes the database field holds (f14mod.patchlimits: the items left out become
the game's most used eyes / closest hair), so every screen (preview, the code lists) sees them as the game's own
(Overlay).
"""
import hashlib
import re
import struct

from PIL import ImageStat

from . import facefill, fields, fifa14, rx3

BEARD_PATH = 'data/sceneassets/faces/face_0_1_0_{eyebrow}_{sideburns}_{color}_{{}}_{skintype}_{tone}_textures.rx3'
BEARD_FILE = re.compile(r'/face_0_1_0_(\d+)_(\d+)_(\d+)_(\d+)_(\d+)_(\d+)_textures\.rx3$')
BEARD_KEYS = {key: BEARD_PATH.format(**dict(zip(('eyebrow', 'sideburns', 'color', 'skintype', 'tone'), key.split('_'))))
              for key in fifa14.BEARD_KEYS}  # {file key: path with the beard code to fill in}
PATHS = {
    'eyes': {'eyes': facefill.EYES_PATH},
    'hair': dict(facefill.HAIR_PATHS),
    'beard': BEARD_KEYS,
}
NEEDED = {'eyes': ('eyes',), 'hair': ('hair', 'hair_textures'), 'beard': ()}  # without these the part is not whole
FIELD = {'eyes': 'eyecolorcode', 'hair': 'hairtypecode', 'beard': 'facialhairtypecode'}


def code_range(part: str) -> tuple[int, int]:
    """The codes the project can give the part (the patch fits them into the field's bits: f14mod.patchlimits); hair 0
    is no hair, beard 0 a face without a beard (the game's own)."""
    spec = fields.BY_NAME['player'][FIELD[part]]
    return max(spec.min, 1), spec.max


def paths(part: str, code: int) -> dict[str, str]:
    """{kind: game path} of the part's files under a code."""
    return {kind: path.format(code) for kind, path in PATHS[part].items()}


def whole(part: str, files: dict) -> bool:
    if part == 'beard':  # any of its combinations (a patch's beard may lack some: game_paths)
        return any(files.get(kind) for kind in BEARD_KEYS)
    return all(files.get(kind) for kind in NEEDED[part])


def beard_key(path: str) -> tuple[int, str] | None:
    """(beard code, file key) of a generic face path, or None."""
    m = BEARD_FILE.search(path.lower())
    if not m:
        return None
    e, s, c, code, k, t = (int(x) for x in m.groups())
    key = f'{e}_{s}_{c}_{k}_{t}'
    return (code, key) if key in BEARD_KEYS else None


def beard_files(files, code: int) -> dict[str, bytes]:
    """{file key: bytes} of a beard of the game (every combination it has)."""
    out = {}
    for path in files.list('data/sceneassets/faces/'):
        found = beard_key(path)
        if found and found[0] == code and (data := files.read(path)) is not None:
            out[found[1]] = data
    return out


def _pixels(data: bytes) -> bytes | None:
    """The pictures of every texture of a textures file (by name), or None (not a texture file the app reads)."""
    try:
        out = []
        for t in sorted(rx3.textures(data), key=lambda t: str(t.get('name'))):
            img = rx3.to_image(data, t).convert('RGBA')
            out.append(str(t.get('name')).encode() + b'\0' + struct.pack('<2I', *img.size) + img.tobytes())
        return b''.join(out) if out else None
    except (KeyError, IndexError, ValueError, OSError, TypeError, struct.error):  # not a texture the app reads
        return None


def digest(part: str, files: dict[str, bytes]) -> str:
    """What tells two parts apart. Eyes: the texture's picture (its pixels), else the file. Hair: its model and the
    pictures of its textures (else the file); the hair seen from afar is not part of it (a patch may lack it: the
    same hair with and without it is the same hair)."""
    h = hashlib.sha1()
    if part == 'beard':  # every combination it has, as files (hundreds of them: never decoded)
        for kind in sorted(k for k in files if k in BEARD_KEYS and files[k]):
            h.update(kind.encode() + b'\0' + len(files[kind]).to_bytes(8, 'little') + files[kind])
        return h.hexdigest()
    if part == 'eyes':
        data = files.get('eyes') or b''
        try:
            img = rx3.to_image(data, rx3.textures(data)[0]).convert('RGBA')
            h.update(b'pixels:' + struct.pack('<2I', *img.size) + img.tobytes())
            return h.hexdigest()
        except (KeyError, IndexError, ValueError, OSError, TypeError, struct.error):  # not a texture the app reads
            pass
        kinds = PATHS[part]
    else:
        kinds = NEEDED[part]
    for kind in kinds:
        data = files.get(kind) or b''
        pixels = _pixels(data) if part == 'hair' and kind == 'hair_textures' else None
        if pixels is not None:
            h.update(kind.encode() + b'\0pixels:' + pixels)
        else:
            h.update(kind.encode() + b'\0' + len(data).to_bytes(8, 'little') + data)
    return h.hexdigest()


def game_codes(files, part: str) -> set[int]:
    """The codes the game has the part of (hair: model and texture; beard: any of its combinations)."""
    if part == 'beard':
        return {found[0] for p in files.list('data/sceneassets/faces/') if (found := beard_key(p))}
    return set(facefill.eyes_codes(files)) if part == 'eyes' else _hair_codes(files)


def _hair_codes(files) -> set[int]:
    rx = re.compile(r'/hair_(\d+)_1_0\.rx3$')
    tx = re.compile(r'/hair_(\d+)_1_textures\.rx3$')
    listed = files.list('data/sceneassets/hair/')
    return {int(m.group(1)) for p in listed if (m := rx.search(p))} & \
        {int(m.group(1)) for p in listed if (m := tx.search(p))}


def _eyes_color(data: bytes) -> tuple[float, ...] | None:
    try:
        img = rx3.to_image(data, rx3.textures(data)[0]).convert('RGB')
    except (KeyError, IndexError, ValueError, OSError, TypeError, struct.error):  # not a texture the app reads
        return None
    w, h = img.size
    return tuple(ImageStat.Stat(img.crop((w // 4, h // 4, 3 * w // 4, 3 * h // 4))).mean)


def _measure(part: str, data: dict[str, bytes]):
    """What nearest() compares: eyes the average color of the middle of the texture, hair the size of its model; a
    beard nothing (nearest gives the game's first code: no beard)."""
    if part == 'beard':
        return None
    if part == 'eyes':
        return _eyes_color(data.get('eyes') or b'')
    model = data.get('hair')
    return len(model) if model else None


def _distance(part: str, a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) if part == 'eyes' else abs(a - b)


class Measured:
    """The game's parts of `codes` measured once (_measure), to find the closest to many parts."""

    def __init__(self, files, part: str, codes):
        self.part, self.codes = part, sorted(codes)
        self.found = []
        for c in self.codes:
            m = _measure(part, {kind: files.read(path) for kind, path in paths(part, c).items() if kind != 'hairlod'})
            if m is not None:
                self.found.append((c, m))

    def nearest(self, data: dict[str, bytes]) -> int | None:
        if not self.codes:
            return None
        mine = _measure(self.part, data)
        if mine is None or not self.found:
            return self.codes[0]
        return min(self.found, key=lambda cm: (_distance(self.part, mine, cm[1]), cm[0]))[0]


def nearest(files, part: str, data: dict[str, bytes], codes: set[int]) -> int | None:
    """The code of `codes` (the game's) whose part looks closest to `data`: eyes by the average color of the middle
    of the texture, hair by the size of its model (a rough match: the import and the build say it was replaced)."""
    return Measured(files, part, codes).nearest(data)


def resolve(part: str, code: int, data: dict[str, bytes], game: set[int], kept: dict[int, str],
            game_same: bool = True, mark: str | None = None) -> tuple[str, int]:
    """Where a part of the package goes (see the module): ('game', code), ('same', code of the project),
    ('new', free code: the files go into the project under it) or ('full', -1: no code left, nearest() decides).
    game = the game's codes of the part; kept = {code: digest} of the project's; game_same = the part looks the same as
    the game's of that code (same_as_game; when it does not, the game's code is not used)."""
    low, high = code_range(part)
    if code in game and game_same:
        return 'game', code
    mark = mark or digest(part, data)  # (the caller's, when it has it already)
    for c, d in sorted(kept.items()):
        if d == mark:
            return 'same', c
    if low <= code <= high and code not in kept and code not in game:
        return 'new', code
    for c in range(low, high + 1):
        if c not in game and c not in kept:
            return 'new', c
    return 'full', -1


def same_as_game(files, part: str, code: int, data: dict[str, bytes]) -> bool:
    """The package's part looks the same as the game's of the same code (digest: eyes the same picture, hair the same
    model and pictures); a code the game lacks the files of counts as the same (nothing to compare)."""
    if part == 'beard':  # the combinations both have
        theirs = beard_files(files, code)
        both = set(theirs) & {k for k, v in data.items() if v}
        return not both or all(theirs[k] == data[k] for k in both)
    theirs = {kind: files.read(path) for kind, path in paths(part, code).items() if kind in NEEDED[part]}
    if not all(theirs.values()):
        return True
    return digest(part, theirs) == digest(part, data)


class Overlay:
    """The game's files with the project's generic parts as if the game had them (preview, code lists, the patch's
    face fill). Equal overlays (same game, same parts) are equal, so the caches keyed by the files keep working."""

    def __init__(self, files, parts: dict[str, bytes], stamp: str):
        self.files, self.stamp = files, stamp
        self._own = {p.lower(): v for p, v in parts.items()}

    def __getattr__(self, name):  # root, _loose... of the game's files
        return getattr(self.files, name)

    def read(self, path: str):
        p = path.lower()
        return self._own[p] if p in self._own else self.files.read(path)

    def exists(self, path: str) -> bool:
        return path.lower() in self._own or self.files.exists(path)

    def list(self, prefix: str) -> list[str]:
        p = prefix.lower()
        return sorted(set(self.files.list(prefix)) | {k for k in self._own if k.startswith(p)})

    def __hash__(self):
        return hash((id(self.files), self.stamp))

    def __eq__(self, other):
        return isinstance(other, Overlay) and other.files is self.files and other.stamp == self.stamp


def game_paths(kept: dict[str, dict[int, dict[str, bytes]]]) -> dict[str, bytes]:
    """{game path: bytes} of the project's generic parts (Project.generic_files)."""
    out = {}
    for part, by_code in kept.items():
        for code, files in by_code.items():
            where = paths(part, code) if part in PATHS else {}
            out.update((where[kind], data) for kind, data in files.items() if kind in where)
            if part == 'beard':  # a combination it lacks: the same one without sideburns
                for kind, path in where.items():
                    e, s, c, k, t = kind.split('_')
                    plain = f'{e}_0_{c}_{k}_{t}'
                    if s == '1' and not files.get(kind) and files.get(plain):  # the game's beards: sideburns 0-1
                        out[path] = files[plain]
    return out


def overlay(files, project) -> 'Overlay':
    """The game's files with the project's generic eyes and hair (Overlay; its kit fonts: fontitems.Overlay)."""
    return Overlay(files, game_paths(project.generic_files(tuple(PATHS))), project.generic_stamp())

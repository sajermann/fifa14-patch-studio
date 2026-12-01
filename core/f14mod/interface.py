"""The pictures of the game's interface other than the main menu's items (those are f14mod.menus): the items of the
career, pause, clubs and seasons menus, the Manager / Player Career pictures, the full-screen backgrounds and the first
loading screen.

A menu item (and a career picture) is one DDS the game draws held to the right, hidden where its own alpha is clear: the
user's picture goes in with the original's fade (menus.tile_picture). A background is a small BIG archive that draws the
screen as a mosaic of textures; one of them gets the user's picture (stretched by the game over the whole screen), its
shape becomes one rectangle the size of the screen and the other shapes draw nothing. The main menu takes the Career's
archive in place of its own (whose movie differs).

The first loading screen is one picture in an SHPI file; the game's own is encrypted (no preview of it), and the game
reads a plain one in its place.

A picture is named by its game path (its `slot` in the project)."""
import io
import os
import struct
import tempfile
from dataclasses import dataclass

from PIL import Image

from . import big, images, menus

TILES = 'data/ui/imgassets/tiles/'
CAREER_PICTURES = ('data/ui/imgassets/cmintro/cmintro_1.dds', 'data/ui/imgassets/cmintro/cmintro_2.dds')
BACKGROUND_FILE = 'data/ui/game/background/{}.big'
LOADING = 'data/fifarna/splash.fsh'
LOADING_SIZE = (1920, 1080)
SHPI_HEADER = 48
SKY = (214, 222, 228)  # behind a background's pieces, where the game draws its animated sky
BACKGROUND_SIZE = (2048, 1024)  # the texture: the game stretches the whole of it over the 16:9 screen
SCREEN = (1280, 720)  # the screen in the units of the shapes
FULL_SCREEN = (1920, 1080)  # the user's picture is cut to the screen's shape at this size


@dataclass(frozen=True)
class Background:
    textures: tuple[str, ...]  # the entries that get the user's picture
    quads: tuple[str, ...]  # their shapes: one rectangle over the screen
    emptied: tuple[str, ...]  # the other shapes: they draw nothing
    shown: str  # the six-fill shape that draws the game's picture
    source: str | None = None  # the background whose archive the patch starts from (None = its own)


_CAREER = Background(('24',), ('25',), ('28', '31', '34', '38'), '25')
# only the backgrounds seen in the game, in the order the game shows them
BACKGROUNDS = {
    'backgroundbootflow': Background(('7', '15'), ('8', '16'), ('19',), '16'),
    'backgroundfifa': Background(_CAREER.textures, _CAREER.quads, _CAREER.emptied, _CAREER.shown, 'backgroundcareer'),
    'backgroundcareer': _CAREER,
}
# group of the screen -> tile folders (the main menu's are the Menus screen's)
TILE_GROUPS = {'career': ('careerhub',), 'countries': ('careerhub/countryshapes',), 'pause': ('pausehub',),
               'clubs': ('clubhub', 'clubmatchlobby', 'clubtransfers'),
               'seasons': ('seasonshub', 'seasonsmatchlobby')}
GROUPS = ('backgrounds', *TILE_GROUPS)

# one shape of a background (1680 bytes, six fills): float32 values that make its first fill a rectangle over the screen
SHAPE_SIZE = 1680
SHAPE_SCALE = {84: BACKGROUND_SIZE[0] / SCREEN[0],
               96: struct.unpack('<f', bytes.fromhex('f9f5fe42'))[0]}  # 127.4804, to the bit
SHAPE_HEIGHT_AT, SHAPE_WIDTH_AT = (132, 260, 292), (192, 224, 256)
FILL_STARTS = (320, 592, 864, 1136, 1408)  # the five other fills: their header stays, the rest is zeroed
FILL_HEADER = 48
SMALL_SHAPE_HEADER = 64


@dataclass(frozen=True)
class Picture:
    slot: str  # the game path
    group: str
    name: str
    size: tuple[int, int]  # the size the screen shows it at (a background: the screen)
    preview: bool = True  # whether the game's own picture can be shown


def _dds_size(data: bytes) -> tuple[int, int] | None:
    if data[:4] != b'DDS ' or len(data) < 20:
        return None
    height, width = struct.unpack('<II', data[12:20])
    return width, height


def background_name(slot: str) -> str | None:
    """The background (BACKGROUNDS) a slot is, None for any other picture."""
    return next((n for n in BACKGROUNDS if BACKGROUND_FILE.format(n) == slot), None)


def source(slot: str) -> str:
    """The game file the patch makes the slot's file from."""
    name = background_name(slot)
    layout = BACKGROUNDS.get(name)
    return BACKGROUND_FILE.format(layout.source) if layout and layout.source else slot


def catalog(files) -> list[Picture]:
    """The pictures this game folder has, in the groups' order."""
    out = []
    loading = files.read(LOADING)
    if loading is not None:
        out.append(Picture(LOADING, 'backgrounds', 'splash', LOADING_SIZE, loading[:4] == b'SHPI'))
    out += [Picture(BACKGROUND_FILE.format(n), 'backgrounds', n, SCREEN) for n in BACKGROUNDS
            if files.exists(BACKGROUND_FILE.format(n)) and files.exists(source(BACKGROUND_FILE.format(n)))]

    def add(path: str, group: str) -> None:
        data = files.read(path)
        size = _dds_size(data) if data is not None else None
        if size and min(size) >= menus.MIN_PICTURE_SIDE:  # smaller ones are icons
            out.append(Picture(path, group, path.rsplit('/', 1)[1][:-len('.dds')], size))

    for path in CAREER_PICTURES:
        add(path, 'career')
    tiles = sorted(files.list(TILES))
    for group, folders in TILE_GROUPS.items():
        for path in tiles:
            folder, _, name = path[len(TILES):].rpartition('/')
            # items are tile_*; the folders also hold icons and panels of other shapes
            if folder in folders and name.endswith('.dds') and (group == 'countries' or name.startswith('tile_')):
                add(path, group)
    return out


def _cover(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """The picture filling `size`, what overflows cut evenly."""
    scale = max(size[0] / picture.width, size[1] / picture.height)
    w, h = max(size[0], round(picture.width * scale)), max(size[1], round(picture.height * scale))
    left, top = (w - size[0]) // 2, (h - size[1]) // 2
    return picture.resize((w, h), Image.LANCZOS).crop((left, top, left + size[0], top + size[1]))


def _compose(entries: dict[str, bytes], shape: str) -> Image.Image:
    """A six-fill shape as the screen draws it, still: each fill is a rectangle (two triangles, six corners) filled
    from the texture it names, its matrix taking a screen point to a texture point."""
    data = entries[shape]
    if len(data) != SHAPE_SIZE:
        raise ValueError(f'unexpected background shape of {len(data)} bytes')
    out = Image.new('RGBA', SCREEN, (*SKY, 255))
    # (where the fill's fields start, where its corners start); the first fill sits in the shape's header
    for base, corners in ((36, 128), *((start, start + 80) for start in FILL_STARTS)):
        entry = str(struct.unpack_from('<I', data, base + 36)[0] + 1)
        a, _, _, d, tx, ty = struct.unpack_from('<6f', data, base + 48)
        points = [struct.unpack_from('<2f', data, corners + 32 * i) for i in range(6)]
        x0, x1 = min(p[0] for p in points), max(p[0] for p in points)
        y0, y1 = min(p[1] for p in points), max(p[1] for p in points)
        size = (round(x1 - x0), round(y1 - y0))
        if entry not in entries or min(size) <= 0:
            continue
        piece = images.decode_dds(entries[entry]).transform(
            size, Image.Transform.EXTENT, (a * x0 + tx, d * y0 + ty, a * x1 + tx, d * y1 + ty), Image.BILINEAR)
        layer = Image.new('RGBA', SCREEN, (0, 0, 0, 0))
        layer.paste(piece, (round(x0), round(y0)))
        out.alpha_composite(layer)
    return out


def _shpi_picture(raw: bytes) -> Image.Image:
    if raw[:4] != b'SHPI' or len(raw) < SHPI_HEADER:
        raise ValueError('the loading screen is not a plain picture')
    width, height = struct.unpack_from('<HH', raw, SHPI_HEADER - 12)
    header = bytearray(128)  # the same DXT1 blocks with a DDS header, which the decoder reads
    header[:4] = b'DDS '
    struct.pack_into('<7I', header, 4, 124, 0x81007, height, width, len(raw) - SHPI_HEADER, 0, 1)
    struct.pack_into('<II4s', header, 76, 32, 4, b'DXT1')
    struct.pack_into('<I', header, 108, 0x1000)
    return images.decode_dds(bytes(header) + raw[SHPI_HEADER:])


def _shpi_file(picture: Image.Image) -> bytes:
    """One DXT1 picture in an SHPI file, its one entry named 'fifa'."""
    buf = io.BytesIO()
    picture.convert('RGB').convert('RGBA').save(buf, 'DDS', pixel_format='DXT1')
    pixels = buf.getvalue()[128:]
    head = b'SHPI' + struct.pack('<II', SHPI_HEADER + len(pixels), 1) + b'G359' + b'fifa' + struct.pack('<I', 32)
    head += b'0' * 8 + struct.pack('<IHH', 0x60 | (16 + len(pixels)) << 8, *picture.size) + bytes(8)
    return head + pixels


def game_picture(raw: bytes, slot: str) -> Image.Image:
    """The game's picture of a slot (raw: its game file). Raises one of images.UNREADABLE."""
    if slot == LOADING:
        return _shpi_picture(raw)
    name = background_name(slot)
    if name is None:
        return images.decode_dds(raw)
    return _compose(images._big_entries(raw), BACKGROUNDS[name].shown)  # noqa: SLF001


def shown_picture(raw: bytes, slot: str, png: bytes) -> Image.Image:
    """The user's picture as the game will draw it in that place (raw: the slot's game file)."""
    picture = Image.open(io.BytesIO(png)).convert('RGBA')
    if slot == LOADING:
        return _cover(picture, LOADING_SIZE)
    if background_name(slot) is None:
        return menus.tile_picture(images.decode_dds(raw), picture)
    return _cover(picture, SCREEN)


def screen_shape(shape: bytes) -> bytes:
    """A background's six-fill shape as one rectangle over the screen."""
    if len(shape) != SHAPE_SIZE:
        raise ValueError(f'unexpected background shape of {len(shape)} bytes')
    out = bytearray(shape)
    values = dict(SHAPE_SCALE)
    values.update({at: SCREEN[1] for at in SHAPE_HEIGHT_AT})
    values.update({at: SCREEN[0] for at in SHAPE_WIDTH_AT})
    for at, value in values.items():
        struct.pack_into('<f', out, at, value)
    for start, end in zip(FILL_STARTS, (*FILL_STARTS[1:], SHAPE_SIZE)):
        out[start + FILL_HEADER:end] = bytes(end - start - FILL_HEADER)
    return bytes(out)


def _background_file(raw: bytes, name: str, picture: Image.Image) -> bytes:
    layout = BACKGROUNDS[name]
    entries = images._big_entries(raw)  # noqa: SLF001
    texture = images.dds(_cover(picture, FULL_SCREEN).resize(BACKGROUND_SIZE, Image.LANCZOS))
    replace = {k: texture for k in layout.textures}
    replace.update({k: screen_shape(entries[k]) for k in layout.quads})
    replace.update({k: entries[k][:SMALL_SHAPE_HEADER] + bytes(len(entries[k]) - SMALL_SHAPE_HEADER)
                    for k in layout.emptied})
    with tempfile.TemporaryDirectory() as tmp:  # big.rebuild reads the archive from a file
        path = os.path.join(tmp, f'{name}.big')
        with open(path, 'wb') as f:
            f.write(raw)
        return big.rebuild(path, replace)


def patch_file(raw: bytes, slot: str, png: bytes) -> bytes:
    """The file the patch writes at `slot`: the game file source(slot) (`raw`) with the user's picture. Raises
    ValueError / KeyError for a game file that is not as expected."""
    picture = Image.open(io.BytesIO(png)).convert('RGBA')
    if slot == LOADING:
        return _shpi_file(_cover(picture, LOADING_SIZE))
    name = background_name(slot)
    if name is None:
        return images.dds(menus.tile_picture(images.decode_dds(raw), picture))
    return _background_file(raw, name, picture)

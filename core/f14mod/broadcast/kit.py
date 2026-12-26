"""What the presentation panels of the broadcast share: the scoreboard look, texts, images and the native animator.

Positions are absolute in the 1280 x 720 movie. The game's
own overlays animate with `_global.gAnimator.Animate(clip, property, target, frames, easing, callback, delay)`; the
same call is used here, so nothing needs a timeline.
"""
import math
import struct

import numpy
from PIL import Image, ImageDraw

from .. import apt, images, overlays, panels, player_portraits

THIS, DATA, FIELD = 1, 3, 4
PAD, RADIUS = 7, 10
WHITE, GREY = overlays.WHITE, overlays.CLOCK_GREY
CENTER = 640
BAR_TOP, BAR_H, GAP, TAB_H = 590, 50, 4, 30
ART = 256  # crests and league logos
DISC, ROWS = 'disc', 'rows'  # shapes other than a whole texture


def pow2(n):
    size = 4
    while size < n:
        size *= 2
    return size


def plain_panel(size, box):
    """The scoreboard's rounded fill without its shadow; the colour goes on outside, so the compression keeps the edge."""
    art = Image.new('RGBA', size, overlays.FILL[:3] + (0,))
    art.putalpha(overlays.rounded(size, box, RADIUS, overlays.FILL).getchannel('A'))
    return art


class Movie(apt.Movie):
    """With text that breaks into lines (the characters in `wrapped`) and clip layers (places with a `clip` depth)."""

    def __init__(self):
        super().__init__()
        self.wrapped, self.parts = [], {}

    def build(self, consts, actions):
        data, movie = super().build(consts, actions)
        data = bytearray(data)
        table = struct.unpack_from('<I', data, movie + 32)[0]
        for char in self.wrapped:
            struct.pack_into('<2I', data, struct.unpack_from('<I', data, table + 4 * char)[0] + 52, 1, 1)
        return bytes(data), movie

    @staticmethod
    def _place(blob, place):
        at = apt.Movie._place(blob, place)
        if getattr(place, 'clip', None):
            blob.patch(at + 4, struct.unpack_from('<I', blob.data, at + 4)[0] | 0x40)
            blob.patch(at + 56, place.clip)
        return at


def disc_geometry(size, points=64) -> bytes:
    """A solid disc in a size x size box, in the format of the game's own mask shapes."""
    r = size / 2
    rim = [(r + r * math.cos(2 * math.pi * k / points), r + r * math.sin(2 * math.pi * k / points)) for k in range(points)]
    total = 0x60 + points * 3 * 32
    out = bytearray(total)
    struct.pack_into('<13I', out, 0, total, 1, 0, 0x10, total - 0x10, 1, 0, 0x10, total - 0x20, 2, 0, 0, 0xFF)
    struct.pack_into('<2I', out, 0x58, points, 0x40)
    for k in range(points):
        for i, point in enumerate(((r, r), rim[k], rim[(k + 1) % points])):
            struct.pack_into('<2f', out, 0x60 + 32 * (3 * k + i), *point)
    return bytes(out)


def shape_file(spec) -> bytes:
    if spec[0] == DISC:
        return disc_geometry(spec[1])
    if spec[0] == ROWS:
        _, image, width, first, last = spec
        out = bytearray(apt.geometry(image, width, last))
        for k, y in enumerate((last, first, first, first, last, last)):  # a texture is read at the vertex's own place
            struct.pack_into('<f', out, 0x64 + 32 * k, y)
        return bytes(out)
    return apt.geometry(*spec)


class Stage(panels.Builder):
    def __init__(self):
        movie = Movie()
        self.package = movie.sprite(frames=0)
        super().__init__(movie, 1280)
        self.items = []

    def put(self, char, x=0, y=0, name=None, scale=1.0, into=None):
        items = self.items if into is None else into
        items.append(apt.Place(len(items) + 1, char, x, y, scale, name=name))

    def panel(self, w, h, dx=0, dy=0, marks=()):
        """A sprite with the rounded panel; its origin is the point (dx, dy) of the panel. marks: vertical dividers."""
        size = pow2(w + 2 * PAD), pow2(h + 2 * PAD)
        art = plain_panel(size, (PAD, PAD, PAD + w, PAD + h))
        for x in marks:
            art.alpha_composite(overlays.rounded(size, (PAD + x, PAD + 9, PAD + x + 1, PAD + h - 9), 0, (255, 255, 255, 40)))
        return self.sprite(art, -PAD - dx, -PAD - dy)

    def stretch(self, w, up):
        """A panel of any height: caps and a stretchable middle, growing up or down from its origin (see size_panel)."""
        cap = PAD + RADIUS
        width = pow2(w + 2 * PAD)
        art = plain_panel((width, 128), (PAD, PAD, PAD + w, PAD + 100))
        image = self.movie.image()
        self.textures[image] = art
        items = []
        for name, rows, inside, y in (('top', (0, cap), -PAD, 0), ('middle', (20, 84), 0, RADIUS),
                                      ('bottom', (PAD + 100 - RADIUS, 128), -RADIUS, 0)):
            part = self.movie.sprite([apt.Place(1, self.rows(image, width, *rows), -PAD, inside - rows[0])])
            self.put(part, 0, y, name, into=items)
        return self.movie.sprite(items)

    def rows(self, image, width, first, last):
        """A shape with some rows of a texture, in their place: its neighbours are the texture's own, so parts of a
        panel meet without a seam."""
        shape = self.movie.shape(image, width, last)
        self.shapes[shape] = ROWS, image, width, first, last
        self.movie.parts[shape] = 0, first, width, last
        return shape

    def text(self, size, color=WHITE, align='left', width=700):
        code = {'left': 0, 'right': 1, 'center': 2}[align]
        char = self.movie.text(self.font, width, size + 12, size, color, align=code)
        x = {'left': 2, 'right': 2 - width, 'center': 2 - width / 2}[align]
        return self.movie.sprite([apt.Place(1, char, x, overlays.text_top(0, size), name='label')])

    def image(self, cx, cy, size, name, into=None, art=ART):
        """The game's image loader, showing art x art pictures at size x size."""
        self.put(self.loader, cx - size / 2, cy - size / 2, name, size / art, into)

    def mask_disc(self, cx, cy, size, count, into):
        """Cut the next `count` items to a disc (a clip layer, as in the game's own panels)."""
        shape = self.movie.shape(0, size, size)
        self.shapes[shape] = DISC, size, size
        self.put(shape, cx - size / 2, cy - size / 2, into=into)
        into[-1].clip = len(into) + count

    def finish(self, full):
        board = self.movie.sprite(self.items)
        self.movie.root_items = [apt.Place(1, board, 0, 0, name='mcClassOverlay')]
        self.movie.exports = [(full, board), (full, board), (f'__Packages.{full}', self.package)]
        return self.movie, board, self.package, self.textures, self.shapes


# ------------------------------------------------------------------ ActionScript

def number(body, value):
    if isinstance(value, int) and -128 <= value <= 127:
        return body.num(value)
    return body.const(f'{value:g}' if isinstance(value, float) else str(value)).to_number()


def path(body, clip):
    """Push this.a.b for 'a.b'; a callable pushes the clip itself."""
    if callable(clip):
        clip()
        return body
    body.reg(THIS)
    for name in clip.split('.') if clip else ():
        body.member(name)
    return body


def put(body, clip, prop, value):
    path(body, clip).const(prop)
    if callable(value):
        value()
    elif isinstance(value, bool):
        body.true() if value else body.false()
    elif isinstance(value, str):
        body.const(value)
    else:
        number(body, value)
    return body.set()


def value(body, column):
    return number(body.reg(DATA), column).get()


def upper(body, push):
    push()
    return player_portraits.capitalize(body)


def translated(body, key):
    return body.const(key).one().global_().const('ltxt').call_method()


_labels = iter(range(1 << 30))


def fill(body, clip, push, width):
    """Text of a label sprite, squeezed into the width."""
    fits = f'fit_{next(_labels)}'
    label = lambda: path(body, clip).member('label')
    put(body, label, 'text', push)
    put(body, clip, '_xscale', 100)
    number(body, width)
    label().member('textWidth').less().not_().jump_if(fits)
    put(body, clip, '_xscale', lambda: (number(body, width * 100), label().member('textWidth').op(0x0D)))
    body.label(fits)


def crest(body, clip, column, size):
    """The team's crest, through the game's own helper (it takes the team ID)."""
    number(body, round(size * 100 / ART))
    path(body, clip)
    value(body, column).const('crest').byte(4).global_().const('getCreationCentreAsset').call_method().pop()


def league_logo(body, clip, column, flag_column, size):
    scale = round(size * 100 / ART)
    number(body, scale)
    path(body, clip)
    value(body, flag_column)
    value(body, column).const('leagueLogos_sm').byte(5).reg(THIS).const('GetLeagueCrestForOverlayHelper')
    body.call_method().pop()
    for prop in ('_xscale', '_yscale'):  # the helper applies its own factor
        put(body, clip, prop, scale)


def animate(body, clip, prop, target, frames, delay=0, easing='out'):
    if callable(delay) or delay:
        delay() if callable(delay) else number(body, delay)
        body.null()
    body.const(easing)
    number(body, frames)
    number(body, target)
    body.const(prop)
    path(body, clip)
    body.byte(7 if callable(delay) or delay else 5).global_().member('gAnimator').const('Animate').call_method().pop()


def appear(body, clip, delay=0, frames=9):
    put(body, clip, '_alpha', 0)
    animate(body, clip, '_alpha', 100, frames, delay)


def grow(body, clip, prop, delay=0, frames=9):
    put(body, clip, prop, 1)
    appear(body, clip, delay, 3)
    animate(body, clip, prop, 100, frames, delay)


def size_panel(body, clip, push_height, up):
    """Height of a stretch() panel, growing up or down from its origin."""
    parts = {name: f'{clip}.{name}' for name in ('top', 'middle', 'bottom')}
    if up:
        put(body, parts['top'], '_y', lambda: (body.zero(), push_height(), body.op(0x0B)))
        put(body, parts['middle'], '_y', lambda: (number(body, RADIUS), push_height(), body.op(0x0B)))
        put(body, parts['bottom'], '_y', 0)
    else:
        put(body, parts['bottom'], '_y', push_height)
    put(body, parts['middle'], '_yscale',
        lambda: (push_height(), number(body, 2 * RADIUS).op(0x0B), number(body, 100).op(0x0C), number(body, 64).op(0x0D)))


def archive(movie, consts, actions, textures, shapes) -> bytes:
    """apt.movie_archive with the wide textures in DXT5, as the game keeps its own: a quarter of the memory."""
    data, movie_at = movie.build(consts, actions)
    return apt.big4([('0', data), *((str(shape + 1), shape_file(spec)) for shape, spec in shapes.items()), ('sg1', b''),
                     *((str(image + 1), texture_file(texture)) for image, texture in textures.items()),
                     ('sg2', b''), ('1', consts.build(movie_at))])


def texture_file(texture):
    """DXT5 from 128 px on. The encoder's alpha is redone: it leaves a faint frame around the panels, while the lowest and
    highest alpha of each block kept exact make clean edges."""
    if texture.width < 128:
        return apt.dds_rgba(texture)
    data = bytearray(images.dds(texture))
    w, h = texture.size
    alpha = numpy.asarray(texture.getchannel('A'), int).reshape(h // 4, 4, w // 4, 4).swapaxes(1, 2).reshape(-1, 16)
    low, high = alpha.min(1), alpha.max(1)
    step = numpy.round((high[:, None] - alpha) * 7 / numpy.maximum(high - low, 1)[:, None]).astype(numpy.uint64)
    code = numpy.array([0, 2, 3, 4, 5, 6, 7, 1], numpy.uint64)[step]  # from the highest to the lowest
    code[high == low] = 0
    bits = (code << (numpy.arange(16, dtype=numpy.uint64) * 3 + 16)).sum(1, dtype=numpy.uint64)
    blocks = numpy.frombuffer(data, '<u8', offset=128).reshape(-1, 2).copy()
    blocks[:, 0] = bits | high.astype(numpy.uint64) | low.astype(numpy.uint64) << numpy.uint64(8)
    data[128:] = blocks.tobytes()
    return bytes(data)


class Panel:
    """One overlay family: build() draws, texts() fills it from the message and open() animates it once."""
    family, name, columns = 0, '', 1

    @property
    def paths(self):
        return [f'data/ui/game/overlays/overlay_{style * 1000 + self.family}.big' for style in (0, *range(2, 9))]

    @property
    def full(self):
        return f'game.overlays.{self.name}'

    def build(self, stage):
        raise NotImplementedError

    def texts(self, body):
        raise NotImplementedError

    def open(self, body):
        raise NotImplementedError

    def methods(self, code):
        """More methods of the class."""

    def build_movie(self):
        stage = Stage()
        self.build(stage)
        return stage.finish(self.full)

    def class_code(self, consts):
        code = overlays.start_overlay_class(consts, self.name)
        # Initialize(name, adjustHorz, adjustVert): centred panels stay in the middle on wide screens
        ctor = next(op for op in code.ops if op[0] == 0x8E)[1][0][1]
        assert ctor.ops[4:6] == [(0x73, ()), (0x73, ())]
        ctor.ops[5] = (0x74, ())
        self.methods(code)

        update = code.body()
        update.reg(THIS).member('mcClassOverlay').null().eq().not_().jump_if('has_clip')
        update.reg(THIS).const('mcClassOverlay').reg(THIS).set().label('has_clip')
        update.reg(2).reg(THIS).member('signature').eq().jump_if('done')
        update.const('|').one().reg(2).const('split').call_method().set_reg(DATA).pop()
        number(update.reg(DATA).member('length'), self.columns).less().jump_if('done')
        update.reg(THIS).const('signature').reg(2).set()
        self.texts(update)
        update.reg(THIS).member('opened').jump_if('done')
        update.reg(THIS).const('opened').true().set()
        self.open(update)
        update.label('done')
        overlays.method(code, 'Update', update, args=((2, 'sData'),), regs=24)

        remove = code.body()
        remove.reg(THIS).member('Shutdown').reg(THIS).byte(2)
        remove.var('cafe').member('utility').member('Delegate').const('Create').call_method()
        remove.const('linear').byte(8).zero().const('_alpha').reg(THIS).byte(6)
        remove.global_().member('gAnimator').const('Animate').call_method().pop()
        overlays.method(code, 'Remove', remove)
        return overlays.finish_overlay_class(code, self.name)

    def overlay(self) -> bytes:
        movie, board, package, textures, shapes = self.build_movie()
        consts = apt.Constants()
        actions = [(package, self.class_code(consts)), (board, overlays.register_code(consts, self.full))]
        return archive(movie, consts, actions, textures, shapes)


# ------------------------------------------------------------------ small art

def drawing(size, paint):
    """An icon drawn at 4x and reduced."""
    scale = overlays.SS
    canvas = Image.new('RGBA', (size[0] * scale, size[1] * scale))
    paint(ImageDraw.Draw(canvas), scale)
    return canvas.resize(size, Image.LANCZOS)


def ball_texture():
    def paint(draw, s):
        draw.ellipse([1 * s, 1 * s, 15 * s - 1, 15 * s - 1], fill=(237, 239, 242, 255))
        draw.regular_polygon((8 * s, 8 * s, 3.1 * s), 5, fill=(26, 29, 34, 255))
        for x, y in ((8, 1.6), (14, 6), (11.8, 13), (4.2, 13), (2, 6)):
            draw.regular_polygon((x * s, y * s, 1.7 * s), 5, fill=(26, 29, 34, 255))
    return drawing((16, 16), paint)

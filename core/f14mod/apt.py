"""Writer for the EA "Apt" UI movies of FIFA 14 (the in-match overlays): characters, frames, an ActionScript
assembler with the EA opcodes, the constant file and the BIG4 archive that holds them with the textures.

Written for our own overlays: nothing is copied from an existing movie. Layout of the format (little endian, absolute
offsets in the file): magic, then free-standing tables; the constant file points at the movie character.
"""
import struct

APT_MAGIC = b'Apt Data:1:7:4\x1a\x00'
CONST_MAGIC = b'Apt constant file\x1a\x00\x00'
SIG = 0x09876543

SHAPE, TEXT, FONT, SPRITE, IMAGE, MOVIE = 1, 2, 3, 5, 7, 9

# PlaceObject flags
HAS_CHARACTER, HAS_MATRIX, HAS_COLOR, HAS_NAME = 0x2, 0x4, 0x8, 0x20

# DefineFunction2 register preload flags
PRELOAD_THIS, SUPPRESS_THIS, SUPPRESS_ARGUMENTS, PRELOAD_SUPER, SUPPRESS_SUPER, PRELOAD_GLOBAL = (
    0x1, 0x2, 0x8, 0x10, 0x20, 0x100)


def rgba(r, g, b, a=255) -> int:
    """A colour as the movie stores it (bytes R, G, B, A)."""
    return r | g << 8 | b << 16 | a << 24


class Blob:
    """A growing file with absolute offsets and pointers patched once the target is known."""

    def __init__(self, head: bytes):
        self.data = bytearray(head)
        self.strings: dict[str, int] = {}

    def align(self, n=4):
        self.data += b'\0' * (-len(self.data) % n)

    def tell(self) -> int:
        return len(self.data)

    def put(self, raw: bytes, align=4) -> int:
        self.align(align)
        at = len(self.data)
        self.data += raw
        return at

    def u32s(self, *values) -> int:
        return self.put(struct.pack(f'<{len(values)}I', *values))

    def string(self, s: str) -> int:
        if s not in self.strings:
            self.strings[s] = self.put(s.encode('latin1') + b'\0', 1)
        return self.strings[s]

    def patch(self, at: int, value: int):
        struct.pack_into('<I', self.data, at, value)


# ---------------------------------------------------------------------------------------------- ActionScript

class Code:
    """Assembler for one action block (EA Apt opcodes). Emitted at its final offset, since arguments are aligned
    on the absolute address. Labels are resolved after the block is complete."""

    def __init__(self, consts: 'Constants', pool: list | None = None):
        self.consts = consts
        self.ops: list = []  # (byte, args) | ('label', name), assembled later
        self.pool: list[str] = [] if pool is None else pool  # shared by the block and its functions

    def body(self) -> 'Code':
        """A function body of this block (same constant pool)."""
        return Code(self.consts, self.pool)

    # constant pool: names used by the pool-indexed opcodes
    def idx(self, name: str) -> int:
        if name not in self.pool:
            self.pool.append(name)
        i = self.pool.index(name)
        assert i < 256, 'constant pool too large for one-byte indexes'
        return i

    def op(self, byte, *args):
        self.ops.append((byte, args))
        return self

    # --- stack
    def zero(self): return self.op(0x59)
    def one(self): return self.op(0x5A)
    def true(self): return self.op(0x73)
    def false(self): return self.op(0x74)
    def null(self): return self.op(0x75)
    def undefined(self): return self.op(0x76)
    def global_(self): return self.op(0x71)
    def pop(self): return self.op(0x17)
    def dup(self): return self.op(0x4C)

    def byte(self, v: int):
        assert -128 <= v <= 127
        return self.op(0xB5, ('b', v))

    def const(self, name: str): return self.op(0xA2, ('i', self.idx(name)))
    def var(self, name: str): return self.op(0xAE, ('i', self.idx(name)))
    def member(self, name: str): return self.op(0xAF, ('i', self.idx(name)))
    def reg(self, r: int): return self.op(0xB9, ('r', r))
    def set_reg(self, r: int): return self.op(0x87, ('u32', r))

    def num(self, v: int):
        if v == 0:
            return self.zero()
        if v == 1:
            return self.one()
        return self.byte(v)

    # --- operations
    def get(self): return self.op(0x4E)
    def set(self): return self.op(0x4F)
    def not_(self): return self.op(0x12)
    def eq(self): return self.op(0x49)
    def less(self): return self.op(0x48)
    def to_number(self): return self.op(0x4A)
    def new_object(self): return self.op(0x40)
    def init_array(self): return self.op(0x42)
    def extends(self): return self.op(0x69)
    def call_method(self): return self.op(0x52)
    def call_function(self): return self.op(0x3D)
    def call_method_pop(self): return self.op(0x5D)
    def call_named_method_pop(self, name: str): return self.op(0xB2, ('i', self.idx(name)))
    def call_named_function_pop(self, name: str): return self.op(0xB0, ('i', self.idx(name)))
    def end(self): return self.op(0x00)

    # --- control flow
    def label(self, name: str):
        self.ops.append(('label', name))
        return self

    def jump(self, name: str): return self.op(0x99, ('branch', name))
    def jump_if(self, name: str): return self.op(0x9D, ('branch', name))

    def function(self, body: 'Code', args=(), regs=2, flags=PRELOAD_THIS | SUPPRESS_ARGUMENTS | SUPPRESS_SUPER):
        """Push a function object: DefineFunction2 with the body assembled inline. args = ((register, name), ...)"""
        return self.op(0x8E, ('function', body, tuple(args), regs, flags))

    # --- assembly
    def emit(self, blob: Blob) -> int:
        """Write the block (constant pool first, then the ops) at the end of blob; return its offset."""
        tables: dict[int, tuple[int, int]] = {}
        self._prepare(blob, tables)
        blob.align()
        start = blob.tell()
        self._emit_into(blob, True, tables)
        return start

    def _prepare(self, blob: Blob, tables: dict):
        """Name and argument tables of every function, written before the code (a body must be contiguous)."""
        for item in self.ops:
            if item[0] == 'label':
                continue
            for kind, *v in item[1]:
                if kind == 'function':
                    body, fargs = v[0], v[1]
                    names = [blob.string(n) for _, n in fargs]
                    args_at = blob.u32s(*[x for (r, _), n in zip(fargs, names) for x in (r, n)]) if fargs \
                        else blob.u32s(0)
                    tables[id(body)] = (blob.string(''), args_at)
                    body._prepare(blob, tables)

    def _emit_into(self, blob: Blob, with_pool: bool, tables: dict):
        if with_pool and self.pool:
            # the pool's index table lives elsewhere in the file: patched after the block
            blob.data += b'\x88'
            blob.align()
            pool_at = blob.tell()
            blob.data += struct.pack('<II', len(self.pool), 0)
        else:
            pool_at = None
        labels: dict[str, int] = {}
        fixups: list[tuple[int, str]] = []
        for item in self.ops:
            if item[0] == 'label':
                labels[item[1]] = blob.tell()
                continue
            byte, args = item
            blob.data.append(byte)
            for kind, *v in args:
                if kind == 'b':
                    blob.data += struct.pack('<b', v[0])
                elif kind in ('i', 'r'):
                    blob.data.append(v[0])
                elif kind == 'u32':
                    blob.align()
                    blob.data += struct.pack('<I', v[0])
                elif kind == 'branch':
                    blob.align()
                    fixups.append((blob.tell(), v[0]))
                    blob.data += b'\0\0\0\0'
                elif kind == 'function':
                    body, fargs, regs, flags = v
                    assert body.pool is self.pool, 'function body must come from Code.body()'
                    blob.align()
                    head = blob.tell()
                    blob.data += b'\0' * 28
                    body_at = blob.tell()
                    body._emit_into(blob, False, tables)
                    size = blob.tell() - body_at
                    name_at, args_at = tables[id(body)]
                    struct.pack_into('<IIBBHII', blob.data, head, name_at, len(fargs), regs, 0, flags, args_at, size)
                    struct.pack_into('<II', blob.data, head + 20, 0x98765432, 0x12345678)
        for at, name in fixups:
            struct.pack_into('<i', blob.data, at, labels[name] - (at + 4))
        if pool_at is not None:
            table = blob.u32s(*[self.consts.index(n) for n in self.pool])
            blob.patch(pool_at + 4, table)


class Constants:
    """The constant file: every name the code uses (strings only)."""

    def __init__(self):
        self.names: list[str] = []

    def index(self, name: str) -> int:
        if name not in self.names:
            self.names.append(name)
        return self.names.index(name)

    def build(self, movie_offset: int) -> bytes:
        blob = Blob(CONST_MAGIC)
        blob.u32s(movie_offset, len(self.names), 0x20)
        assert blob.tell() == 0x20
        table = blob.tell()
        blob.data += b'\0' * (8 * len(self.names))
        for i, name in enumerate(self.names):
            struct.pack_into('<II', blob.data, table + i * 8, 1, blob.string(name))
        blob.align()
        return bytes(blob.data)


# ---------------------------------------------------------------------------------------------- movie

class Place:
    def __init__(self, depth, character, x=0.0, y=0.0, scale=1.0, name=None, tint=None):
        self.depth, self.character, self.x, self.y, self.scale = depth, character, x, y, scale
        self.name, self.tint = name, tint


class Movie:
    """Characters are added in order; index 0 is the movie itself."""

    def __init__(self, width=1280, height=720):
        self.width, self.height = width, height
        self.chars: list = [('movie',)]
        self.imports: list[tuple[str, str, int]] = []
        self.exports: list[tuple[str, int]] = []
        self.root_items: list = []  # frame 0 of the movie

    def add(self, char) -> int:
        self.chars.append(char)
        return len(self.chars) - 1

    def image(self) -> int:
        i = len(self.chars)
        return self.add(('image', i))

    def shape(self, image: int, w: float, h: float) -> int:
        return self.add(('shape', image, w, h))

    def font(self, name: str) -> int:
        return self.add(('font', name))

    def text(self, font, w, h, size, color, align=2) -> int:
        return self.add(('text', font, w, h, size, color, align))

    def sprite(self, places=(), frames=1) -> int:
        return self.add(('sprite', list(places), frames))

    def imported(self, url: str, name: str) -> int:
        i = self.add(None)
        self.imports.append((url, name, i))
        return i

    # ---- serialisation
    def build(self, consts: Constants, actions: list[tuple[int, Code]]) -> tuple[bytes, int]:
        """(Apt data bytes, offset of the movie character). actions = [(sprite, InitAction code), ...]"""
        blob = Blob(APT_MAGIC)
        n = len(self.chars)
        imports_at = blob.u32s(*[0] * (4 * len(self.imports))) if self.imports else 0
        exports_at = blob.u32s(*[0] * (2 * len(self.exports))) if self.exports else 0
        table_at = blob.u32s(*[0] * n)
        offsets = [0] * n
        movie_at = blob.u32s(*[0] * 17)
        offsets[0] = movie_at
        frames_to_fill: list[tuple[int, list]] = []  # (pointer slot, items)
        for i, ch in enumerate(self.chars):
            if i == 0 or ch is None:
                continue
            kind = ch[0]
            if kind == 'image':
                offsets[i] = blob.u32s(IMAGE, SIG, 0, 0, ch[1])
            elif kind == 'shape':
                _, image, w, h = ch
                offsets[i] = blob.put(struct.pack('<4I4fI', SHAPE, SIG, 0x10000, 0, 0, 0, w, h, i))
            elif kind == 'font':
                name_at = blob.string(ch[1])
                offsets[i] = blob.u32s(FONT, SIG, 0, 0, name_at, 0, 0)
            elif kind == 'text':
                _, font, w, h, size, color, align = ch
                offsets[i] = blob.put(struct.pack('<4I4f3If5I', TEXT, SIG, 0, 0, -2, -2, w - 2, h - 2, font, align,
                                                  color, size, 1, 0, 0, 0, 0))
            elif kind == 'sprite':
                _, places, frames = ch
                offsets[i] = blob.u32s(SPRITE, SIG, 0, 0, frames, 0, 0)
                if frames:
                    frames_to_fill.append((offsets[i] + 20, places))
        for i, ch in enumerate(self.chars):
            if ch and ch[0] == 'text':
                blob.patch(offsets[i] + 60, blob.string(''))
                blob.patch(offsets[i] + 64, blob.string(''))
        for i, off in enumerate(offsets):
            blob.patch(table_at + 4 * i, off)
        # frames: one frame per sprite, items = placements
        for slot, places in frames_to_fill:
            blob.patch(slot, self._frame(blob, [self._place(blob, p) for p in places]))
        # movie frame 0: background colour, the class sprite, the init actions
        items = [blob.u32s(5, 0xFF474747)]
        items += [self._place(blob, p) for p in self.root_items]
        for sprite, code in actions:
            at = blob.u32s(8, sprite, 0)
            code_at = code.emit(blob)
            blob.patch(at + 8, code_at)
            items.append(at)
        frames_at = self._frame(blob, items)
        for k, (url, name, ch) in enumerate(self.imports):
            struct.pack_into('<4I', blob.data, imports_at + 16 * k, blob.string(url), blob.string(name), ch, 0)
        for k, (name, ch) in enumerate(self.exports):
            struct.pack_into('<2I', blob.data, exports_at + 8 * k, blob.string(name), ch)
        struct.pack_into('<17I', blob.data, movie_at, MOVIE, SIG, 0, 0, 1, frames_at, 0, n, table_at,
                         self.width, self.height, 33, len(self.imports), imports_at, len(self.exports), exports_at, 0)
        blob.align()
        return bytes(blob.data), movie_at

    @staticmethod
    def _frame(blob: Blob, items: list[int]) -> int:
        items_at = blob.u32s(*items) if items else 0
        return blob.u32s(len(items), items_at)

    @staticmethod
    def _place(blob: Blob, p: Place) -> int:
        flags = HAS_CHARACTER | HAS_MATRIX | (HAS_NAME if p.name else 0) | (HAS_COLOR if p.tint is not None else 0)
        name_at = blob.string(p.name) if p.name else 0
        return blob.put(struct.pack('<4I6f6I', 3, flags, p.depth, p.character, p.scale, 0, 0, p.scale, p.x, p.y,
                                    p.tint if p.tint is not None else 0xFFFFFFFF, 0, 0, name_at, 0xFFFFFFFF, 0))


def geometry(image: int, w: float, h: float) -> bytes:
    """A shape's geometry entry: one textured rectangle (two triangles) of w x h, texture pixels 1:1."""
    out = bytearray(288)
    struct.pack_into('<12I', out, 0, 0x120, 1, 0, 0x10, 0x110, 1, 0, 0x10, 0x100, 0, 0, 0)
    struct.pack_into('<II', out, 0x30, 0xFFFFFFFF, image)
    struct.pack_into('<6f', out, 0x40, 1, 0, 0, 1, 0, 0)
    struct.pack_into('<II', out, 0x58, 2, 0x40)
    for k, (x, y) in enumerate(((0, h), (0, 0), (w, 0), (w, 0), (w, h), (0, h))):
        struct.pack_into('<2f', out, 0x60 + 32 * k, x, y)
    return bytes(out)


def dds_rgba(img) -> bytes:
    """Uncompressed 32-bit DDS (B, G, R, A in memory), no mipmaps."""
    w, h = img.size
    header = struct.pack('<4s7I44x8I5I', b'DDS ', 124, 0x81007, h, w, w * h * 4, 0, 0,
                         32, 0x41, 0, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000, 0x1000, 0, 0, 0, 0)
    r, g, b, a = img.convert('RGBA').split()
    from PIL import Image
    return header + Image.merge('RGBA', (b, g, r, a)).tobytes()


def big4(entries: list[tuple[str, bytes]]) -> bytes:
    """A BIG4 archive (big-endian index, data on 64-byte boundaries)."""
    index = 16 + sum(8 + len(n) + 1 for n, _ in entries)
    first = (index + 63) & ~63
    out = bytearray(first)
    out[:4] = b'BIG4'
    struct.pack_into('>II', out, 8, len(entries), index)
    p = 16
    for name, data in entries:
        out += b'\0' * (-len(out) % 64)
        struct.pack_into('>II', out, p, len(out), len(data))
        raw = name.encode('latin1') + b'\0'
        out[p + 8:p + 8 + len(raw)] = raw
        p += 8 + len(raw)
        out += data
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out)


def movie_archive(movie: Movie, consts: Constants, actions: list[tuple[int, Code]], textures, shapes) -> bytes:
    """Pack the movie, its constants, and the geometry and textures referenced by its characters."""
    data, movie_at = movie.build(consts, actions)
    entries = [('0', data)]
    entries.extend((str(shape + 1), geometry(*spec)) for shape, spec in shapes.items())
    entries.append(('sg1', b''))
    entries.extend((str(image + 1), dds_rgba(texture)) for image, texture in textures.items())
    entries.extend((('sg2', b''), ('1', consts.build(movie_at))))
    return big4(entries)

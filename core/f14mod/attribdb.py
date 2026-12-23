"""Where the coaches stand in each stadium: the game's attribute database (`data/attribdb2/attribdb.vlt` + `.bin`).

The .vlt is a list of chunks (tag, u32 size), little endian: Vers, StrN, DepN, DatN (the collections), ExpN (u32 count at
+8; from +16 one entry each: u64 hash of 'class/collection', u64 hash of its type, u32 size, u32 file offset), PtrN
(from +8: u32 file offset of a pointer, u16 type (3 = to a file of DepN), u16 file index, u32 target offset, u32 0; ends
with type 0) and EndC. Names are 64-bit hashes (Bob Jenkins' lookup8).

The collection 'presentation/stadium_<id>' has four rectangles kept in the .bin (AREAS), each x1, y1, x2, y2 (f32, cm):
x along the sideline from the middle of the pitch, y across it from its center (the sideline is at 3400). A stadium
without a collection (any the game was not made with) gets the default ones, which start on the sideline itself.
A collection: u64 name, u64 class, u64 parent, u32 number of attributes, ... u16 slots of its type table at +0x26, the
table (u64 each) from +0x30, then 16 bytes per attribute: u64 name, u32 value or pointer, u16 type, u16 flags.
"""
import math
import struct

VLT, BIN = 'data/attribdb2/attribdb.vlt', 'data/attribdb2/attribdb.bin'
CLASS = 'presentation'
# the name (hash) of each rectangle's attribute; the last two are the areas farther from the middle
AREAS = {'home': 0x922DA45A14C013F7, 'away': 0x79A656AC17448754,
         'warmup_home': 0x75261481C8A50879, 'warmup_away': 0x51135CB5B47AAFD5}
SEED, MASK = 0xABCDEF0011223344, (1 << 64) - 1
COLLECTION_TYPE = 'Attrib::CollectionLoadData'


class AttribDbError(ValueError):
    """Not an attribute database, or a damaged one."""


def hash64(text: str) -> int:
    key = text.encode()

    def mix(a, b, c):
        for x, y, z in ((43, 9, 8), (38, 23, 5), (35, 49, 11), (12, 18, 22)):
            a = ((a - b - c) & MASK) ^ (c >> x)
            b = ((b - c - a) & MASK) ^ ((a << y) & MASK)
            c = ((c - a - b) & MASK) ^ (b >> z)
        return a, b, c
    a = b = SEED
    c = 0x9E3779B97F4A7C13
    pos = 0
    while len(key) - pos >= 24:
        x, y, z = struct.unpack_from('<3Q', key, pos)
        a, b, c = mix((a + x) & MASK, (b + y) & MASK, (c + z) & MASK)
        pos += 24
    rest = key[pos:].ljust(24, b'\0')
    x, y = struct.unpack_from('<2Q', rest)
    z = int.from_bytes(rest[16:23], 'little') << 8  # the low byte of c is for the length
    return mix((a + x) & MASK, (b + y) & MASK, (c + len(key) + z) & MASK)[2]


def chunks(vlt: bytes) -> dict[bytes, tuple[int, int]]:
    """{tag: (offset, size)}, in the file's order."""
    out, pos = {}, 0
    while pos + 8 <= len(vlt):
        size = struct.unpack_from('<I', vlt, pos + 4)[0]
        if size < 8 or pos + size > len(vlt):
            raise AttribDbError('damaged chunk')
        out[vlt[pos:pos + 4][::-1]] = (pos, size)
        pos += size
    if pos != len(vlt) or not {b'DatN', b'ExpN', b'PtrN'} <= set(out):
        raise AttribDbError('not an attribute database')
    return out


def exports(vlt: bytes) -> dict[int, tuple[int, int, int]]:
    """{hash of 'class/collection' (a class: of its name): (hash of the type, size, offset)}."""
    pos, size = chunks(vlt)[b'ExpN']
    count = struct.unpack_from('<I', vlt, pos + 8)[0]
    if 16 + 24 * count > size:
        raise AttribDbError('damaged list of collections')
    entries = (struct.unpack_from('<QQII', vlt, pos + 16 + 24 * i) for i in range(count))
    return {key: (kind, length, offset) for key, kind, length, offset in entries}


def pointers(vlt: bytes) -> dict[int, tuple[int, int]]:
    """{file offset of a pointer to the .bin: (offset of its entry in the .vlt, offset it points to)}."""
    pos, size = chunks(vlt)[b'PtrN']
    out = {}
    for at in range(pos + 8, pos + size - 15, 16):
        where, kind, _, target, _ = struct.unpack_from('<IHHII', vlt, at)
        if kind == 0:
            break
        if kind == 3:
            out[where] = (at, target)
    return out


def area_pointers(vlt: bytes, offset: int) -> dict[str, int]:
    """{area: file offset of its pointer} of the collection at `offset` (only the areas it has)."""
    count, slots = struct.unpack_from('<I', vlt, offset + 0x18)[0], struct.unpack_from('<H', vlt, offset + 0x26)[0]
    first = offset + 0x30 + 8 * slots
    if first + 16 * count > len(vlt):
        raise AttribDbError('damaged collection')
    found = {struct.unpack_from('<Q', vlt, first + 16 * i)[0]: first + 16 * i + 8 for i in range(count)}
    return {area: found[name] for area, name in AREAS.items() if name in found}


def stadium_areas(vlt: bytes, binary: bytes, stadiums) -> dict[int, dict[str, list[float]]]:
    """{stadium: {area: [x1, y1, x2, y2]}} of the stadiums (ids) that have all of AREAS."""
    out = {}
    try:
        found, targets, kind = exports(vlt), pointers(vlt), hash64(COLLECTION_TYPE)
        for sid in stadiums:
            entry = found.get(hash64(f'{CLASS}/stadium_{sid}'))
            if entry is None or entry[0] != kind:
                continue
            at = {area: targets.get(p) for area, p in area_pointers(vlt, entry[2]).items()}
            if len(at) < len(AREAS) or None in at.values():
                continue
            areas = {area: list(struct.unpack_from('<4f', binary, target)) for area, (_, target) in at.items()}
            if all(math.isfinite(v) for rect in areas.values() for v in rect):
                out[sid] = areas
    except struct.error as e:
        raise AttribDbError(str(e)) from None
    return out


# ---- writing -------------------------------------------------------------------------------------------------------

def with_areas(vlt: bytes, binary: bytes, stadiums: dict[int, dict[str, list[float]]]) -> tuple[bytes, bytes]:
    """The database with these areas ({stadium: {area: [x1, y1, x2, y2]}}, all of AREAS each): a stadium that has
    them points at the new ones, any other gets a collection of its own. Nothing else changes: what was in the .bin
    and every collection stay where they were."""
    found, targets = exports(vlt), pointers(vlt)
    collection, class_hash = hash64(COLLECTION_TYPE), hash64(CLASS)
    tables = chunks(vlt)
    parts = {tag: bytearray(vlt[pos:pos + size]) for tag, (pos, size) in tables.items()}
    if class_hash not in found:
        raise AttribDbError('no such class')
    data_start, data_size = tables[b'DatN']
    if data_start + data_size != tables[b'ExpN'][0]:
        raise AttribDbError('unknown layout')  # what is added must not move what comes after it
    # a stadium's collection to copy: one with the four areas and nothing else
    model = next((bytes(vlt[offset:offset + size]) for kind, size, offset in found.values()
                  if kind == collection and size == 0x40 + 16 * len(AREAS)
                  and struct.unpack_from('<Q', vlt, offset + 8)[0] == class_hash
                  and len(area_pointers(vlt, offset)) == len(AREAS)), None)
    if model is None:
        raise AttribDbError('no stadium to copy')
    places = area_pointers(model, 0)
    out_bin = bytearray(binary) + bytes(-len(binary) % 16)
    end, moved, added, new_pointers = data_start + data_size, {}, b'', b''
    for sid, areas in sorted(stadiums.items()):
        at = {}
        for area in AREAS:
            at[area] = len(out_bin)
            out_bin += struct.pack('<4f', *areas[area])
        key = hash64(f'{CLASS}/stadium_{sid}')
        own = area_pointers(vlt, found[key][2]) if key in found else {}
        if len(own) == len(AREAS) and all(p in targets for p in own.values()):
            ptr_start = tables[b'PtrN'][0]
            for area, p in own.items():
                struct.pack_into('<I', parts[b'PtrN'], targets[p][0] - ptr_start + 8, at[area])
            continue
        record = bytearray(model)
        struct.pack_into('<Q', record, 0, hash64(f'stadium_{sid}'))
        parts[b'DatN'] += record
        if key in found:  # an empty one: its entry points at the new collection
            moved[key] = end
        else:
            added += struct.pack('<QQII', key, collection, len(record), end)
        for area, p in places.items():
            new_pointers += struct.pack('<IHHII', end + p, 3, 1, at[area], 0)
        end += len(record)

    exp = parts[b'ExpN']
    count = struct.unpack_from('<I', exp, 8)[0]
    for i in range(count):
        key = struct.unpack_from('<Q', exp, 16 + 24 * i)[0]
        if key in moved:
            struct.pack_into('<II', exp, 16 + 24 * i + 16, len(model), moved[key])
    new = len(added) // 24
    if new:
        exp[:] = exp[:16 + 24 * count] + added
        exp += bytes(-len(exp) % 16)
        struct.pack_into('<I', exp, 8, count + new)
        # the class says how many collections it makes room for (more than it has)
        at = found[class_hash][2] - data_start + 8
        have = sum(1 for kind, _, offset in found.values()
                   if kind == collection and struct.unpack_from('<Q', vlt, offset + 8)[0] == class_hash)
        room = struct.unpack_from('<I', parts[b'DatN'], at)[0]
        struct.pack_into('<I', parts[b'DatN'], at, max(room, (have + new) * 7 // 5))
    ptr = parts[b'PtrN']
    last = next((p for p in range(8, len(ptr) - 15, 16) if struct.unpack_from('<H', ptr, p + 4)[0] == 0), None)
    if last is None:
        raise AttribDbError('damaged list of pointers')
    ptr[last:last] = new_pointers
    for part in parts.values():
        struct.pack_into('<I', part, 4, len(part))
    return b''.join(parts.values()), bytes(out_bin)

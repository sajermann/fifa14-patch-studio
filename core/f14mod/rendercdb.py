"""The game's rendering settings (`data/rendering.cdb`, and `data/rendering_patch.cdb` whose records go over them).

Big endian: 'CDB!', u32 1, u16 number of records (the patches around keep a wrong one: it is not used to read), then
the records: key (u8 length + text), u16 number of fields, each field = name (u8 length + text), type char, u16 count
and the values ('f' f32, 'i' i32, 'b' u8, 's' u8 length + text).

`stadiumdb/stad_<stadium>_<time of day>` (1 = day, 3 = night) says which light set (`weather_*`: one of the file's own
groups, e.g. 'stad_night_1') and which sky (`env_*`) the stadium uses in each weather. A stadium without one is lit
wrongly: at night its pitch and players are dark (checked in the game).
"""
import re
import struct

BASE, PATCH = 'data/rendering.cdb', 'data/rendering_patch.cdb'
MAGIC = b'CDB!\0\0\0\1'
HEADER = 10
STADIUM = re.compile(r'stadiumdb/stad_(\d+)_(\d+)$')
SIZES = {'f': 4, 'i': 4, 'b': 1}


class RenderCdbError(ValueError):
    """Not a rendering .cdb, or a damaged one."""


def _text(data: bytes, pos: int) -> tuple[str, int]:
    end = pos + 1 + data[pos]
    if end > len(data):
        raise RenderCdbError('truncated text')
    return data[pos + 1:end].decode('latin-1'), end


def records(data: bytes) -> list[tuple[str, bytes]]:
    """[(key, the record's fields as they are in the file: u16 count + fields)]."""
    if data[:len(MAGIC)] != MAGIC:
        raise RenderCdbError('not a rendering .cdb')
    out, pos = [], HEADER
    try:
        while pos < len(data) and data[pos]:  # an empty file has two more zero bytes
            key, pos = _text(data, pos)
            start, (count,) = pos, struct.unpack_from('>H', data, pos)
            pos += 2
            for _ in range(count):
                _, pos = _text(data, pos)
                kind, size = chr(data[pos]), struct.unpack_from('>H', data, pos + 1)[0]
                pos += 3
                if kind == 's':
                    for _ in range(size):
                        _, pos = _text(data, pos)
                elif kind in SIZES:
                    pos += size * SIZES[kind]
                else:
                    raise RenderCdbError(f'{key}: field type {kind!r}')
            if pos > len(data):
                raise RenderCdbError('truncated record')
            out.append((key, data[start:pos]))
    except (IndexError, struct.error) as e:
        raise RenderCdbError(str(e)) from None
    return out


def fields(record: bytes) -> dict[str, list]:
    """{field: values} of a stadium's record (numbers or texts)."""
    out, pos = {}, 2
    for _ in range(struct.unpack_from('>H', record)[0]):
        name, pos = _text(record, pos)
        kind, size = chr(record[pos]), struct.unpack_from('>H', record, pos + 1)[0]
        pos += 3
        if kind == 's':
            values = []
            for _ in range(size):
                value, pos = _text(record, pos)
                values.append(value)
        else:
            values = list(struct.unpack_from(f'>{size}{"B" if kind == "b" else kind}', record, pos))
            pos += size * SIZES[kind]
        out[name] = values
    return out


def _packed(text: str) -> bytes:
    raw = text.encode('latin-1')
    return bytes([len(raw)]) + raw


def record(values: dict[str, list]) -> bytes:
    """The record of {field: numbers or texts} (numbers are written as f32, the only kind a stadium's record has)."""
    out = [struct.pack('>H', len(values))]
    for name, items in values.items():
        is_text = bool(items) and isinstance(items[0], str)
        out += [_packed(name), b's' if is_text else b'f', struct.pack('>H', len(items))]
        out += [_packed(v) for v in items] if is_text else [struct.pack(f'>{len(items)}f', *items)]
    return b''.join(out)


def build(found: list[tuple[str, bytes]]) -> bytes:
    return MAGIC + struct.pack('>H', len(found)) + b''.join(_packed(key) + data for key, data in found)

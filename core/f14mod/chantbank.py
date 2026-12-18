"""Crowd chant sound banks of FIFA 14 (audiodata/chants/chants/<name>.sbr/.sbs): the patch adds banks of its own with
the project's team chants (f14mod.chants) and leaves the game's banks as they are.

The game installs every bank that audiodata/moduledefs/assetindex.xml lists (one EAAudioSampleBank entry each) and looks
a sample group up in all of them: the same group (TEAM_HIGH, EXPECTING_WIN...) is split among the game's own banks, each
with other teams. A bank is a Harmony index (.sbr, 'SBle': little-endian) and a stream (.sbs: 'data', zeros, then the
recordings, each one an SPS stream).

The index, as the game's own banks hold it:
- header (0x50 bytes): 'SBle', file size, u16 4, u16 data set count, bank id, 'MRAH', u32 6, then two pointers: the data
  set table (0x50) and the stream path buffer;
- the data set table: one pointer per data set;
- the stream path buffer: 'data', 0, 0xC1 and a 255-character placeholder ('[[Stream File Path Buffer ... ]]');
- one data set ('TESD', 0xC8-byte header) per sample group: id, group key, a pointer back to the file start, a pointer
  to the path buffer, its row count, three fields (offset '.OFF', stream '.SBS', sample id '.SID'; tags stored
  reversed), the selection by team (limits: where each team's rows start; the team ids: a base, its highest id and
  deltas) and then its own tables;
- tables smaller than 4 bytes go to a pool at the end of the file.
Every pointer is a pair (offset, address of the next pointer): one chain, in file order, from 0x18 to the last pointer,
whose next is 0xFFFFFFFF. A field's values are stored as a constant (mode 0), a start and a step (mode 1) or a base plus
deltas shifted left (mode 2). Groups with up to 255 rows per bank (1-byte limits, as in all of the game's banks).
"""
import zlib
from dataclasses import dataclass, field

HEADER_SIZE = 0x50
DATASET_HEADER = 0xC8
PATH_BUFFER = b'data\x00\xc1[[Stream File Path Buffer' + b' ' * 228 + b']]'
STREAM_HEADER = b'data' + bytes(28)
STREAM_ALIGN = 0x20
MAX_ROWS = 255
NO_NEXT = 0xFFFFFFFF
FIRST_SAMPLE_ID = 7200  # the game's banks use 7-7100, never twice


class BankError(ValueError):
    pass


@dataclass
class Group:
    """A sample group of one bank: its keys (chants_events.xml: SampleGroupKey, the SampleParameterKey of sfx_team_id)
    and, per team id, its rows: (offset in the stream, sample id)."""
    name: str
    key: int
    parameter_key: int
    teams: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    dataset_id: int | None = None  # None = made from the bank id and the group's name

    def rows(self) -> int:
        return sum(len(r) for r in self.teams.values())


def _align(n: int, a: int) -> int:
    return -(-n // a) * a


def _width(value: int, widths=(1, 2, 4, 8)) -> int:
    for w in widths:
        if value < 1 << (8 * w):
            return w
    raise BankError('value too large')


def _encode(values: list[int]) -> tuple[int, int, int, int, bytes | None]:
    """(mode, byte 6, byte 7, base, table) of a field, the way the game's banks store it."""
    if len(set(values)) == 1:
        return 0, 0, 0, values[0], None
    step = values[1] - values[0]
    if len(values) > 1 and -0x8000 <= step < 0x8000 and step and all(
            b - a == step for a, b in zip(values, values[1:])):
        s = step & 0xFFFF
        return 1, s & 0xFF, s >> 8, values[0], None
    base = min(values)
    deltas = [v - base for v in values]
    common = 0
    while common < 32 and all(d % (1 << (common + 1)) == 0 for d in deltas):
        common += 1
    for w in (1, 2, 4, 8):
        for shift in range(common + 1):
            if max(deltas) >> shift < 1 << (8 * w):
                return 2, shift, w, base, b''.join((d >> shift).to_bytes(w, 'little') for d in deltas)
    raise BankError('field too large')


class _Writer:
    def __init__(self):
        self.data = bytearray()
        self.slots: list[int] = []  # pointer slots, in file order once sorted
        self.pool: list[tuple[int, bytes, int]] = []  # (slot, table, alignment) for the end of the file

    def u(self, pos: int, value: int, width: int = 4):
        self.data[pos:pos + width] = value.to_bytes(width, 'little')

    def pointer(self, slot: int, target: int):
        self.u(slot, target)
        self.slots.append(slot)

    def table(self, slot: int, table: bytes, align: int):
        """A table the pointer at `slot` points to: here (4 bytes or more) or in the pool."""
        if len(table) < 4:
            self.pool.append((slot, table, align))
            return
        pos = _align(len(self.data), align)
        self.data += bytes(pos - len(self.data)) + table
        self.pointer(slot, pos)


def index(bank_id: int, groups: list[Group]) -> bytes:
    """The .sbr of a bank: one data set per group (groups with rows only, in name order)."""
    groups = sorted((g for g in groups if g.rows()), key=lambda g: g.name)
    if not groups:
        raise BankError('empty bank')
    w = _Writer()
    w.data += bytearray(HEADER_SIZE)
    w.data[0:4] = b'SBle'
    w.u(0x08, 4, 2)
    w.u(0x0A, len(groups), 2)
    w.u(0x0C, bank_id)
    w.data[0x10:0x14] = b'MRAH'
    w.u(0x14, 6)
    w.pointer(0x18, HEADER_SIZE)
    w.data += bytearray(8 * len(groups))
    buffer = len(w.data)
    w.pointer(0x20, buffer)
    w.data += PATH_BUFFER
    w.data += bytes(_align(len(w.data) + 1, 16) - len(w.data))
    for n, group in enumerate(groups):
        if group.rows() > MAX_ROWS:
            raise BankError(f'{group.name}: more than {MAX_ROWS} rows')
        ds = len(w.data)
        w.pointer(HEADER_SIZE + 8 * n, ds)
        w.data += bytearray(DATASET_HEADER)
        w.data[ds:ds + 4] = b'TESD'
        w.u(ds + 0x04, DATASET_HEADER)
        w.u(ds + 0x08, group.dataset_id if group.dataset_id is not None
            else zlib.crc32(f'{bank_id:08x}/{group.name}'.encode()))
        w.u(ds + 0x0C, group.key)
        w.pointer(ds + 0x10, 0)  # the file start
        w.pointer(ds + 0x18, buffer)
        teams = sorted(group.teams)
        rows = [row for t in teams for row in group.teams[t]]
        w.u(ds + 0x38, len(rows))
        w.u(ds + 0x3C, 3, 2)  # fields
        w.u(ds + 0x3E, 1, 2)  # selection parameters
        w.u(ds + 0x40, 0x48, 2)
        w.u(ds + 0x42, 0x90, 2)
        w.u(ds + 0x44, 0xB0, 2)
        # selection: where each team's rows start (and the end), then the team ids
        limits = [0]
        for t in teams:
            limits.append(limits[-1] + len(group.teams[t]))
        w.u(ds + 0xA8, 1)
        w.u(ds + 0xAC, 0x01000000)
        param = ds + 0xB0
        w.u(param, group.parameter_key)
        w.u(param + 4, len(teams), 3)
        w.u(param + 8, teams[0])
        w.u(param + 0x0C, teams[-1])
        id_table = None
        if len(teams) > 1:
            width = _width(teams[-1] - teams[0], (1, 2, 4))
            w.data[param + 7] = width
            id_table = (param + 0x10, b''.join((t - teams[0]).to_bytes(width, 'little') for t in teams), width)
        limit_table = (ds + 0x90, bytes(limits), 1)
        fields = []
        for i, (tag, kind, values) in enumerate(((b'FFO.', 3, [r[0] for r in rows]), (b'SBS.', 7, [6] * len(rows)),
                                                 (b'DIS.', 2, [r[1] for r in rows]))):
            pos = ds + 0x48 + i * 0x18
            mode, b6, b7, base, table = _encode(values)
            w.data[pos:pos + 4] = tag
            w.data[pos + 4:pos + 8] = bytes((kind, mode, b6, b7))
            w.u(pos + 8, base, 8)
            if table is not None:
                fields.append((tag, (pos + 0x10, table, b7)))
        local = [t for t in (id_table, limit_table) if t] + [t for tag, t in sorted(
            fields, key=lambda f: f[0] != b'DIS.')]
        for slot, table, align in local:
            w.table(slot, table, align)
        w.data += bytes(_align(len(w.data), 16) - len(w.data))
    for slot, table, align in w.pool:
        pos = _align(len(w.data), align)
        w.data += bytes(pos - len(w.data)) + table
        w.pointer(slot, pos)
    w.data += bytes(_align(len(w.data), 16) - len(w.data))
    slots = sorted(w.slots)
    for slot, nxt in zip(slots, slots[1:] + [NO_NEXT]):
        w.u(slot + 4, nxt)
    w.u(0x04, len(w.data))
    return bytes(w.data)


def stream(recordings: list[bytes]) -> tuple[bytes, list[int]]:
    """The .sbs of a bank and each recording's offset in it."""
    out = bytearray(STREAM_HEADER)
    offsets = []
    for sps in recordings:
        offsets.append(len(out))
        out += sps
        out += bytes(-len(out) % STREAM_ALIGN)
    return bytes(out), offsets


def sample_ids(sbr: bytes) -> list[int]:
    """The sample ids ('.SID') of an index, as far as they can be read (data sets with other layouts are left out)."""
    def u(pos: int, width: int = 4) -> int:
        return int.from_bytes(sbr[pos:pos + width], 'little')

    out = []
    try:
        if sbr[:4] != b'SBle':
            return out
        table = u(0x18)
        for i in range(u(0x0A, 2)):
            ds = u(table + 8 * i)
            if sbr[ds:ds + 4] != b'TESD':
                continue
            count, start = u(ds + 0x38), ds + u(ds + 0x40, 2)
            for k in range(u(ds + 0x3C, 2)):
                pos = start + k * 0x18
                if sbr[pos:pos + 4] != b'DIS.':
                    continue
                mode, b6, b7, base = sbr[pos + 5], sbr[pos + 6], sbr[pos + 7], u(pos + 8, 8)
                if mode == 0:
                    out.append(base)
                elif mode == 1:
                    step = int.from_bytes(sbr[pos + 6:pos + 8], 'little', signed=True)
                    out += [base + step * r for r in range(count)]
                elif mode == 2 and b7 in (1, 2, 4, 8):
                    t = u(pos + 0x10)
                    out += [base + (u(t + r * b7, b7) << b6) for r in range(count)]
    except (IndexError, ValueError):
        pass
    return out


def bank_id(name: str) -> int:
    return zlib.crc32(f'f14mod chants {name}'.encode())

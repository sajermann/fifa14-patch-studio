"""A small stadium scene with two benches (three chairs each), with or without the substitutes' markers."""
import struct

from f14mod import bench_seats

DECL, VERTICES, INDICES, NAMES = 0xC28193F0, 0x00587AA1, 0x005878F4, 0x4C9B9EB2
MESH_INFO, NODE = 0xD48D7880, 0x7E2480EC
CHAIRS = (500, 600, 700)  # x of the middle of the away team's chairs; the home team's are the other way round
FRONT, HEIGHT = 4000, 45


def _rx3(sections):
    off, table, body = 16 + 16 * len(sections), b'', b''
    for kind, blob in sections:
        blob += b'\0' * (-len(blob) % 16)
        table += struct.pack('<4I', kind, off + len(body), len(blob), 0)
        body += blob
    return b'RX3l' + struct.pack('<3I', 4, off + len(body), len(sections)) + table + body


def scene(markers=(), chairs=True, rows=None) -> bytes:
    """markers: [(name, x, y, z)]; rows: the chairs as [(x of the middle of each, height)] instead of the usual ones."""
    points, indices = [], []
    if rows is None:
        rows = [(x, HEIGHT) for x in (*(-c for c in CHAIRS), *CHAIRS)] if chairs else []
    for x, y in rows:
        n = len(points)
        points += [(x - 25, y, -FRONT), (x + 25, y, -FRONT), (x + 25, y, -FRONT - 50), (x - 25, y, -FRONT - 50)]
        indices += [n, n + 1, n + 2, n, n + 2, n + 3]
    if not chairs:
        points, indices = [(0, 0, 0), (100, 0, 0), (0, 100, 0)], [0, 1, 2]
    verts = b''.join(struct.pack('<3f', *p) for p in points)
    names = b''.join(struct.pack('<2I', kind, len(n) + 1) + n.encode() + b'\0'
                     for kind, n in [(MESH_INFO, 'BENCH.FxRenderableSimple'), *((bench_seats.MARKER, m[0]) for m in markers)])
    box = bytes(32)
    node = struct.pack('<IIiI', 0, 1, -1, 0) + bytes(64) + box + struct.pack('<Ii', 1, -1) + box + struct.pack('<II', 0, 0)
    return _rx3([(DECL, bytes(16) + b'p0:00:00:0001:3f32\0'),
                 (INDICES, struct.pack('<IIB7x', 2 * len(indices) + 16, len(indices), 2) + struct.pack(f'<{len(indices)}H', *indices)),
                 (VERTICES, struct.pack('<4I', len(verts) + 16, len(points), 12, 0) + verts), (MESH_INFO, bytes(16)),
                 (NAMES, struct.pack('<4I', 0, 1 + len(markers), 0, 0) + names),
                 *((bench_seats.MARKER, struct.pack('<I7f', 32, x, y, z, 0, 0, 0, 0)) for _, x, y, z in markers),
                 (NODE, node)])


def markers(z=-FRONT + bench_seats.FRONT_GAP, y=0) -> list:
    """Four of each team, not in the order of their x (the game takes the first three)."""
    return [(f'slc_benchplayer{team}_{i + 1}', side * x, y, z) for team, side in (('home', -1), ('away', 1))
            for i, x in enumerate((600, 500, 700, 800))]

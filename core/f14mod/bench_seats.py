"""Where the substitutes sit in a stadium: markers of its 3D scene (stadium_<id>.rx3).

A marker is a 32-byte section MARKER (u32 size, x, y, z, 4 floats of rotation; cm, y up) and its name an entry of the names
section, in the same order. The substitutes take the ones named slc_benchplayerhome* / slc_benchplayeraway*, in file
order; the game shows SEATS of each team, so only the first ones matter. A marker is on the floor, just in front of the
seat: in the game's stadiums the seat is SEAT_HEIGHT above it and begins FRONT_GAP behind it (_fits: how far from that
the good ones are). With the benches at
negative z the home team is at the smaller x.

The stadium's field FIELD holds [x1, x2, x3, z, y] of the home team, then of the away one (whole cm); unset = the scene
stays as it came. `find` proposes one from the shape of the benches, only when the user asks for it.
"""
import math
import struct

import numpy as np

from . import rx3, rx3mesh

FIELD = 'bench_seats'
NAMES, MARKER = 0x4C9B9EB2, 0x28DA5CE2
TEAMS = ('home', 'away')
PREFIX = 'slc_benchplayer'
SEATS = 3  # substitutes of each team the game shows
SIZE = SEATS + 2  # numbers of each team in the field
SEAT_HEIGHT, FRONT_GAP = 45, 17  # cm
LIMIT = 20000  # cm: no stadium is bigger


def check(value) -> list[int]:
    """The field, checked: 2 * SIZE whole numbers. ValueError when it is not."""
    if not isinstance(value, (list, tuple)) or len(value) != 2 * SIZE or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > LIMIT
            for v in value):
        raise ValueError(FIELD)
    out = [round(v) for v in value]
    for at in (0, SIZE):
        out[at:at + SEATS] = sorted(out[at:at + SEATS])
    return out


# ---- the markers -----------------------------------------------------------------------------------------------

def _table(d: bytes) -> list[tuple[int, int, int, int]]:
    count = struct.unpack_from('<I', d, 12)[0]
    return [struct.unpack_from('<4I', d, 16 + 16 * i) for i in range(count)]


def _names(d: bytes, table) -> tuple[int, int, list[tuple[int, bytes]]]:
    """(offset, size, [(section type, name with its zero)]) of the names section."""
    off, size = next((o, s) for kind, o, s, _ in table if kind == NAMES)
    p, out = off + 16, []
    for _ in range(struct.unpack_from('<I', d, off + 4)[0]):
        kind, length = struct.unpack_from('<2I', d, p)
        out.append((kind, bytes(d[p + 8:p + 8 + length])))
        p += 8 + length
    return off, size, out


def _markers(d: bytes) -> dict[str, list[tuple[int, tuple[float, float, float]]]]:
    """{team: [(offset of the marker, (x, y, z))]} in file order."""
    if d[:4] != b'RX3l':
        raise ValueError('not a scene of the PC game')
    table = _table(d)
    names = [n.split(b'\0')[0].decode('ascii', 'replace').lower() for kind, n in _names(d, table)[2] if kind == MARKER]
    places = [off for kind, off, _, _ in table if kind == MARKER]
    if len(names) != len(places):
        raise ValueError('markers without a name')
    return {team: [(off, struct.unpack_from('<3f', d, off + 4)) for name, off in zip(names, places)
                   if name.startswith(PREFIX + team)] for team in TEAMS}


def _shown(places) -> list[int]:
    """[x1, x2, x3, z, y] of a team's markers the game uses (at least one)."""
    used = [p for _, p in places[:SEATS]]
    xs = sorted(round(p[0]) for p in used)
    xs += xs[-1:] * (SEATS - len(xs))
    return xs + [round(sum(p[2] for p in used) / len(used)), round(sum(p[1] for p in used) / len(used))]


def read(data: bytes) -> list[int] | None:
    """The field's value as the scene has it; None when it has no place for the substitutes of both teams (or is not a
    scene this can read)."""
    try:
        found = _markers(rx3.unpack(data))
    except (ValueError, struct.error, StopIteration, IndexError):
        return None
    if not all(found.values()):
        return None
    return [v for team in TEAMS for v in _shown(found[team])]


def write(data: bytes, value: list[int]) -> bytes:
    """The scene with the substitutes at `value`. A team's markers move by what changed (a marker the game does not use
    follows the bench); the missing ones are added. ValueError when the scene cannot be read."""
    try:
        d = bytearray(rx3.unpack(data))
        found = _markers(d)
        missing = []
        for team, at in zip(TEAMS, (0, SIZE)):
            want, places = value[at:at + SIZE], found[team]
            if places:
                now = _shown(places)
                dz, dy = want[SEATS] - now[SEATS], want[SEATS + 1] - now[SEATS + 1]
                rank = sorted(range(len(places[:SEATS])), key=lambda i: places[i][1][0])
                for i, (off, (x, y, z)) in enumerate(places):
                    if i < SEATS:
                        x += want[rank.index(i)] - now[rank.index(i)]
                    struct.pack_into('<3f', d, off + 4, x, y + dy, z + dz)
            for n in range(len(places), SEATS):
                missing.append((f'{PREFIX}{team}_{n + 1}', want[n], want[SEATS + 1], want[SEATS]))
        return _added(bytes(d), missing) if missing else bytes(d)
    except (struct.error, StopIteration, IndexError) as e:
        raise ValueError(f'unreadable scene: {e}') from None


def _added(d: bytes, new: list[tuple[str, float, float, float]]) -> bytes:
    """The scene with more markers (name, x, y, z), after the ones it has; every other section keeps its bytes."""
    table = _table(d)
    names_off, names_size, names = _names(d, table)
    after = max((i for i, s in enumerate(table) if s[0] == MARKER), default=len(table) - 1) + 1
    last = max((i for i, n in enumerate(names) if n[0] == MARKER), default=len(names) - 1) + 1
    names[last:last] = [(MARKER, name.encode() + b'\0') for name, *_ in new]
    body = b''.join(struct.pack('<2I', kind, len(n)) + n for kind, n in names)
    size = max(names_size, -(-(16 + len(body)) // 16) * 16)
    section = (struct.pack('<2I', size, len(names)) + d[names_off + 8:names_off + 16] + body).ljust(size, b'\0')
    # a marker faces the pitch: turned around when the benches are on the side of the positive z
    markers = b''.join(struct.pack('<I7f', 32, x, y, z, 0, math.pi if z > 0 else 0, 0, 0) for _, x, y, z in new)
    place = table[after - 1][1] + table[after - 1][2]
    inserts = [(16 + 16 * len(table), 16 * len(new)), (names_off + names_size, size - names_size), (place, len(markers))]

    def moved(off: int) -> int:
        return off + sum(n for at, n in inserts if at <= off)
    start = moved(place) - len(markers)  # what was at `place` comes after the new ones
    entries = [struct.pack('<4I', kind, moved(off), size if kind == NAMES else s, x) for kind, off, s, x in table]
    entries[after:after] = [struct.pack('<4I', MARKER, start + 32 * i, 32, 0) for i in range(len(new))]
    parts = [(16 + 16 * len(table), 16 + 16 * len(table), b''), (names_off, names_off + names_size, section),
             (place, place, markers)]
    out, at = [d[:8], struct.pack('<2I', struct.unpack_from('<I', d, 8)[0] + sum(n for _, n in inserts), len(entries)),
               *entries], 16 + 16 * len(table)
    for begin, end, data in sorted(parts, key=lambda p: (p[0], p[1])):
        out += [d[at:begin], data]
        at = end
    return b''.join([*out, d[at:]])


# ---- the benches -----------------------------------------------------------------------------------------------

_COLUMN, _DEPTH, _HALF, _NEAR, _FAR = 10, 4, 3000, 3440, 5700  # cm: the strip off a sideline that is looked at
_SEAT_DEPTH = (28, 84)  # cm


def _seat_tops(d: bytes) -> list[np.ndarray]:
    """The flat triangles near the sidelines, one array (n, 3, 3) per material."""
    from . import stadium3d
    meshes, found = rx3mesh.meshes(d), {}
    for mesh, material in stadium3d.renderables(d):
        points = np.asarray([p[:3] for p in meshes[mesh]['attrs']['p0']], dtype=np.float32)
        if not len(points):
            continue
        t = points[np.asarray(meshes[mesh]['indices']).reshape(-1, 3)]
        x, y, z = np.abs(t[:, :, 0]).max(1), t[:, :, 1], np.abs(t[:, :, 2])
        t = t[(x < _HALF) & (z.min(1) > _NEAR) & (z.max(1) < _FAR) & (y.min(1) > -40) & (y.max(1) < 150)]
        normal = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        length = np.linalg.norm(normal, axis=1)
        t = t[(length > 1e-3) & (np.abs(normal[:, 1]) > .8 * length) & (np.ptp(t[:, :, 2], axis=1) < 90)]
        if len(t):
            found.setdefault(material, []).append(t)
    return [np.concatenate(v) for v in found.values()]


def _strips(tops: list[np.ndarray]) -> list[dict]:
    """The rows as deep as a seat: {group: material, side: sign of z, x0, x1, front: |z|, height, seats: [(x0, x1)]}."""
    out = []
    for group, t in enumerate(tops):
        heights = t[:, :, 1].mean(1)
        for side in (-1, 1):
            z = side * t[:, :, 2]
            # the lines painted on the ground are as deep as a seat
            ok = (z.min(1) > 0) & (heights > -30) & (heights < 140) & ((heights < -8) | (heights > 12))
            hs, zs, xs = heights[ok], z[ok], t[ok][:, :, 0]
            for level in np.unique(np.round(hs / 6)):
                at = np.abs(hs - level * 6) <= 5
                if at.sum() < 2:
                    continue
                out += _rows(xs[at], zs[at], float(np.median(hs[at])), group, side)
    return out


def _rows(xs, zs, height: float, group: int, side: int) -> list[dict]:
    grid = np.zeros((2 * _HALF // _COLUMN + 2, (_FAR - _NEAR) // _DEPTH + 4), bool)
    x0, x1 = (np.rint((v + _HALF) / _COLUMN).astype(int) for v in (xs.min(1), xs.max(1)))
    z0, z1 = (np.rint((v - _NEAR) / _DEPTH).astype(int) for v in (zs.min(1), zs.max(1)))
    for a, b, c, e in zip(x0, x1, z0, z1):
        grid[a:max(b, a + 1), c:max(e, c + 1)] = True
    closed = grid.copy()  # the gaps between the boards of a wooden seat
    for gap in (2, 3):
        both = grid[:, :-gap] & grid[:, gap:]
        for i in range(1, gap):
            closed[:, i:i + both.shape[1]] |= both
    columns = []
    for i in np.flatnonzero(closed.any(1)):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], closed[i].astype(np.int8), [0]))))
        columns += [(int(f), int(i)) for f, b in zip(edges[::2], edges[1::2])
                    if _SEAT_DEPTH[0] <= (b - f) * _DEPTH <= _SEAT_DEPTH[1]]
    rows = []
    for f, i in sorted(columns, key=lambda c: (c[1], c[0])):
        row = next((r for r in rows if r['xs'][-1] < i <= r['xs'][-1] + 9 and abs(f - r['f']) <= 2), None)
        if row is None:
            rows.append({'xs': [i], 'f': f})
        else:
            row['xs'].append(i)
            row['f'] = f
    out = []
    for r in rows:
        if len(r['xs']) * _COLUMN < 120:
            continue
        seats = np.split(np.array(r['xs']), np.flatnonzero(np.diff(r['xs']) > 1) + 1)
        seats = [(int(s[0]) * _COLUMN - _HALF, (int(s[-1]) + 1) * _COLUMN - _HALF) for s in seats]
        out.append({'group': group, 'side': side, 'x0': seats[0][0], 'x1': seats[-1][1], 'front': r['f'] * _DEPTH + _NEAR,
                    'height': height, 'seats': seats})
    return out


def _benches(strips: list[dict]) -> list[dict]:
    """The strips of one material in line, put together."""
    out = []
    for s in sorted(strips, key=lambda s: (s['side'], s['group'], round(s['height']), s['x0'])):
        for b in out:
            if (b['side'], b['group']) == (s['side'], s['group']) and abs(b['height'] - s['height']) < 8 and \
                    abs(b['front'] - s['front']) < 14 and b['x0'] <= s['x0'] < b['x1'] + 130:
                b['x1'], b['seats'] = max(b['x1'], s['x1']), b['seats'] + s['seats']
                break
        else:
            out.append({**s})
    return out


def _chairs(bench: dict) -> int:
    return sum(30 <= b - a <= 80 for a, b in bench['seats'])


def _pair(strips: list[dict]) -> tuple[dict, dict] | None:
    """The two benches of a stadium: alike (they may be of different materials: a color for each team), one on each side of
    the halfway line, near the pitch, the seats at the height of one. Two long rows of chairs come before anything else,
    even below the ground: the places of the officials beside them have a few chairs."""
    benches = [b for b in _benches(strips) if 200 <= b['x1'] - b['x0'] <= 3000
               and sum(e - a for a, e in b['seats']) >= .45 * (b['x1'] - b['x0'])]
    best = None
    for p in benches:
        for q in benches:
            if p['side'] != q['side'] or p['x1'] > q['x0'] or \
                    abs(p['front'] - q['front']) > 40 or abs(p['height'] - q['height']) > 15:
                continue
            a, b = p['x1'] - p['x0'], q['x1'] - q['x0']
            rows = min(_chairs(p), _chairs(q)) >= 5 and abs(_chairs(p) - _chairs(q)) <= 2
            height = abs((p['height'] + q['height']) / 2 - SEAT_HEIGHT) / 40
            cost = (2 * abs(a - b) / max(a, b) + abs(p['x0'] + q['x1']) / 1500 + (min(p['front'], q['front']) - 3500) / 900
                    + (min(height, .5) if rows else height) + max(0, q['x0'] - p['x1'] - 2200) / 600
                    + (.5 if p['side'] > 0 else 0))  # across from the camera in every stadium of the game but one
            if cost >= 2:
                continue
            cost -= .5 if rows else 0
            if best is None or cost < best[0]:
                best = (cost, p, q)
    return best and best[1:]


def _fits(tops: list[np.ndarray], place) -> bool:
    """There is a seat where the marker says."""
    x, y, z = place
    side = -1 if z < 0 else 1
    for t in tops:
        front, height = side * t[:, :, 2] - side * z, t[:, :, 1] - y
        if ((t[:, :, 0].min(1) <= x + 10) & (t[:, :, 0].max(1) >= x - 10) & (height.min(1) > 28) & (height.max(1) < 62)
                & (front.min(1) > -5) & (front.min(1) < 32)).any():
            return True
    return False


def _near(strips: list[dict], shown: list[int]) -> dict | None:
    """The bench a team's markers were meant for: the closest one along them."""
    xs, z, y = shown[:SEATS], shown[SEATS], shown[SEATS + 1]
    found = [(abs(s['front'] - FRONT_GAP - abs(z)) + abs(s['height'] - SEAT_HEIGHT - y), i, s)
             for i, s in enumerate(_benches(strips)) if s['side'] * z > 0 and 20 <= s['height'] <= 90
             and all(s['x0'] - 20 <= x <= s['x1'] + 20 for x in xs) and abs(s['front'] - abs(z)) < 350]
    return min(found)[2] if found else None


def _middle_seats(bench: dict) -> list[int]:
    chairs = [(a + b) // 2 for a, b in sorted(bench['seats']) if 30 <= b - a <= 80]
    if len(chairs) >= SEATS and len(chairs) >= len(bench['seats']) - 1:
        step = 2 if len(chairs) >= 2 * SEATS else 1
        first = (len(chairs) - (SEATS - 1) * step - 1) // 2
        return [chairs[first + i * step] for i in range(SEATS)]
    middle, step = (bench['x0'] + bench['x1']) // 2, min(130, (bench['x1'] - bench['x0'] - 60) // 2)
    return [middle - step, middle, middle + step]


def find(data: bytes) -> list[int] | None:
    """The field's value for the benches seen in the scene (slow: it reads every mesh): the scene's own places when they
    are in front of seats; None when no bench stands out."""
    try:
        d = rx3.unpack(data)
        tops = _seat_tops(d)
        places = _markers(d)
    except (ValueError, KeyError, struct.error, StopIteration, IndexError):
        return None
    now = read(d)
    if now and all(_fits(tops, p) for team in TEAMS for _, p in places[team][:SEATS]):
        return now
    strips = _strips(tops)
    teams = [now[:SIZE], now[SIZE:]] if now else None
    benches = [_near(strips, t) for t in teams] if teams else [None, None]
    if None in benches:
        teams, benches = None, _pair([s for s in strips if now is None or s['side'] * now[SEATS] > 0])
        if benches is None:
            return None
        if benches[0]['side'] > 0:
            benches = benches[::-1]
    out = []
    for i, bench in enumerate(benches):
        floor = round(bench['height']) - SEAT_HEIGHT
        out += teams[i][:SEATS] if teams else _middle_seats(bench)
        out += [bench['side'] * (bench['front'] - FRONT_GAP), 0 if abs(floor) <= 8 else floor]
    return out

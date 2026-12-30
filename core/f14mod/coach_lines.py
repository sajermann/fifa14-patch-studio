"""The coaches' areas painted on the ground of a stadium: the dashed white lines of its 3D scene (stadium3d).

The paint is a flat mesh whose half transparent texture has the lines, so where the lines are is read from the texture
of each triangle. An area is recognized by its two sides, the lines that go away from the pitch: two areas = four sides,
both of the same width. Everything is in cm of the scene, which are the ones of f14mod.attribdb.
"""
import numpy as np

from . import rx3, rx3mesh, stadium3d

SIDELINE = 3400
CELL = 5  # cm of the grid the paint is put on
_HALF, _DEPTH = 4500, 1800  # cm along the sideline (each way) and off it where the areas can be
_SIDE_LENGTH, _LINE_WIDTH = 45, 60  # cm of paint a side has at least, and how wide it can be
_WIDTHS = (200, 2000)  # cm of an area along the sideline
_FROM_LINE = 20  # cm: paint closer to the sideline than this is the sideline
_STEPS = 200  # points along the longest side of a triangle, at most
MARGIN = 30  # cm inside the lines the coach stays
MIN_DEPTH, MAX_DEPTH = 150, 600  # cm: some have only the corners of their sides, many go on until the bench


def _painted_points(p: np.ndarray, uv: np.ndarray, triangles: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """(n, 2) places (x, z) of the ground where a mesh has paint."""
    out, (rows, columns) = [], alpha.shape
    for t in triangles:
        a, b, c = p[t][:, [0, 2]]
        longest = max(np.linalg.norm(b - a), np.linalg.norm(c - a), np.linalg.norm(c - b))
        s, r = np.meshgrid(*[np.linspace(0, 1, int(min(_STEPS, max(2, longest // CELL))))] * 2)
        inside = s + r <= 1
        s, r = s[inside][:, None], r[inside][:, None]
        u = uv[t[0]] + s * (uv[t[1]] - uv[t[0]]) + r * (uv[t[2]] - uv[t[0]])
        seen = alpha[(u[:, 1] % 1 * rows).astype(int) % rows, (u[:, 0] % 1 * columns).astype(int) % columns] > 90
        out.append((a + s * (b - a) + r * (c - a))[seen])
    return np.concatenate(out) if out else np.zeros((0, 2))


def _paint(scene: bytes, textures: bytes) -> list[np.ndarray]:
    """The white paint near the sidelines, one array of points (x, z) per mesh."""
    d, found, by_name = rx3.unpack(scene), [], None
    meshes, materials, names = rx3mesh.meshes(d), stadium3d.materials(d), stadium3d.texture_names(d)
    for mesh, k in stadium3d.renderables(d):
        if mesh >= len(meshes) or k >= len(materials) or 'alpha' not in materials[k]['shader']:
            continue
        attrs, indices = meshes[mesh]['attrs'], meshes[mesh]['indices']
        texture = materials[k]['slots'].get('diffuseTexture')
        if not indices or 'p0' not in attrs or 't0' not in attrs or texture is None or texture >= len(names):
            continue
        p = np.asarray([v[:3] for v in attrs['p0']], dtype=float)
        if not stadium3d.on_the_ground(p[:, 1]):
            continue
        if by_name is None:  # only a stadium with something painted needs its textures
            t = rx3.unpack(textures)
            by_name = {x.get('name'): x for x in rx3.textures(t)}
        if names[texture] not in by_name:
            continue
        paint = stadium3d.marking(rx3.to_image(t, by_name[names[texture]]).convert('RGBA'))
        if paint is None:
            continue
        points = _painted_points(p, np.asarray([v[:2] for v in attrs['t0']], dtype=float),
                                 np.asarray(indices).reshape(-1, 3), np.asarray(paint)[:, :, 3])
        off = np.abs(points[:, 1]) - SIDELINE
        points = points[(off > _FROM_LINE) & (off < _DEPTH) & (np.abs(points[:, 0]) < _HALF)]
        if len(points):
            found.append(points)
    return found


def _sides(points: np.ndarray) -> list[tuple[float, float]]:
    """[(x, |z| where it ends)] of the lines that go away from the pitch."""
    grid = np.zeros((2 * _HALF // CELL + 1, _DEPTH // CELL + 1), bool)
    grid[((points[:, 0] + _HALF) // CELL).astype(int), ((np.abs(points[:, 1]) - SIDELINE) // CELL).astype(int)] = True
    columns = np.flatnonzero(grid.sum(1) * CELL >= _SIDE_LENGTH)
    if not len(columns):
        return []
    out = []
    for run in np.split(columns, np.flatnonzero(np.diff(columns) > 3) + 1):
        if (run[-1] - run[0]) * CELL < _LINE_WIDTH:
            end = np.flatnonzero(grid[run[0]:run[-1] + 1].any(0))[-1] * CELL + SIDELINE
            out.append(((run[0] + run[-1] + 1) / 2 * CELL - _HALF, end))
    return out


def _pair(sides: list[tuple[float, float]]) -> tuple | None:
    """The sides ((left, right), (left, right)) of the two areas: neighbors, the two areas of the same width (the widest
    ones when there are more). Three sides = the areas share the one between them."""
    def width(left: int) -> float:
        return sides[left + 1][0] - sides[left][0]
    apart = 1 if len(sides) == 3 else 2
    found = [(width(a) + width(b), a, b) for a in range(len(sides) - 1) for b in range(a + apart, len(sides) - 1)
             if all(_WIDTHS[0] <= width(i) <= _WIDTHS[1] for i in (a, b))
             and abs(width(a) - width(b)) <= .1 * max(width(a), width(b))]
    if not found:
        return None
    _, a, b = max(found)
    return (sides[a], sides[a + 1]), (sides[b], sides[b + 1])


def find(scene: bytes, textures: bytes, bench: int | None = None) -> list[list[int]] | None:
    """[x1, z1, x2, z2] of the two painted areas, MARGIN inside their lines, the one at the bigger x first and in each the
    bigger numbers first (as f14mod.attribdb has them); None = none stands out. bench: z of the substitutes: the areas
    are on their side of the pitch, in front of them. ValueError when the files cannot be read."""
    try:
        meshes = _paint(scene, textures)
    except (IndexError, KeyError, OSError) as e:  # struct.error is a ValueError
        raise ValueError(f'scene: {e}') from e
    for side in (-1, 1) if not bench else (1,) if bench > 0 else (-1,):
        points = [p[p[:, 1] * side > 0] for p in meshes]
        points = [p for p in points if len(p)]
        # each mesh by itself (a club's crest on the ground would be in the way), then all: some have a mesh for each area
        for group in (*points, *([np.concatenate(points)] if len(points) > 1 else ())):
            sides = _sides(group)
            pair = _pair(sides) if len(sides) <= 12 else None
            if not pair:
                continue
            out = []
            for (left, end), (right, other_end) in reversed(pair):
                mine = np.abs(group[(group[:, 0] > left) & (group[:, 0] < right), 1])
                if not len(mine):
                    break
                front = float(mine.min()) + MARGIN
                back = min(max(end, other_end, front + MIN_DEPTH), front + MAX_DEPTH, *([abs(bench) - 100] if bench else []))
                back = max(back, front + 50)
                near, far = sorted((round(side * front), round(side * back)), reverse=True)
                out.append([round(right - MARGIN), near, round(left + MARGIN), far])
            if len(out) == 2:
                return out
    return None

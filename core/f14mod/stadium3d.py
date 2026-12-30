"""A stadium of the game as one binary glTF (GLB) for the 3D preview: its meshes with their textures.

stadium_<id>.rx3 (sections: u32 type, offset, size, 0):
  0xC28193F0 / 0x005878F4 / 0x00587AA1  declaration, indices and vertices of each mesh (rx3mesh); positions in cm, y up;
                                        t0 = UV of the diffuse texture, t1 = UV of the baked light
  0x075BD958  materials: u32 size, u32 slot count, 8 bytes, shader name\\0, then per slot: slot name\\0 + u32 index into
              the scene's texture names (the 0x7A0B60DA entries of the names section). Slots: diffuseTexture,
              ambientTexture (the baked light, 2nd UV), normalMap, coeffMap, alphamask...
  0x7E2480EC  scene nodes: u32 size, 1, -1, 0, 4x4 matrix, bounding box (8 floats), u32 count, -1, then per
              renderable: bounding box (8 floats), u32 mesh index, u32 material index
stadium_<id>_<tod>_textures.rx3 (1 = day, 3 = night): the same texture names as the scene, in another order (found by
name).

The GLB has one node per renderable; each material carries the diffuse texture (baseColorTexture) and the baked light
(occlusionTexture on TEXCOORD_1), which the viewer applies as a light map (so no normals: nothing is lit). Not in it: the sky dome, the crowd and the
pitch's own grass (the game makes them at run time): the pitch is a standard one here, striped, with its lines.
"""
import io
import json
import math
import struct

import numpy as np
from PIL import Image

from . import rx3, rx3mesh

SCENE = 'data/sceneassets/stadium/stadium_{}.rx3'
TEXTURES = 'data/sceneassets/stadium/stadium_{}_{}_textures.rx3'  # stadium, time of day
TIMES = (1, 3)  # day, night
MATERIAL, NODE, TEXTURE_NAME = 0x075BD958, 0x7E2480EC, 0x7A0B60DA
CM_TO_M = 0.01
MAX_TEXTURE = 512  # the preview's textures are scaled down to this side (a stadium has 150-300 textures)
MAX_LIGHT = 256  # the baked light is soft: smaller still
SKIPPED_SHADERS = ('sky',)
FLAT = 6  # cm: a mesh this flat on the ground is painted on it (the coaches' areas, drains)
GRASS_TILE = 10.5  # m of the grass texture: two bands of the mower
PAINT = 155  # the paint of the ground is this light at least: white, or a light grey
LINE = 0.12  # m: the width of the pitch's lines


class StadiumError(LookupError):
    """The game has no such stadium file (or it cannot be read)."""


def _sections(d):
    return rx3mesh._sections(d)  # noqa: SLF001 - the same section table


def materials(d) -> list[dict]:
    """[{'shader', 'slots': {slot: index into texture_names}}] in file order."""
    out = []
    for kind, off, size, _ in _sections(d):
        if kind != MATERIAL:
            continue
        b = d[off:off + size]
        count = struct.unpack('<I', b[4:8])[0]
        end = b.index(b'\0', 16)
        shader, p, slots = b[16:end].decode('ascii', 'replace'), end + 1, {}
        for _ in range(count):
            end = b.index(b'\0', p)
            slots[b[p:end].decode('ascii', 'replace')] = struct.unpack('<I', b[end + 1:end + 5])[0]
            p = end + 5
        out.append({'shader': shader, 'slots': slots})
    return out


def renderables(d) -> list[tuple[int, int]]:
    """[(mesh index, material index)] of every scene node."""
    out = []
    for kind, off, _, _ in _sections(d):
        if kind != NODE:
            continue
        p = off + 16 + 64 + 32
        count = struct.unpack('<I', d[p:p + 4])[0]
        p += 8
        for _ in range(count):
            out.append(struct.unpack('<II', d[p + 32:p + 40]))
            p += 40
    return out


def texture_names(d) -> list[str]:
    """The scene's texture names (what the material slots index)."""
    for kind, off, _, _ in _sections(d):
        if kind == rx3mesh.NAMES:
            count = struct.unpack('<I', d[off + 4:off + 8])[0]
            p, out = off + 16, []
            for _ in range(count):
                entry, length = struct.unpack('<II', d[p:p + 8])
                if entry == TEXTURE_NAME:
                    out.append(d[p + 8:p + 8 + length].split(b'\0')[0].decode('ascii', 'replace'))
                p += 8 + length
            return out
    return []


def _encode(img: Image.Image, side: int) -> tuple[bytes, str]:
    """(bytes, mime) of a texture at most `side` pixels wide: JPEG when opaque, PNG when its alpha matters."""
    img.thumbnail((side, side))
    buf = io.BytesIO()
    if img.mode == 'RGBA' and img.getextrema()[3][0] < 250:
        img.save(buf, 'PNG', optimize=True)
        return buf.getvalue(), 'image/png'
    img.convert('RGB').save(buf, 'JPEG', quality=80)
    return buf.getvalue(), 'image/jpeg'


class _Glb:
    def __init__(self):
        self.buf = bytearray()
        self.views, self.accessors = [], []

    def view(self, data: bytes, target=None) -> int:
        self.buf.extend(b'\0' * (-len(self.buf) % 4))
        v = {'buffer': 0, 'byteOffset': len(self.buf), 'byteLength': len(data)}
        if target:
            v['target'] = target
        self.views.append(v)
        self.buf.extend(data)
        return len(self.views) - 1

    def accessor(self, arr: np.ndarray, comp: int, type_: str, target: int, minmax=False) -> int:
        a = {'bufferView': self.view(arr.tobytes(), target), 'componentType': comp, 'count': len(arr), 'type': type_}
        if minmax:
            a['min'], a['max'] = arr.min(axis=0).tolist(), arr.max(axis=0).tolist()
        self.accessors.append(a)
        return len(self.accessors) - 1

    def write(self, doc: dict) -> bytes:
        doc.update({'accessors': self.accessors, 'bufferViews': self.views,
                    'buffers': [{'byteLength': len(self.buf)}]})
        js = json.dumps(doc, separators=(',', ':')).encode()
        js += b' ' * (-len(js) % 4)
        self.buf.extend(b'\0' * (-len(self.buf) % 4))
        total = 12 + 8 + len(js) + 8 + len(self.buf)
        return (struct.pack('<4sII', b'glTF', 2, total) + struct.pack('<I4s', len(js), b'JSON') + js +
                struct.pack('<I4s', len(self.buf), b'BIN\0') + bytes(self.buf))


def on_the_ground(heights: np.ndarray) -> bool:
    """A mesh (the heights of its points, cm) painted on the ground."""
    return bool(len(heights) and np.ptp(heights) < FLAT and np.abs(heights).max() < 15)


def marking(img: Image.Image) -> Image.Image | None:
    """The white paint of a texture of the ground (the coaches' areas) as strong as the game shows it: the file has it
    half transparent. None = it is something else (a drain, dirt)."""
    a = np.asarray(img).copy()
    seen = a[a[:, :, 3] > 20][:, :3]
    if not len(seen) or seen.mean() < PAINT or np.ptp(seen.mean(0)) > 60:
        return None
    strength = max(2.0, 255 / a[:, :, 3].max())
    a[:, :, 3] = np.minimum(a[:, :, 3] * strength, 255)
    return Image.fromarray(a, 'RGBA')


def _grass(striped: bool) -> bytes:
    """A tile of grass (PNG), the same for every stadium: which cut and wear a match has is up to the game."""
    side = 256
    noise = np.random.default_rng(14).normal(0, 1, (side, side))
    noise = sum(noise[(np.arange(side) // n * n)[:, None], np.arange(side) // n * n] for n in (1, 2, 4)) * 3.5
    band = np.where(np.arange(side) < side // 2, 7, -7)[None, :] if striped else 0
    rgb = np.array([84, 134, 52])[None, None, :] + (noise + band)[:, :, None] * np.array([.8, 1, .6])
    b = io.BytesIO()
    Image.fromarray(np.clip(rgb, 0, 255).astype('uint8'), 'RGB').save(b, 'PNG')
    return b.getvalue()


def _pitch_lines() -> tuple[np.ndarray, np.ndarray]:
    """(vertices, indices) of the lines of the pitch: 105 x 68 m, where the game's are."""
    points, indices = [], []

    def quad(corners):
        n = len(points)
        points.extend((x, 0.02, z) for x, z in corners)
        indices.extend((n, n + 1, n + 2, n, n + 2, n + 3))

    def line(x1, z1, x2, z2):  # along x or z, from middle to middle of the line
        h = LINE / 2
        (x1, x2), (z1, z2) = sorted((x1, x2)), sorted((z1, z2))
        quad([(x1 - h, z1 - h), (x2 + h, z1 - h), (x2 + h, z2 + h), (x1 - h, z2 + h)])

    def arc(x, z, radius, start, end):
        steps = max(4, round(abs(end - start) * 12))
        around = [(math.cos(a), math.sin(a)) for a in np.linspace(start, end, steps + 1)]
        for (c1, s1), (c2, s2) in zip(around, around[1:]):
            quad([(x + r * c, z + r * s) for r, c, s in ((radius - LINE / 2, c1, s1), (radius + LINE / 2, c1, s1),
                                                        (radius + LINE / 2, c2, s2), (radius - LINE / 2, c2, s2))])

    def box(depth, half, s):
        line(s * 52.5, half, s * (52.5 - depth), half)
        line(s * 52.5, -half, s * (52.5 - depth), -half)
        line(s * (52.5 - depth), -half, s * (52.5 - depth), half)
    for s in (-1, 1):
        line(-52.5, s * 34, 52.5, s * 34)
        line(s * 52.5, -34, s * 52.5, 34)
        box(16.5, 20.16, s)
        box(5.5, 9.16, s)
        arc(s * 41.5, 0, 0.06, 0, 2 * math.pi)  # the penalty spot
        wide = math.acos(5.5 / 9.15)
        middle = math.pi if s > 0 else 0
        arc(s * 41.5, 0, 9.15, middle - wide, middle + wide)
        for z in (-34, 34):  # the corners
            to_pitch = math.atan2(-z, -s * 34)
            arc(s * 52.5, z, 1, to_pitch - math.pi / 4, to_pitch + math.pi / 4)
    line(0, -34, 0, 34)
    arc(0, 0, 9.15, 0, 2 * math.pi)
    arc(0, 0, 0.06, 0, 2 * math.pi)
    return np.asarray(points, dtype='<f4'), np.asarray(indices, dtype='<u4')


def available(files, sid: int) -> list[int]:
    """The times of day (TIMES) the stadium can be shown at: its scene and that time's textures exist."""
    if not files.exists(SCENE.format(sid)):
        return []
    return [t for t in TIMES if files.exists(TEXTURES.format(sid, t))]


def glb(files, sid: int, tod: int = 1) -> bytes:
    """The stadium as a GLB (meters, y up); raises StadiumError."""
    scene, textures = files.read(SCENE.format(sid)), files.read(TEXTURES.format(sid, tod))
    if scene is None or textures is None:
        raise StadiumError(f'stadium {sid} ({tod})')
    try:
        d, t = rx3.unpack(scene), rx3.unpack(textures)
        meshes, mats, links, names = rx3mesh.meshes(d), materials(d), renderables(d), texture_names(d)
        by_name = {x.get('name'): x for x in rx3.textures(t)}
    except (ValueError, IndexError, KeyError) as e:  # struct.error is a ValueError
        raise StadiumError(f'stadium {sid}: {e}') from e
    out = _Glb()
    images, gl_textures, gl_materials, gl_meshes, nodes = [], [], [], [], []
    texture_of: dict[int, int | None] = {}

    def texture(i: int, side: int = MAX_TEXTURE) -> int | None:
        if i not in texture_of:
            found = by_name.get(names[i]) if i < len(names) else None
            texture_of[i] = None
            if found is not None:
                try:
                    data, mime = _encode(rx3.to_image(t, found).convert('RGBA'), side)
                except (OSError, ValueError, KeyError, IndexError):
                    return None
                images.append({'bufferView': out.view(data), 'mimeType': mime})
                gl_textures.append({'source': len(images) - 1, 'sampler': 0})
                texture_of[i] = len(gl_textures) - 1
        return texture_of[i]

    def image(i: int | None) -> Image.Image | None:
        found = by_name.get(names[i]) if i is not None and i < len(names) else None
        try:
            return rx3.to_image(t, found).convert('RGBA') if found is not None else None
        except (OSError, ValueError, KeyError, IndexError):
            return None

    def marking_texture(i: int | None) -> int | None:
        img = image(i)
        img = marking(img) if img is not None else None
        if img is None:
            return None
        data, mime = _encode(img, MAX_TEXTURE)
        images.append({'bufferView': out.view(data), 'mimeType': mime})
        gl_textures.append({'source': len(images) - 1, 'sampler': 0})
        return len(gl_textures) - 1

    dry: dict[int, bool] = {}

    def only_when_wet(k: int) -> bool:
        """A layer over the ground that is fully transparent until it rains."""
        if k not in dry:
            img = image(mats[k]['slots'].get('diffuseTexture')) if mats[k]['shader'] == 'diffusewet' else None
            dry[k] = img is not None and img.getchannel('A').getextrema()[1] == 0
        return dry[k]

    grass_of: dict[bool, int] = {}

    def grass(striped: bool) -> int:
        if striped not in grass_of:
            images.append({'bufferView': out.view(_grass(striped)), 'mimeType': 'image/png'})
            gl_textures.append({'source': len(images) - 1, 'sampler': 0})
            grass_of[striped] = len(gl_textures) - 1
        return grass_of[striped]

    material_of: dict[tuple[int, bool], int] = {}

    def material(k: int, painted: bool) -> int:
        if (k, painted) not in material_of:
            m = mats[k] if k < len(mats) else {'shader': '', 'slots': {}}
            slots, pbr = m['slots'], {'metallicFactor': 0, 'roughnessFactor': 1}
            g = {'name': m['shader'], 'doubleSided': True, 'pbrMetallicRoughness': pbr}
            if m['shader'].startswith('pitch'):
                pbr['baseColorTexture'] = {'index': grass(m['shader'] == 'pitch')}  # the game draws its own
            elif 'diffuseTexture' in slots and (tex := texture(slots['diffuseTexture'])) is not None:
                pbr['baseColorTexture'] = {'index': tex}
            if 'ambientTexture' in slots and (tex := texture(slots['ambientTexture'], MAX_LIGHT)) is not None:
                g['occlusionTexture'] = {'index': tex, 'texCoord': 1}
            if 'alpha' in m['shader'] or 'glass' in m['shader']:
                if painted:  # half transparent: a cutoff would leave nothing of it
                    g['alphaMode'] = 'BLEND'
                    if (tex := marking_texture(slots.get('diffuseTexture'))) is not None:
                        pbr['baseColorTexture'] = {'index': tex}
                        g.pop('occlusionTexture', None)  # as clear as the lines of the pitch
                else:
                    g['alphaMode'], g['alphaCutoff'] = 'MASK', 0.4
            gl_materials.append(g)
            material_of[k, painted] = len(gl_materials) - 1
        return material_of[k, painted]

    has_pitch = False
    for mesh_i, mat_i in links:
        if mesh_i >= len(meshes) or (mat_i < len(mats) and (
                mats[mat_i]['shader'] in SKIPPED_SHADERS or only_when_wet(mat_i))):
            continue
        a = meshes[mesh_i]['attrs']
        if 'p0' not in a or not meshes[mesh_i]['indices']:
            continue
        pos = np.asarray([p[:3] for p in a['p0']], dtype='<f4') * CM_TO_M
        attrs = {'POSITION': out.accessor(pos, 5126, 'VEC3', 34962, minmax=True)}
        for key, attr in (('t0', 'TEXCOORD_0'), ('t1', 'TEXCOORD_1')):
            if key in a:
                attrs[attr] = out.accessor(np.asarray([v[:2] for v in a[key]], dtype='<f4'), 5126, 'VEC2', 34962)
        shader = mats[mat_i]['shader'] if mat_i < len(mats) else ''
        if shader.startswith('pitch'):
            has_pitch |= shader == 'pitch'
            attrs['TEXCOORD_0'] = out.accessor((pos[:, [0, 2]] / GRASS_TILE).astype('<f4'), 5126, 'VEC2', 34962)
        painted = on_the_ground(pos[:, 1] / CM_TO_M)
        idx = np.asarray(meshes[mesh_i]['indices'], dtype='<u4')
        small = idx.max() <= 0xFFFF
        ind = out.accessor(idx.astype('<u2') if small else idx, 5123 if small else 5125, 'SCALAR', 34963)
        gl_meshes.append({'primitives': [{'attributes': attrs, 'indices': ind, 'mode': 4,
                                          'material': material(mat_i, painted)}]})
        nodes.append({'mesh': len(gl_meshes) - 1, 'name': meshes[mesh_i]['name']})
    if has_pitch:
        points, idx = _pitch_lines()
        gl_materials.append({'name': 'lines', 'doubleSided': True, 'pbrMetallicRoughness': {
            'metallicFactor': 0, 'roughnessFactor': 1, 'baseColorFactor': [.72, .75, .7, 1]}})
        gl_meshes.append({'primitives': [{
            'attributes': {'POSITION': out.accessor(points, 5126, 'VEC3', 34962, minmax=True)},
            'indices': out.accessor(idx, 5125, 'SCALAR', 34963), 'mode': 4, 'material': len(gl_materials) - 1}]})
        nodes.append({'mesh': len(gl_meshes) - 1, 'name': 'pitch lines'})
    if not nodes:
        raise StadiumError(f'stadium {sid}: no meshes')
    doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': list(range(len(nodes)))}], 'nodes': nodes,
           'meshes': gl_meshes, 'materials': gl_materials, 'textures': gl_textures, 'images': images,
           'samplers': [{'wrapS': 10497, 'wrapT': 10497}]}
    return out.write(doc)

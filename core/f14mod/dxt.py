"""DXT1 (BC1) encoder with numpy, better than Pillow's on hard edges (in game, Pillow left a light,
blocky halo around a dark crest on a yellow jersey).

Per 4x4 block: endpoints from the bounding box and from the colors' principal axis (power iteration), the best
of the two, then up to two least-squares refinements of the endpoints for the chosen indices. Always 4-color mode
(c0 > c1). Output = linear blocks as in a DDS file. The smaller mips are where it matters most: up close in game a
small crest of a kit turned into light squares with Pillow's encoder.

The same encoder in Rust (core/native, built by tools/build_native.py into _native/) runs when its library is there:
tens of times faster, and in parallel in the build's picture threads (ctypes releases the GIL). Without it (or with
F14_NO_NATIVE=1) the numpy one below runs.
"""
import ctypes
import os
import sys

import numpy as np

WEIGHTS = np.array([1.0, 0.0, 2 / 3, 1 / 3], dtype=np.float32)  # weight of c0 for index 0..3


def _blocks(img):
    """(rows of blocks, columns of blocks, N x 16 x 3 float32) of a PIL image; sizes padded to multiples of 4."""
    a = np.asarray(img.convert('RGB'), dtype=np.float32)
    h, w = a.shape[:2]
    bh, bw = -(-h // 4), -(-w // 4)
    if (bh * 4, bw * 4) != (h, w):
        a = np.pad(a, ((0, bh * 4 - h), (0, bw * 4 - w), (0, 0)), mode='edge')
    blocks = a.reshape(bh, 4, bw, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3)
    return bh, bw, blocks


def _to565(c):
    q = np.clip(np.rint(c), 0, 255)
    r = (q[:, 0] * 31 + 127) // 255
    g = (q[:, 1] * 63 + 127) // 255
    b = (q[:, 2] * 31 + 127) // 255
    return (r.astype(np.int32) << 11) | (g.astype(np.int32) << 5) | b.astype(np.int32)


def _from565(v):
    r, g, b = v >> 11, (v >> 5) & 63, v & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], axis=-1).astype(np.float32)


def _fit(px, e0, e1):
    """(error, c0, c1, indices) of every block for endpoints e0/e1 (N x 3)."""
    a, b = _to565(e0), _to565(e1)
    a, b = np.maximum(a, b), np.minimum(a, b)
    same = a == b  # 4-color mode needs c0 > c1: move one endpoint by one step (index 0 still = the color)
    b = np.where(same & (a > 0), a - 1, b)
    a = np.where(same & (a == 0), 1, a)
    p0, p1 = _from565(a), _from565(b)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], axis=1)  # N x 4 x 3
    d = ((px[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)  # N x 16 x 4
    idx = d.argmin(-1)
    err = np.take_along_axis(d, idx[..., None], -1)[..., 0].sum(-1)
    return err, a, b, idx


def _refine(px, idx):
    """Least-squares endpoints for fixed indices (N x 3 each) and a mask of the blocks where it is defined."""
    w = WEIGHTS[idx]  # N x 16
    v = 1 - w
    aa, bb, ab = (w * w).sum(1), (v * v).sum(1), (w * v).sum(1)
    ax, bx = (w[..., None] * px).sum(1), (v[..., None] * px).sum(1)
    det = aa * bb - ab * ab
    ok = np.abs(det) > 1e-6
    det = np.where(ok, det, 1)
    e0 = (bb[:, None] * ax - ab[:, None] * bx) / det[:, None]
    e1 = (aa[:, None] * bx - ab[:, None] * ax) / det[:, None]
    return e0, e1, ok


def _keep_better(best, cand, mask=None):
    better = cand[0] < best[0]
    if mask is not None:
        better &= mask
    return tuple(np.where(better[:, None] if x.ndim == 2 else better, y, x) for x, y in zip(best, cand))


def encode(img):
    """DXT1 data of a PIL image (blocks in rows, as in a DDS file)."""
    return _encode_blocks(_blocks(img)[2])


NATIVE_VERSION = 1  # f14_native_version() of the library this module expects
_LIBRARY = {'win32': 'f14native.dll', 'darwin': 'libf14native.dylib'}.get(sys.platform, 'libf14native.so')


def _load_native():
    """The Rust library's DXT1 function, or None (not built, another version, or F14_NO_NATIVE=1)."""
    if os.environ.get('F14_NO_NATIVE'):
        return None
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_native', _LIBRARY)
    if not os.path.isfile(path):
        return None
    try:
        lib = ctypes.CDLL(path)
        if lib.f14_native_version() != NATIVE_VERSION:
            return None
        fn = lib.f14_dxt1_blocks
    except (OSError, AttributeError):
        return None
    fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    fn.restype = None
    return fn


_native = _load_native()


def native() -> bool:
    """Whether the Rust encoder is in use."""
    return _native is not None


def _encode_blocks(px):
    """DXT1 data of N x 16 x 3 float32 blocks."""
    if _native is None:
        return _encode_blocks_numpy(px)
    px = np.ascontiguousarray(px, dtype=np.float32)
    out = np.empty(len(px) * 8, dtype=np.uint8)
    _native(px.ctypes.data, len(px), out.ctypes.data)
    return out.tobytes()


def _encode_blocks_numpy(px):
    """DXT1 data of N x 16 x 3 float32 blocks (numpy)."""
    lo, hi = px.min(1), px.max(1)
    best = _fit(px, hi, lo)
    mean = px.mean(1)
    centered = px - mean[:, None, :]
    cov = np.einsum('nki,nkj->nij', centered, centered)
    axis = hi - lo
    axis = np.where(np.abs(axis).sum(1, keepdims=True) > 0, axis, 1)
    for _ in range(4):
        axis = np.einsum('nij,nj->ni', cov, axis)
        axis /= np.maximum(np.abs(axis).max(1, keepdims=True), 1e-6)
    norm = np.maximum((axis * axis).sum(1), 1e-6)
    proj = np.einsum('nki,ni->nk', centered, axis) / norm[:, None]
    best = _keep_better(best, _fit(px, mean + axis * proj.max(1)[:, None], mean + axis * proj.min(1)[:, None]))
    for _ in range(2):
        e0, e1, ok = _refine(px, best[3])
        best = _keep_better(best, _fit(px, e0, e1), ok)
    _, a, b, idx = best
    bits = (idx.astype(np.uint32) << (2 * np.arange(16, dtype=np.uint32))).sum(1, dtype=np.uint32)
    out = np.zeros(len(px), dtype=[('c0', '<u2'), ('c1', '<u2'), ('bits', '<u4')])
    out['c0'], out['c1'], out['bits'] = a, b, bits
    return out.tobytes()


def encode_dxt5(img, pillow_blocks):
    """DXT5 data of an RGBA picture: Pillow's alpha blocks (the 8 first bytes of each block are fine) with this
    encoder's colors. The invisible pixels take the mean color of the visible ones of their block, so they do not
    spend the block's two colors."""
    _, _, rgb = _blocks(img)
    _, _, alpha = _blocks(img.getchannel('A'))
    alpha = alpha[..., :1]
    total = alpha.sum(1, keepdims=True)
    mean = (rgb * alpha).sum(1, keepdims=True) / np.maximum(total, 1)
    rgb = np.where((alpha == 0) & (total > 0), mean, rgb)
    blocks = np.frombuffer(pillow_blocks, dtype=np.uint8).reshape(-1, 16).copy()
    blocks[:, 8:] = np.frombuffer(_encode_blocks(rgb), dtype=np.uint8).reshape(-1, 8)
    return blocks.tobytes()

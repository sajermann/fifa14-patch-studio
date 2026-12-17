"""The DXT1 encoder: the Rust library (core/native) gives the numpy encoder's blocks."""
import numpy as np
import pytest
from PIL import Image

from f14mod import dxt


def _decode(data: bytes) -> np.ndarray:
    """N x 16 x 3 colors of DXT1 blocks (4-color mode)."""
    b = np.frombuffer(data, dtype=[('c0', '<u2'), ('c1', '<u2'), ('bits', '<u4')])

    def rgb(v):
        v = v.astype(np.int32)
        r, g, bl = v >> 11, (v >> 5) & 63, v & 31
        return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (bl << 3) | (bl >> 2)], -1).astype(np.float32)
    p0, p1 = rgb(b['c0']), rgb(b['c1'])
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)
    idx = (b['bits'][:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    return np.take_along_axis(pal, idx[..., None].astype(np.int64), 1)


def _picture(size=128) -> Image.Image:
    """Gradients, flat areas, hard edges and noise: the cases of a kit."""
    y, x = np.mgrid[0:size, 0:size]
    a = np.stack([x * 2 % 256, y * 2 % 256, (x + y) % 256], -1).astype(np.float64)
    a[:size // 2, :size // 2] = (200, 30, 30)
    a[size // 4:size // 2, size // 4:size // 2] = (250, 230, 20)
    a += np.random.default_rng(1).normal(0, 6, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


@pytest.mark.skipif(not dxt.native(), reason='native library not built (tools/build_native.py)')
def test_the_native_encoder_gives_the_numpy_blocks():
    _, _, blocks = dxt._blocks(_picture())
    numpy_data, native_data = dxt._encode_blocks_numpy(blocks), dxt._encode_blocks(blocks)
    assert len(native_data) == len(numpy_data) == len(blocks) * 8
    same = np.frombuffer(native_data, np.uint64) == np.frombuffer(numpy_data, np.uint64)
    assert same.mean() > 0.99  # float rounding may pick another, equally good, endpoint in a few blocks
    error = lambda data: ((_decode(data) - blocks) ** 2).sum()  # noqa: E731
    assert error(native_data) <= error(numpy_data) * 1.001


def test_both_encoders_keep_flat_blocks_exact():
    blocks = np.zeros((3, 16, 3), dtype=np.float32)
    blocks[0] = (0, 0, 0)
    blocks[1] = (255, 255, 255)
    blocks[2] = (8, 4, 8)  # a 565 color
    for data in (dxt._encode_blocks_numpy(blocks), dxt._encode_blocks(blocks)):
        assert np.array_equal(_decode(data), blocks)

//! Native helpers of f14mod, loaded with ctypes (f14mod/dxt.py). A plain C ABI: no Python headers, so one build
//! serves any Python version; ctypes releases the GIL during the call, so the build's picture threads encode in
//! parallel.
//!
//! The DXT1 (BC1) encoder is f14mod.dxt's numpy one, block by block, in the same steps and f32 math:
//! endpoints from the bounding box and from the colors' principal axis (power iteration), the best of the two, then
//! two least-squares refinements of the endpoints for the chosen indices. Always 4-color mode (c0 > c1).

use std::slice;

type V = [f32; 3];

const WEIGHTS: [f32; 4] = [1.0, 0.0, 2.0 / 3.0, 1.0 / 3.0]; // weight of c0 for index 0..3

/// DXT1 blocks of `n` blocks of 4x4 RGB pixels: `px` = n x 16 x 3 f32 (0..255), `out` = n x 8 bytes (c0 u16,
/// c1 u16, index bits u32, little-endian), as in a DDS file.
///
/// # Safety
/// `px` must point to n * 48 f32 and `out` to n * 8 writable bytes.
#[no_mangle]
pub unsafe extern "C" fn f14_dxt1_blocks(px: *const f32, n: usize, out: *mut u8) {
    let px = slice::from_raw_parts(px, n * 48);
    let out = slice::from_raw_parts_mut(out, n * 8);
    for (src, dst) in px.chunks_exact(48).zip(out.chunks_exact_mut(8)) {
        let mut block = [[0f32; 3]; 16];
        for (k, p) in block.iter_mut().enumerate() {
            *p = [src[k * 3], src[k * 3 + 1], src[k * 3 + 2]];
        }
        let (a, b, bits) = encode_block(&block);
        dst[0..2].copy_from_slice(&(a as u16).to_le_bytes());
        dst[2..4].copy_from_slice(&(b as u16).to_le_bytes());
        dst[4..8].copy_from_slice(&bits.to_le_bytes());
    }
}

/// Version of this library's functions (f14mod.dxt checks it: an older library left in place is not used).
#[no_mangle]
pub extern "C" fn f14_native_version() -> u32 {
    1
}

fn to565(c: V) -> i32 {
    let q = |x: f32| x.round_ties_even().clamp(0.0, 255.0) as i32;
    let (r, g, b) = (q(c[0]), q(c[1]), q(c[2]));
    (((r * 31 + 127) / 255) << 11) | (((g * 63 + 127) / 255) << 5) | ((b * 31 + 127) / 255)
}

fn from565(v: i32) -> V {
    let (r, g, b) = (v >> 11, (v >> 5) & 63, v & 31);
    [((r << 3) | (r >> 2)) as f32, ((g << 2) | (g >> 4)) as f32, ((b << 3) | (b >> 2)) as f32]
}

#[derive(Clone, Copy)]
struct Fit {
    err: f32,
    a: i32,
    b: i32,
    idx: [u8; 16],
}

/// Error, endpoints and indices of a block for endpoints e0 / e1.
fn fit(px: &[V; 16], e0: V, e1: V) -> Fit {
    let (x, y) = (to565(e0), to565(e1));
    let (mut a, mut b) = (x.max(y), x.min(y));
    if a == b {
        // 4-color mode needs c0 > c1: move one endpoint by one step (index 0 still = the color)
        if a > 0 {
            b = a - 1;
        } else {
            a = 1;
        }
    }
    let (p0, p1) = (from565(a), from565(b));
    let mut pal = [p0, p1, [0.0; 3], [0.0; 3]];
    for c in 0..3 {
        pal[2][c] = (2.0 * p0[c] + p1[c]) / 3.0;
        pal[3][c] = (p0[c] + 2.0 * p1[c]) / 3.0;
    }
    let mut idx = [0u8; 16];
    let mut err = 0f32;
    for (k, p) in px.iter().enumerate() {
        let mut best = f32::INFINITY;
        for (j, q) in pal.iter().enumerate() {
            let d = (p[0] - q[0]).powi(2) + (p[1] - q[1]).powi(2) + (p[2] - q[2]).powi(2);
            if d < best {
                best = d;
                idx[k] = j as u8;
            }
        }
        err += best;
    }
    Fit { err, a, b, idx }
}

/// Least-squares endpoints for fixed indices, or None where they are not defined.
fn refine(px: &[V; 16], idx: &[u8; 16]) -> Option<(V, V)> {
    let (mut aa, mut bb, mut ab) = (0f32, 0f32, 0f32);
    let (mut ax, mut bx) = ([0f32; 3], [0f32; 3]);
    for (p, &i) in px.iter().zip(idx) {
        let w = WEIGHTS[i as usize];
        let v = 1.0 - w;
        aa += w * w;
        bb += v * v;
        ab += w * v;
        for c in 0..3 {
            ax[c] += w * p[c];
            bx[c] += v * p[c];
        }
    }
    let det = aa * bb - ab * ab;
    if det.abs() <= 1e-6 {
        return None;
    }
    let mut e0 = [0f32; 3];
    let mut e1 = [0f32; 3];
    for c in 0..3 {
        e0[c] = (bb * ax[c] - ab * bx[c]) / det;
        e1[c] = (aa * bx[c] - ab * ax[c]) / det;
    }
    Some((e0, e1))
}

fn encode_block(px: &[V; 16]) -> (i32, i32, u32) {
    let mut lo = px[0];
    let mut hi = px[0];
    let mut sum = [0f32; 3];
    for p in px {
        for c in 0..3 {
            lo[c] = lo[c].min(p[c]);
            hi[c] = hi[c].max(p[c]);
            sum[c] += p[c];
        }
    }
    let mut best = fit(px, hi, lo);

    // principal axis of the colors (power iteration on their covariance)
    let mean = [sum[0] / 16.0, sum[1] / 16.0, sum[2] / 16.0];
    let mut centered = [[0f32; 3]; 16];
    let mut cov = [[0f32; 3]; 3];
    for (k, p) in px.iter().enumerate() {
        for c in 0..3 {
            centered[k][c] = p[c] - mean[c];
        }
        for i in 0..3 {
            for j in 0..3 {
                cov[i][j] += centered[k][i] * centered[k][j];
            }
        }
    }
    let mut axis = [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]];
    if axis[0].abs() + axis[1].abs() + axis[2].abs() <= 0.0 {
        axis = [1.0, 1.0, 1.0];
    }
    for _ in 0..4 {
        let mut next = [0f32; 3];
        for i in 0..3 {
            next[i] = cov[i][0] * axis[0] + cov[i][1] * axis[1] + cov[i][2] * axis[2];
        }
        let m = next[0].abs().max(next[1].abs()).max(next[2].abs()).max(1e-6);
        axis = [next[0] / m, next[1] / m, next[2] / m];
    }
    let norm = (axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2]).max(1e-6);
    let (mut pmin, mut pmax) = (f32::INFINITY, f32::NEG_INFINITY);
    for c in &centered {
        let proj = (c[0] * axis[0] + c[1] * axis[1] + c[2] * axis[2]) / norm;
        pmin = pmin.min(proj);
        pmax = pmax.max(proj);
    }
    let along = |t: f32| [mean[0] + axis[0] * t, mean[1] + axis[1] * t, mean[2] + axis[2] * t];
    let cand = fit(px, along(pmax), along(pmin));
    if cand.err < best.err {
        best = cand;
    }

    for _ in 0..2 {
        if let Some((e0, e1)) = refine(px, &best.idx) {
            let cand = fit(px, e0, e1);
            if cand.err < best.err {
                best = cand;
            }
        }
    }
    let mut bits = 0u32;
    for (k, &i) in best.idx.iter().enumerate() {
        bits |= (i as u32) << (2 * k);
    }
    (best.a, best.b, bits)
}

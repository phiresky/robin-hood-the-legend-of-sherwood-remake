//! Open-edge triangle contacts for the offline animation auditor.
//!
//! The first mesh is usually a thin prop. Rotate the broad phase into that
//! prop's frame, then test surviving pairs in the supplied world coordinates.

type V = [f64; 3];
type Face = [u32; 3];
type Bounds = [V; 2];

#[inline]
fn sub(a: V, b: V) -> V {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

#[inline]
fn dot(a: V, b: V) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[inline]
fn cross(a: V, b: V) -> V {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn pierces([a, b, c]: [V; 3], [x, y, z]: [V; 3]) -> bool {
    let u = sub(y, x);
    let v = sub(z, x);
    [(a, b), (b, c), (c, a)].into_iter().any(|(start, end)| {
        let edge = sub(end, start);
        let p = cross(edge, v);
        let det = dot(p, u);
        if det.abs() <= 1e-10 {
            return false;
        }
        let delta = sub(start, x);
        let s = dot(p, delta) / det;
        if s <= 0.0 || s >= 1.0 {
            return false;
        }
        let q = cross(delta, u);
        let r = dot(q, edge) / det;
        let d = dot(q, v) / det;
        r > 0.0 && s + r < 1.0 && d > 0.0 && d < 1.0
    })
}

#[inline]
fn project(p: V, axes: &[V; 3]) -> V {
    [dot(p, axes[0]), dot(p, axes[1]), dot(p, axes[2])]
}

#[inline]
fn bounds([a, b, c]: [V; 3]) -> Bounds {
    [
        std::array::from_fn(|i| a[i].min(b[i]).min(c[i])),
        std::array::from_fn(|i| a[i].max(b[i]).max(c[i])),
    ]
}

#[inline]
fn meet(a: &Bounds, b: &Bounds) -> bool {
    [0, 2, 1]
        .into_iter()
        .all(|i| a[0][i] <= b[1][i] && b[0][i] <= a[1][i])
}

// Group faces in their original order. Each bit marks one face whose
// projected interval starts or ends in a given bin. Prefixes and suffixes
// reject groups of 64 faces without changing which crossing is returned.
const BINS: usize = 16;
type Slab = [[u64; BINS]; 6];

fn bins(b: &Bounds, origin: V, scale: V) -> [usize; 6] {
    std::array::from_fn(|i| {
        let axis = i % 3;
        let x = (b[i / 3][axis] - origin[axis]) * scale[axis];
        (x as usize).min(BINS - 1)
    })
}

fn slabs(boxes: &[Bounds], origin: V, scale: V) -> Vec<Slab> {
    boxes
        .chunks(64)
        .map(|chunk| {
            let mut mask = [[0u64; BINS]; 6];
            for (i, b) in chunk.iter().enumerate() {
                for (bound, bin) in bins(b, origin, scale).into_iter().enumerate() {
                    mask[bound][bin] |= 1 << i;
                }
            }
            for axis in 0..3 {
                for k in 1..BINS {
                    mask[axis][k] |= mask[axis][k - 1];
                    mask[axis + 3][BINS - 1 - k] |= mask[axis + 3][BINS - k];
                }
            }
            mask
        })
        .collect()
}

fn first<const SAME_SURFACE: bool>(
    v: &[V],
    f: &[Face],
    axes: &[V; 3],
    points: &[V],
    faces: &[Face],
) -> i64 {
    // All indices are checked before reaching this function.
    let mut extent = [[f64::INFINITY; 3], [f64::NEG_INFINITY; 3]];
    let projected: Vec<_> = v
        .iter()
        .map(|&x| {
            let p = project(x, axes);
            for i in 0..3 {
                extent[0][i] = extent[0][i].min(p[i]);
                extent[1][i] = extent[1][i].max(p[i]);
            }
            p
        })
        .collect();
    let boxes: Vec<_> = f
        .iter()
        .map(|t| bounds(t.map(|i| projected[i as usize])))
        .collect();
    let scale = std::array::from_fn(|i| BINS as f64 / (extent[1][i] - extent[0][i]).max(1e-10));
    let blocks = slabs(&boxes, extent[0], scale);
    // Reject most body triangles with just two precomputed plane comparisons.
    let other: Vec<_> = points
        .iter()
        .map(|&x| {
            let p = project(x, axes);
            let mut code = 0;
            for i in 0..3 {
                if p[i] < extent[0][i] {
                    code |= 1 << (i * 2);
                }
                if p[i] > extent[1][i] {
                    code |= 2 << (i * 2);
                }
            }
            (p, code as u8)
        })
        .collect();
    for (j, face) in faces.iter().enumerate() {
        let [a, b, c] = face.map(|i| other[i as usize]);
        if a.1 & b.1 & c.1 != 0 {
            continue;
        }
        let box_b = bounds([a.0, b.0, c.0]);
        let tri_b = face.map(|k| points[k as usize]);
        // Keep faces starting before the far bin and ending after the
        // near bin on each axis. Confirm overlap with unrounded bounds.
        let [x0, y0, z0, x1, y1, z1] = bins(&box_b, extent[0], scale);
        for (base, mask) in blocks.iter().enumerate() {
            if SAME_SURFACE && base * 64 >= j {
                break;
            }
            let mut ids =
                mask[0][x1] & mask[1][y1] & mask[2][z1] & mask[3][x0] & mask[4][y0] & mask[5][z0];
            while ids != 0 {
                let i = base * 64 + ids.trailing_zeros() as usize;
                ids &= ids - 1;
                if SAME_SURFACE && i >= j {
                    break;
                }
                let box_a = &boxes[i];
                if meet(box_a, &box_b) {
                    // A shared corner or edge is an intentional contact.
                    if SAME_SURFACE && f[i].iter().any(|k| face.contains(k)) {
                        continue;
                    }
                    let tri_a = f[i].map(|k| v[k as usize]);
                    if pierces(tri_a, tri_b) || pierces(tri_b, tri_a) {
                        return ((j as i64) << 32) | i as i64;
                    }
                }
            }
        }
    }
    -1
}

/// # Safety
/// Caller must supply initialized, aligned contiguous arrays with the given
/// lengths. The three projection axes are stored as three consecutive rows.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn contact_pair(
    v: *const V,
    nv: usize,
    f: *const Face,
    nf: usize,
    axes: *const [V; 3],
    points: *const V,
    np: usize,
    faces: *const Face,
    nt: usize,
) -> i64 {
    if nv == 0 || np == 0 || nf == 0 || nt == 0 {
        return -1;
    }
    if nf > i32::MAX as usize || nt > i32::MAX as usize {
        return -2;
    }
    let (a, t, b, u, basis) = unsafe {
        (
            std::slice::from_raw_parts(v, nv),
            std::slice::from_raw_parts(f, nf),
            std::slice::from_raw_parts(points, np),
            std::slice::from_raw_parts(faces, nt),
            &*axes,
        )
    };
    if t.iter().flatten().any(|&i| i as usize >= nv)
        || u.iter().flatten().any(|&i| i as usize >= np)
    {
        return -2;
    }
    first::<false>(a, t, basis, b, u)
}

/// # Safety
/// Supply initialized, aligned contiguous arrays with the given lengths.
/// Adjacent triangles must share indices, including along texture seams.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn self_contact(v: *const V, nv: usize, f: *const Face, nf: usize) -> i64 {
    if nf == 0 {
        return -1;
    }
    if nv == 0 || nf > i32::MAX as usize {
        return -2;
    }
    let (a, t) = unsafe {
        (
            std::slice::from_raw_parts(v, nv),
            std::slice::from_raw_parts(f, nf),
        )
    };
    if t.iter().flatten().any(|&i| i as usize >= nv) {
        return -2;
    }
    let basis = [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]];
    first::<true>(a, t, &basis, a, t)
}

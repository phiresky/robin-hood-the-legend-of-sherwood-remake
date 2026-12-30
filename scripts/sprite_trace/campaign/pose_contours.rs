//! Camera-space samples on the exposed contour of a skinned model.
//!
//! Retain the winning triangle and barycentric coordinates. This lets the
//! caller exclude occluding equipment and differentiate only visible skin.
use std::slice;

type Point = [f32; 3];
// Depth, triangle, weights at the second and third corners.
type Pixel = (f32, i32, f32, f32);
const EMPTY: Pixel = (f32::NEG_INFINITY, -1, 0., 0.);

fn draw(points: &[Point], triangles: &[[u32; 3]], n: usize, output: &mut [Pixel]) {
    let last = n as i32 - 1;
    for (index, &[i, j, k]) in triangles.iter().enumerate() {
        let a = points[i as usize];
        let b = points[j as usize];
        let c = points[k as usize];
        let x0 = (a[0].min(b[0]).min(c[0]).ceil() as i32).max(0);
        let x1 = (a[0].max(b[0]).max(c[0]).floor() as i32).min(last);
        if x1 < x0 {
            continue;
        }
        let y0 = (a[1].min(b[1]).min(c[1]).ceil() as i32).max(0);
        let y1 = (a[1].max(b[1]).max(c[1]).floor() as i32).min(last);
        if y1 < y0 {
            continue;
        }
        let ax = b[0] - a[0];
        let ay = b[1] - a[1];
        let bx = c[0] - a[0];
        let by = c[1] - a[1];
        let det = ax * by - bx * ay;
        if det.abs() < 1e-9 {
            continue;
        }
        let inv = det.recip();
        let dx = by * inv;
        let dy = -bx * inv;
        let ex = -ay * inv;
        let ey = ax * inv;
        for y in y0..=y1 {
            let fy = y as f32 - a[1];
            let row = y as usize * n;
            for x in x0..=x1 {
                let fx = x as f32 - a[0];
                let u = fx * dx + fy * dy;
                let v = fx * ex + fy * ey;
                let w = 1.0 - u - v;
                if u.min(v).min(w) < -1.0e-5 {
                    continue;
                }
                let z = a[2] * w + b[2] * u + c[2] * v;
                let hit = &mut output[row + x as usize];
                if z > hit.0 {
                    *hit = (z, index as i32, u, v);
                }
            }
        }
    }
}

/// # Safety
/// Caller supplies contiguous arrays of the declared lengths. Output rows
/// store the view, triangle, edge x and y, outward step and two weights.
/// The offset in each view is the top left of its crop in native pixels.
/// Indices in the output must be exactly representable in single precision.
#[no_mangle]
pub unsafe extern "C" fn outline(
    pos: *const [f32; 3],
    nv: usize,
    triangles: *const [u32; 3],
    nf: usize,
    views: *const [[f32; 3]; 3],
    nd: usize,
    offsets: *const [f32; 2],
    size: usize,
    rate: usize,
    rows: *mut [f32; 8],
    capacity: usize,
) -> isize {
    let v = slice::from_raw_parts(pos, nv);
    let faces = slice::from_raw_parts(triangles, nf);
    let views = slice::from_raw_parts(views, nd);
    let offsets = slice::from_raw_parts(offsets, nd);
    let rows = slice::from_raw_parts_mut(rows, capacity);
    if size < 5
        || size > 2048
        || rate < 1
        || rate > 16
        || nd > (1 << 24)
        || nf > (1 << 24)
        || faces.iter().flatten().any(|&i| i as usize >= nv)
    {
        return -2;
    }
    let mut surface = vec![EMPTY; size * size];
    let mut camera = vec![[0.; 3]; nv];
    let mut count = 0;
    for (d, basis) in views.iter().enumerate() {
        let [left, top] = offsets[d];
        let mut minx = size;
        let mut maxx = 0;
        let mut miny = size;
        let mut maxy = 0;
        for (pt, c) in v.iter().zip(&mut camera) {
            let dot = |[x, y, z]: [f32; 3]| pt[0] * x + pt[1] * y + pt[2] * z;
            c[0] = (dot(basis[0]) - left) * rate as f32 - 0.5;
            c[1] = (dot(basis[1]) - top) * rate as f32 - 0.5;
            c[2] = dot(basis[2]);
            minx = minx.min(c[0] as usize);
            miny = miny.min(c[1] as usize);
            maxx = maxx.max(c[0] as usize);
            maxy = maxy.max(c[1] as usize);
        }
        if minx < 1 || miny < 1 || maxx >= size - 1 || maxy >= size - 1 {
            return -3;
        }
        surface.fill(EMPTY);
        draw(&camera, faces, size, &mut surface);
        for y in miny..=maxy {
            for x in minx..=maxx {
                let z = y * size + x;
                let (_, i, u, v) = surface[z];
                if i < 0 {
                    continue;
                }
                for (j, dx, dy) in [
                    (z + 1, 1, 0),
                    (z - 1, -1, 0),
                    (z + size, 0, 1),
                    (z - size, 0, -1),
                ] {
                    if surface[j].1 >= 0 {
                        continue;
                    }
                    if count == capacity {
                        return -1;
                    }
                    rows[count] = [
                        d as f32, i as f32, x as f32, y as f32, dx as f32, dy as f32, u, v,
                    ];
                    count += 1;
                }
            }
        }
    }
    count as isize
}

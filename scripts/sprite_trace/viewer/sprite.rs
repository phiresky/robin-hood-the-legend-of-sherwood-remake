//! Live single-facing counterpart of the campaign sprite baker.
//! The caller writes geometry once, then updates only column-major joint matrices.
mod fit;
use fit::{Camera, Fit, Light, Shadow, rim_color};
use std::cell::RefCell;

const SIDE: usize = 256;
const SS: usize = SIDE * 2;
const MID: f32 = (SS as f32 - 1.) / 2.;
const ST: f32 = 0.544639035;
const CT: f32 = 0.838670568;
type V3 = [f32; 3];
type Pixel = [u8; 4];

#[derive(Default)]
struct Texture {
    width: usize,
    height: usize,
    pixels: Vec<Pixel>,
}

impl Texture {
    fn half(&self) -> Self {
        let w = (self.width / 2).max(1);
        let h = (self.height / 2).max(1);
        let mut pixels = Vec::with_capacity(w * h);
        for y in 0..h {
            for x in 0..w {
                let i = (2 * y) * self.width + 2 * x;
                let j = i + usize::from(self.width > 1);
                let dy = if self.height > 1 { self.width } else { 0 };
                let avg = |a: u8, b: u8| (a as u16 + b as u16).div_ceil(2) as u8;
                let p = &self.pixels;
                pixels.push(std::array::from_fn(|k| {
                    avg(avg(p[i][k], p[j][k]), avg(p[i + dy][k], p[j + dy][k]))
                }));
            }
        }
        Self {
            width: w,
            height: h,
            pixels,
        }
    }

    fn sample(&self, uv: [f32; 2]) -> [f32; 4] {
        let axis = |u: f32, n: usize| {
            let x = u.rem_euclid(1.) * n as f32 - 0.5;
            let i = (x.floor() as i32).rem_euclid(n as i32) as usize;
            (i, (i + 1) % n, x - x.floor())
        };
        let (x, x1, u) = axis(uv[0], self.width);
        let (y, y1, v) = axis(uv[1], self.height);
        std::array::from_fn(|k| {
            let row = |j: usize| {
                self.pixels[j * self.width + x][k] as f32 * (1. - u)
                    + self.pixels[j * self.width + x1][k] as f32 * u
            };
            row(y) * (1. - v) + row(y1) * v
        })
    }
}

#[derive(Clone, Copy, Default)]
struct Vertex {
    position: V3,
    normal: V3,
    uv: [f32; 2],
    color: V3,
    texture: usize,
    shadow: [f32; 2],
}

fn project(
    v: &[f32; 20],
    matrices: &[[f32; 16]],
    (s, c): (f32, f32),
    scale: f32,
    center: V3,
    fit: &Fit,
) -> Vertex {
    let mut m = [0.; 16];
    for j in 0..4 {
        let w = v[16 + j];
        if w != 0. {
            let bone = &matrices[v[12 + j] as usize];
            for k in 0..16 {
                m[k] += w * bone[k];
            }
        }
    }
    let rotate = |offset: usize| {
        let [x, y, z]: V3 = std::array::from_fn(|k| {
            let a = m[k] * v[offset] + m[k + 4] * v[offset + 1] + m[k + 8] * v[offset + 2];
            if offset == 0 {
                (a + m[k + 12] - center[k]) * scale
            } else {
                a
            }
        });
        [c * x + s * z, y, c * z - s * x]
    };
    let [x, y, z] = rotate(0);
    let Camera { st, ct, sx, sy, .. } = fit.camera;
    let q = &fit.shadow;
    let lift = (y / 32.).clamp(0., 1.);
    Vertex {
        position: [MID + x + sx, MID - ct * y + st * z + sy, st * y + ct * z],
        normal: rotate(3),
        uv: [v[6], v[7]],
        color: [v[8], v[9], v[10]],
        texture: v[11] as usize,
        shadow: [
            MID + x + q.dx * y + lift * q.width * x + sx,
            MID + st * (z + q.dz * y) + lift * (q.depth * st * z + 2. * q.offset) + sy,
        ],
    }
}

#[derive(Clone, Copy)]
struct Sample {
    depth: f32,
    rgb: V3,
    shadow: bool,
}

fn raster<const SHADOW: bool>(
    tri: [Vertex; 3],
    maps: &[Vec<Texture>],
    samples: &mut [Sample],
    fit: &Fit,
) {
    let [a, b, c] = tri;
    let [ay, by, cy] = tri.map(|v| if SHADOW { v.shadow[1] } else { v.position[1] });
    let [ax, bx, cx] = tri.map(|v| if SHADOW { v.shadow[0] } else { v.position[0] });
    let (dx, dy, ex, ey) = (bx - ax, by - ay, cx - ax, cy - ay);
    let det = dx * ey - dy * ex;
    if det.abs() < 1e-8 {
        return;
    }
    let inv = det.recip();
    let pad = if fit.camera.rotate { 0.25 } else { 0. };
    let bounds = |a: f32, b: f32, c: f32| {
        let low = (a.min(b).min(c) - pad).ceil().max(0.) as usize;
        let high = ((a.max(b).max(c) + pad).floor() + 1.).clamp(0., SS as f32) as usize;
        low..high
    };
    let cols = bounds(ax, bx, cx);
    let rows = bounds(ay, by, cy);
    if cols.is_empty() || rows.is_empty() {
        return;
    }
    let texture = if a.texture == 0 || (SHADOW && fit.fitted) {
        None
    } else {
        let levels = &maps[a.texture - 1];
        let (w, h) = (levels[0].width as f32, levels[0].height as f32);
        let (du, dv) = ((b.uv[0] - a.uv[0]) * w, (b.uv[1] - a.uv[1]) * h);
        let (eu, ev) = ((c.uv[0] - a.uv[0]) * w, (c.uv[1] - a.uv[1]) * h);
        let size = |u: f32, v: f32| u * u + v * v;
        let footprint = size(du * ey - eu * dy, dv * ey - ev * dy)
            .max(size(dx * eu - ex * du, dx * ev - ex * dv))
            / (det * det);
        let level = (0.5 + 0.5 * footprint.log2()) as usize;
        let sharp = level.min(levels.len() - 1).saturating_sub(1);
        let lod = (sharp as i32 + fit.camera.mip_bias).clamp(0, levels.len() as i32 - 1);
        Some(&levels[lod as usize])
    };
    for row in rows {
        for col in cols.clone() {
            let sample = &mut samples[row * SS + col];
            if SHADOW && sample.shadow {
                continue;
            }
            let (x, y) = fit.camera.sample(col, row);
            let (px, py) = (x - ax, y - ay);
            let u = (px * ey - py * ex) * inv;
            let v = (py * dx - px * dy) * inv;
            if u < 0. || v < 0. || u + v > 1. {
                continue;
            }
            let mix = |a: f32, b: f32, c: f32| a + (b - a) * u + (c - a) * v;
            let depth = mix(a.position[2], b.position[2], c.position[2]);
            if !SHADOW && depth <= sample.depth {
                continue;
            }
            let texel = texture
                .map(|tex| tex.sample(std::array::from_fn(|k| mix(a.uv[k], b.uv[k], c.uv[k]))))
                .unwrap_or([255.; 4]);
            if texel[3] < 128. {
                continue;
            }
            if SHADOW {
                sample.shadow = true;
                continue;
            }
            sample.depth = depth;
            let normal = std::array::from_fn(|k| mix(a.normal[k], b.normal[k], c.normal[k]));
            let base = std::array::from_fn(|k| texel[k] * mix(a.color[k], b.color[k], c.color[k]));
            sample.rgb = fit.light.shade(normal, base);
        }
    }
}

#[derive(Clone, Copy)]
struct Ledge {
    height: f32,
    depth: f32,
    sin: f32,
    cos: f32,
}

impl Ledge {
    // Intersect a camera ray with the landing. The platform extends away
    // from the actor along local +Z, starting at the marked depth.
    fn clip(self, sample: &mut Sample, x: f32, y: f32, camera: Camera) {
        let Camera { st, ct, .. } = camera;
        let z = self.sin * x + self.cos * (y + ct * self.height) / st;
        if z < self.depth {
            sample.shadow = false;
        } else if self.cos > 0.001 && -ct * y + st * sample.depth < self.height {
            sample.depth = f32::NEG_INFINITY;
        }
    }
}

fn neighbors(i: usize) -> [usize; 4] {
    let c = i % SIDE;
    [
        i.wrapping_sub(SIDE),
        i + SIDE,
        if c == 0 { usize::MAX } else { i - 1 },
        if c == SIDE - 1 { usize::MAX } else { i + 1 },
    ]
}

fn block(i: usize) -> [usize; 4] {
    let j = (i / SIDE) * 2 * SS + (i % SIDE) * 2;
    [j, j + 1, j + SS, j + SS + 1]
}

fn front_depth(samples: &[Sample], i: usize) -> f32 {
    // The projected depth uses the same doubled scale as the raster grid.
    block(i)
        .into_iter()
        .map(|j| samples[j].depth)
        .fold(f32::NEG_INFINITY, f32::max)
        * 0.5
}

fn resolve(samples: &[Sample], contour: bool, fit: &Fit) -> Vec<Pixel> {
    let mut pixels = vec![[0; 4]; SIDE * SIDE];
    for (i, p) in pixels.iter_mut().enumerate() {
        let mut sum = [0.; 3];
        let mut n = 0;
        let mut shadow = 0;
        for j in block(i) {
            let s = samples[j];
            shadow += s.shadow as usize;
            if s.depth.is_finite() {
                n += 1;
                for k in 0..3 {
                    sum[k] += s.rgb[k];
                }
            }
        }
        if n >= fit.camera.coverage {
            for k in 0..3 {
                p[k] = (sum[k] / n as f32).round() as u8;
            }
            p[3] = 255;
        } else if shadow >= fit.shadow.coverage || (contour && n != 0) {
            p[3] = 95;
        }
    }
    // Keep shadow and transparent pixels out of the color pass.
    let mut result = pixels.clone();
    for (i, p) in pixels.iter().enumerate() {
        if p[3] == 95 && !contour && fit.shadow.dilation != 0 {
            for (direction, j) in neighbors(i).into_iter().enumerate() {
                let bit = if direction < 2 { 2 } else { 1 };
                if fit.shadow.dilation & bit != 0
                    && let Some(pixel) = result.get_mut(j)
                    && pixel[3] == 0
                {
                    pixel[3] = 95;
                }
            }
        }
        if p[3] != 255 {
            continue;
        }
        let mut n = 0;
        let mut sum = [0i32; 3];
        for j in neighbors(i) {
            if let Some(q) = pixels.get(j)
                && q[3] == 255
            {
                n += 1;
                for k in 0..3 {
                    sum[k] += q[k] as i32;
                }
            }
        }
        for k in 0..3 {
            result[i][k] = fit.color(k, p[k], n as i32 * p[k] as i32 - sum[k], n);
        }
    }
    if let Some(coeff) = &fit.rim {
        // The contour response measures the fully graded interior. Use
        // the first buffer as the destination to avoid scan-order bias.
        pixels.copy_from_slice(&result);
        for (i, p) in result.iter().enumerate() {
            if p[3] != 255 {
                continue;
            }
            let adjacent = neighbors(i).map(|j| result.get(j).filter(|q| q[3] == 255));
            let valid = adjacent.map(|q| u8::from(q.is_some()) as f32);
            let n = valid.iter().sum::<f32>();
            if n == 4. {
                continue;
            }
            let dy = valid[1] - valid[0];
            let dx = valid[3] - valid[2];
            for k in 0..3 {
                let gradient = adjacent
                    .iter()
                    .flatten()
                    .map(|q| q[k] as f32 - p[k] as f32)
                    .sum::<f32>()
                    / n.max(1.);
                pixels[i][k] = rim_color(&coeff[k], k, p[k], gradient, n, dy, dx);
            }
        }
        return pixels;
    }
    result
}

#[derive(Default)]
struct Model {
    vertices: Vec<[f32; 20]>,
    triangles: Vec<[u32; 3]>,
    matrices: Vec<[f32; 16]>,
    textures: Vec<Vec<Texture>>,
    fit: Fit,
    output: Vec<Pixel>,
    depth: Vec<f32>,
}
thread_local! { static MODEL: RefCell<Model>=RefCell::default(); }

// JS fills these typed buffers after allocation. No growth while a view is in use.
#[unsafe(no_mangle)]
pub extern "C" fn init(vertices: usize, faces: usize, joints: usize) {
    MODEL.with_borrow_mut(|m| {
        *m = Model {
            vertices: vec![[0.; 20]; vertices],
            triangles: vec![[0; 3]; faces],
            matrices: vec![[0.; 16]; joints],
            ..Model::default()
        }
    });
}
#[unsafe(no_mangle)]
pub extern "C" fn vertices() -> *mut [f32; 20] {
    MODEL.with_borrow_mut(|m| m.vertices.as_mut_ptr())
}
#[unsafe(no_mangle)]
pub extern "C" fn triangles() -> *mut [u32; 3] {
    MODEL.with_borrow_mut(|m| m.triangles.as_mut_ptr())
}
#[unsafe(no_mangle)]
pub extern "C" fn matrices() -> *mut [f32; 16] {
    MODEL.with_borrow_mut(|m| m.matrices.as_mut_ptr())
}
/// Request per-pixel foreground depth for paired sprites until the next init.
#[unsafe(no_mangle)]
pub extern "C" fn depth() -> *const f32 {
    MODEL.with_borrow_mut(|m| {
        m.depth.resize(SIDE * SIDE, f32::NEG_INFINITY);
        m.depth.as_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn texture(width: usize, height: usize) -> *mut Pixel {
    MODEL.with_borrow_mut(|m| {
        let mut t = Texture {
            width,
            height,
            pixels: vec![[0; 4]; width * height],
        };
        let ptr = t.pixels.as_mut_ptr();
        m.textures.push(vec![t]);
        ptr
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn mipmaps() {
    MODEL.with_borrow_mut(|m| {
        for levels in &mut m.textures {
            loop {
                let last = levels.last().unwrap();
                if last.width == 1 && last.height == 1 {
                    break;
                }
                levels.push(last.half());
            }
        }
    });
}
#[unsafe(no_mangle)]
pub extern "C" fn camera(pitch: f32, x: f32, y: f32, rotated: u32, bias: i32, coverage: usize) {
    MODEL.with_borrow_mut(|m| {
        m.fit.camera = Camera::new(pitch, x, y, rotated != 0, bias, coverage);
        m.fit.fitted = true;
    });
}
#[unsafe(no_mangle)]
pub extern "C" fn lighting(
    azimuth: f32,
    elevation: f32,
    fill: f32,
    edge: f32,
    calibrated: u32,
    r: f32,
    g: f32,
    b: f32,
) {
    MODEL.with_borrow_mut(|m| {
        let gain = (calibrated != 0).then_some([r, g, b]);
        m.fit.light = Light::new(m.fit.camera, azimuth, elevation, fill, edge, gain);
    });
}
#[unsafe(no_mangle)]
pub extern "C" fn shadow(
    dx: f32,
    dz: f32,
    dilation: u32,
    width: f32,
    depth: f32,
    offset: f32,
    coverage: usize,
) {
    MODEL.with_borrow_mut(|m| {
        m.fit.shadow = Shadow {
            dx,
            dz,
            dilation,
            width,
            depth,
            offset,
            coverage,
        };
    });
}
#[unsafe(no_mangle)]
pub extern "C" fn color_table() -> *mut [u8; 3] {
    MODEL.with_borrow_mut(|m| m.fit.table.insert(Box::new([[0; 3]; 256])).as_mut_ptr())
}
#[unsafe(no_mangle)]
pub extern "C" fn contour() -> *mut [f32; 6] {
    MODEL.with_borrow_mut(|m| m.fit.rim.insert([[0.; 6]; 3]).as_mut_ptr())
}
#[unsafe(no_mangle)]
pub extern "C" fn render(
    direction: i32,
    scale: f32,
    x: f32,
    y: f32,
    z: f32,
    surface: u32,
    floor_y: f32,
    floor_z: f32,
) -> *const Pixel {
    MODEL.with_borrow_mut(|m| {
        let angle = ((8 - direction) as f64 * std::f64::consts::PI / 8.).sin_cos();
        let projected: Vec<_> = m
            .vertices
            .iter()
            .map(|v| {
                project(
                    v,
                    &m.matrices,
                    (angle.0 as f32, angle.1 as f32),
                    scale * 2.,
                    [x, y, z],
                    &m.fit,
                )
            })
            .collect();
        let mut samples = vec![
            Sample {
                depth: f32::NEG_INFINITY,
                rgb: [0.; 3],
                shadow: false
            };
            SS * SS
        ];
        for face in &m.triangles {
            let tri = face.map(|i| projected[i as usize]);
            raster::<false>(tri, &m.textures, &mut samples, &m.fit);
            if surface != 1 {
                raster::<true>(tri, &m.textures, &mut samples, &m.fit);
            }
        }
        if surface == 2 {
            let edge = Ledge {
                height: floor_y * 2. * scale,
                depth: floor_z * 2. * scale,
                sin: angle.0 as f32,
                cos: angle.1 as f32,
            };
            for (i, sample) in samples.iter_mut().enumerate() {
                if sample.shadow || sample.depth.is_finite() {
                    let camera = m.fit.camera;
                    let (u, v) = camera.sample(i % SS, i / SS);
                    edge.clip(sample, u - MID - camera.sx, v - MID - camera.sy, camera);
                }
            }
        }
        m.output = resolve(&samples, surface != 0, &m.fit);
        for (i, z) in m.depth.iter_mut().enumerate() {
            *z = if m.output[i][3] == 255 {
                front_depth(&samples, i)
            } else {
                f32::NEG_INFINITY
            };
        }
        m.output.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paired_depth_uses_the_nearest_sample_in_native_pixels() {
        let empty = Sample {
            depth: f32::NEG_INFINITY,
            rgb: [0.; 3],
            shadow: true,
        };
        let mut s = vec![empty; SS * 4];
        let i = SIDE + 4;
        assert_eq!(front_depth(&s, i), f32::NEG_INFINITY);
        s[2 * SS + 8].depth = -8.;
        s[2 * SS + 9].depth = 4.;
        s[3 * SS + 9].depth = 7.;
        s[3 * SS + 10].depth = 91.;
        assert_eq!(front_depth(&s, i), 3.5);
        assert_eq!(front_depth(&s, i + 1), 45.5);
    }

    #[test]
    fn facing_and_shadow_follow_ground_plane() {
        let mut v = [0.; 20];
        v[0] = 1.;
        v[1] = 2.;
        v[16] = 1.;
        let mut m = [0.; 16];
        for i in [0, 5, 10, 15] {
            m[i] = 1.;
        }
        let fit = Fit::default();
        let front = project(&v, &[m], (0., 1.), 10., [0.; 3], &fit);
        assert_eq!(front.position[0], MID + 10.);
        assert!((front.shadow[1] - MID - 0.544639 * 1.3).abs() < 0.0001);
        let side = project(&v, &[m], (1., 0.), 10., [0.; 3], &fit);
        assert_eq!(side.position[0], MID);
        assert!(side.shadow[1] < MID);
    }

    #[test]
    fn two_samples_make_an_opaque_edge_or_shadow() {
        let mut samples = vec![
            Sample {
                depth: f32::NEG_INFINITY,
                rgb: [100.; 3],
                shadow: false
            };
            SS * SS
        ];
        samples[0].shadow = true;
        samples[2].shadow = true;
        samples[3].shadow = true;
        samples[4].depth = 0.;
        samples[5].depth = 0.;
        let fit = Fit::default();
        let pixels = resolve(&samples, false, &fit);
        assert_eq!(pixels[0], [0; 4]);
        assert_eq!(pixels[1], [0, 0, 0, 95]);
        assert_eq!(pixels[2], [81, 81, 81, 255]);
        samples[0].depth = 1.;
        assert_eq!(resolve(&samples, false, &fit)[0], [0; 4]);
        assert_eq!(resolve(&samples, true, &fit)[0], [0, 0, 0, 95]);
    }

    #[test]
    fn the_ledge_clips_from_above_and_keeps_the_foot_visible_from_behind() {
        let leg = Sample {
            depth: -2.,
            shadow: true,
            rgb: [100.; 3],
        };
        let edge = Ledge {
            height: 0.,
            depth: 0.,
            sin: 0.,
            cos: 1.,
        };
        let mut front = leg;
        edge.clip(&mut front, 0., 4., Camera::default());
        assert!(!front.depth.is_finite());
        assert!(front.shadow);
        let mut rear = leg;
        Ledge { cos: -1., ..edge }.clip(&mut rear, 0., 4., Camera::default());
        assert_eq!(rear.depth, leg.depth);
        assert!(!rear.shadow);
        let mut above = Sample { depth: 20., ..leg };
        edge.clip(&mut above, 0., 4., Camera::default());
        assert_eq!(above.depth, 20.);
        let mut side = leg;
        Ledge {
            sin: 1.,
            cos: 0.,
            ..edge
        }
        .clip(&mut side, 2., 4., Camera::default());
        assert_eq!(side.depth, leg.depth);
        assert!(side.shadow);
    }

    #[test]
    fn coverage_and_dilation_use_separate_planes() {
        let mut samples = vec![
            Sample {
                depth: f32::NEG_INFINITY,
                rgb: [100.; 3],
                shadow: false
            };
            SS * SS
        ];
        let j = 4 * SS + 4;
        samples[j].shadow = true;
        samples[j + 2].depth = 1.;
        let mut profile = Fit::default();
        profile.camera.coverage = 1;
        profile.shadow.coverage = 1;
        profile.shadow.dilation = 1;
        let out = resolve(&samples, false, &profile);
        let i = 2 * SIDE + 2;
        assert_eq!(out[i - 1][3], 95);
        assert_eq!(out[i][3], 95);
        assert_eq!(out[i + 1][3], 255);
        assert_eq!(out[i - 2][3], 0);
        assert_eq!(out[i - SIDE][3], 0);
        assert_eq!(resolve(&samples, true, &profile)[i - 1][3], 0);
    }

    #[test]
    fn fitted_color_uses_the_bank_table_before_the_contour_response() {
        let mut fit = Fit {
            fitted: true,
            ..Fit::default()
        };
        assert_eq!(fit.color(2, 60, 0, 4), 60);
        let mut table = Box::new([[0; 3]; 256]);
        table[60] = [230, 130, 206];
        fit.table = Some(table);
        assert_eq!(fit.color(1, 60, 0, 4), 130);
        assert_eq!(rim_color(&[0.; 6], 0, 0, 0., 0., 0., 0.), 8);
        assert_eq!(rim_color(&[0.; 6], 1, 130, 0., 0., 0., 0.), 130);
        assert_eq!(rim_color(&[0.; 6], 2, 206, 0., 0., 0., 0.), 206);
        let mut weights = [0.; 6];
        weights[5] = 0.5;
        assert!(rim_color(&weights, 1, 100, 0., 3., 0., 1.) > 100);
        assert!(rim_color(&weights, 1, 100, 0., 3., 0., -1.) < 100);
    }

    #[test]
    fn the_rotated_grid_is_centered_on_the_same_native_pixel() {
        let cam = Camera::new(33.75, 0., 0., true, 1, 2);
        let mut total = (0., 0.);
        for i in 0..4 {
            let (x, y) = cam.sample(i % 2, i / 2);
            total.0 += x;
            total.1 += y;
        }
        assert_eq!(total, (2., 2.));
        assert_eq!(cam.sample(0, 0), (0.25, -0.25));
        assert_eq!(cam.sample(1, 1), (0.75, 1.25));
    }

    #[test]
    fn texture_sampling_wraps_at_the_seam() {
        let tex = Texture {
            width: 2,
            height: 1,
            pixels: vec![[255; 4], [0; 4]],
        };
        assert_eq!(tex.sample([0., 0.]), [127.5; 4]);
        assert_eq!(tex.sample([1.25, 1.]), [255.; 4]);
        assert_eq!(tex.half().pixels, vec![[128; 4]]);
    }
}

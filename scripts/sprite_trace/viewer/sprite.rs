//! Live single-facing counterpart of the campaign sprite baker.
//! The caller writes geometry once, then updates only column-major joint matrices.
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
    shadow_y: f32,
}

fn project(
    v: &[f32; 20],
    matrices: &[[f32; 16]],
    (s, c): (f32, f32),
    scale: f32,
    center: V3,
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
    // The game camera looks down 33 degrees. The shadow lands on the ground plane.
    Vertex {
        position: [MID + x, MID - CT * y + ST * z, ST * y + CT * z],
        normal: rotate(3),
        uv: [v[6], v[7]],
        color: [v[8], v[9], v[10]],
        texture: v[11] as usize,
        shadow_y: MID + ST * (z + 0.065 * y),
    }
}

fn shade([x, y, z]: V3, base: V3) -> V3 {
    let len = (x * x + y * y + z * z + 1e-20).sqrt();
    let (x, y, z) = (x / len, y / len, z / len);
    let key = (-0.46 * x + 0.79 * y + 0.40 * z).max(0.);
    let spec = (-0.26 * x + 0.72 * y + 0.64 * z).max(0.).powi(16);
    let rim = (1. - z.abs()).powi(2) * (x + 0.4 * y - 0.6 * z).max(0.) * 45.505 * 0.42 + 44. * spec;
    let light = [
        0.31 + 0.1 * y + 1.12 * key,
        0.29 + 0.1 * y + 1.05 * key,
        0.28 + 0.1 * y + 0.9 * key,
    ];
    std::array::from_fn(|k| (base[k] * light[k] + rim).min(255.))
}

#[derive(Clone, Copy)]
struct Sample {
    depth: f32,
    rgb: V3,
    shadow: bool,
}

fn raster<const SHADOW: bool>(tri: [Vertex; 3], maps: &[Vec<Texture>], samples: &mut [Sample]) {
    let [a, b, c] = tri;
    let [ay, by, cy] = tri.map(|v| if SHADOW { v.shadow_y } else { v.position[1] });
    let [ax, bx, cx] = tri.map(|v| v.position[0]);
    let (dx, dy, ex, ey) = (bx - ax, by - ay, cx - ax, cy - ay);
    let det = dx * ey - dy * ex;
    if det.abs() < 1e-8 {
        return;
    }
    let inv = det.recip();
    let bounds = |a: f32, b: f32, c: f32| {
        let low = a.min(b).min(c).ceil().max(0.) as usize;
        let high = (a.max(b).max(c).floor() + 1.).clamp(0., SS as f32) as usize;
        low..high
    };
    let cols = bounds(ax, bx, cx);
    let rows = bounds(ay, by, cy);
    if cols.is_empty() || rows.is_empty() {
        return;
    }
    let texture = if a.texture == 0 {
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
        Some(&levels[level.min(levels.len() - 1).saturating_sub(1)])
    };
    for row in rows {
        for col in cols.clone() {
            let sample = &mut samples[row * SS + col];
            if SHADOW && sample.shadow {
                continue;
            }
            let (px, py) = (col as f32 - ax, row as f32 - ay);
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
            sample.rgb = shade(normal, base);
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
    fn clip(self, sample: &mut Sample, x: f32, y: f32) {
        let z = self.sin * x + self.cos * (y + CT * self.height) / ST;
        if z < self.depth {
            sample.shadow = false;
        } else if self.cos > 0.001 && -CT * y + ST * sample.depth < self.height {
            sample.depth = f32::NEG_INFINITY;
        }
    }
}

fn resolve(samples: &[Sample], contour: bool) -> Vec<Pixel> {
    let mut pixels = vec![[0; 4]; SIDE * SIDE];
    for (i, p) in pixels.iter_mut().enumerate() {
        let j = (i / SIDE) * 2 * SS + (i % SIDE) * 2;
        let mut sum = [0.; 3];
        let mut n = 0;
        let mut shadow = 0;
        for offset in [0, 1, SS, SS + 1] {
            let s = samples[j + offset];
            shadow += s.shadow as usize;
            if s.depth.is_finite() {
                n += 1;
                for k in 0..3 {
                    sum[k] += s.rgb[k];
                }
            }
        }
        if n >= 2 {
            for k in 0..3 {
                p[k] = (sum[k] / n as f32).round() as u8;
            }
            p[3] = 255;
        } else if shadow >= 2 || (contour && n != 0) {
            p[3] = 95;
        }
    }
    // Sharpen opaque neighbors, darken exposed edges, then lift midtones.
    let mut result = pixels.clone();
    for (i, p) in pixels.iter().enumerate() {
        if p[3] != 255 {
            continue;
        }
        let mut n = 0;
        let mut sum = [0i32; 3];
        for j in [i.wrapping_sub(SIDE), i + SIDE, i.wrapping_sub(1), i + 1] {
            if let Some(q) = pixels.get(j)
                && q[3] == 255
                && (i % SIDE).abs_diff(j % SIDE) <= 1
            {
                n += 1;
                for k in 0..3 {
                    sum[k] += q[k] as i32;
                }
            }
        }
        let edge = match n {
            4 => 1.,
            3 => 0.78,
            _ => 0.64,
        };
        for k in 0..3 {
            let high = ((n * p[k] as i32 - sum[k]) as f32 * 0.21).clamp(-40., 40.);
            let val = ((p[k] as f32 + high) * edge)
                .round()
                .clamp(if k == 0 { 1. } else { 0. }, 255.);
            let lifted = (val + 0.36 * val * (1. - val / 255.)).round();
            result[i][k] = if k == 1 && val == 251. {
                251
            } else if k == 1 && lifted == 251. {
                250
            } else if val < 255. {
                lifted.min(254.) as u8
            } else {
                255
            };
        }
    }
    result
}

#[derive(Default)]
struct Model {
    vertices: Vec<[f32; 20]>,
    triangles: Vec<[u32; 3]>,
    matrices: Vec<[f32; 16]>,
    textures: Vec<Vec<Texture>>,
    output: Vec<Pixel>,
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
            raster::<false>(tri, &m.textures, &mut samples);
            if surface != 1 {
                raster::<true>(tri, &m.textures, &mut samples);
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
                    edge.clip(sample, (i % SS) as f32 - MID, (i / SS) as f32 - MID);
                }
            }
        }
        m.output = resolve(&samples, surface != 0);
        m.output.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;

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
        let front = project(&v, &[m], (0., 1.), 10., [0.; 3]);
        assert_eq!(front.position[0], MID + 10.);
        assert!((front.shadow_y - MID - 0.544639 * 1.3).abs() < 0.0001);
        let side = project(&v, &[m], (1., 0.), 10., [0.; 3]);
        assert_eq!(side.position[0], MID);
        assert!(side.shadow_y < MID);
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
        let pixels = resolve(&samples, false);
        assert_eq!(pixels[0], [0; 4]);
        assert_eq!(pixels[1], [0, 0, 0, 95]);
        assert_eq!(pixels[2], [81, 81, 81, 255]);
        samples[0].depth = 1.;
        assert_eq!(resolve(&samples, false)[0], [0; 4]);
        assert_eq!(resolve(&samples, true)[0], [0, 0, 0, 95]);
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
        edge.clip(&mut front, 0., 4.);
        assert!(!front.depth.is_finite());
        assert!(front.shadow);
        let mut rear = leg;
        Ledge { cos: -1., ..edge }.clip(&mut rear, 0., 4.);
        assert_eq!(rear.depth, leg.depth);
        assert!(!rear.shadow);
        let mut above = Sample { depth: 20., ..leg };
        edge.clip(&mut above, 0., 4.);
        assert_eq!(above.depth, 20.);
        let mut side = leg;
        Ledge {
            sin: 1.,
            cos: 0.,
            ..edge
        }
        .clip(&mut side, 2., 4.);
        assert_eq!(side.depth, leg.depth);
        assert!(side.shadow);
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

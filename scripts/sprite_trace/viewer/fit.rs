//! Per-uniform settings shared by all poses and facings.

use super::{CT, ST, V3};

#[derive(Clone, Copy)]
pub struct Camera {
    pub st: f32,
    pub ct: f32,
    pub sx: f32,
    pub sy: f32,
    pub rotate: bool,
    pub mip_bias: i32,
    pub coverage: usize,
}

impl Default for Camera {
    fn default() -> Self {
        Self {
            st: ST,
            ct: CT,
            sx: 0.,
            sy: 0.,
            rotate: false,
            mip_bias: 0,
            coverage: 2,
        }
    }
}

impl Camera {
    pub fn new(pitch: f32, x: f32, y: f32, rotate: bool, mip_bias: i32, coverage: usize) -> Self {
        let (st, ct) = if pitch == 33. {
            (ST, CT)
        } else {
            let (s, c) = (pitch as f64).to_radians().sin_cos();
            (s as f32, c as f32)
        };
        Self {
            st,
            ct,
            sx: x * 2.,
            sy: y * 2.,
            rotate,
            mip_bias,
            coverage,
        }
    }

    pub fn sample(&self, x: usize, y: usize) -> (f32, f32) {
        let (mut u, mut v) = (x as f32, y as f32);
        if self.rotate {
            u += if y & 1 == 1 { -0.25 } else { 0.25 };
            v += if x & 1 == 1 { 0.25 } else { -0.25 };
        }
        (u, v)
    }
}

pub struct Light {
    key: V3,
    half: V3,
    fill: f32,
    pub edge: f32,
    pub gain: Option<V3>,
}

impl Default for Light {
    fn default() -> Self {
        Self {
            key: [-0.46, 0.79, 0.40],
            half: [-0.26, 0.72, 0.64],
            fill: 0.,
            edge: 0.,
            gain: None,
        }
    }
}

impl Light {
    pub fn new(
        camera: Camera,
        azimuth: f32,
        elevation: f32,
        fill: f32,
        edge: f32,
        gain: Option<V3>,
    ) -> Self {
        let mut light = Self {
            fill,
            edge,
            gain,
            ..Self::default()
        };
        if elevation > 0. {
            let (s, c) = (azimuth as f64).to_radians().sin_cos();
            let (v, h) = (elevation as f64).to_radians().sin_cos();
            light.key = [(s * h) as f32, v as f32, (c * h) as f32];
            let [x, y, z] = light.key;
            let half = [x, y + camera.st, z + camera.ct];
            let norm = (half[0] * half[0] + half[1] * half[1] + half[2] * half[2]).sqrt();
            light.half = half.map(|a| a / norm);
        }
        light
    }

    pub fn shade(&self, [x, y, z]: V3, base: V3) -> V3 {
        let len = (x * x + y * y + z * z + 1e-20).sqrt();
        let (x, y, z) = (x / len, y / len, z / len);
        let dot = |[a, b, c]: V3| (a * x + b * y + c * z).max(0.);
        let key = dot(self.key);
        let spec = dot(self.half).powi(16);
        let rim = ((1. - z.abs()).powi(2) * (x + 0.4 * y - 0.6 * z).max(0.) * 45.505 * 0.42
            + 44. * spec)
            * (1. - self.fill);
        let light = if self.gain.is_some() {
            [
                0.27 + 0.1 * y + 1.21 * key,
                0.255 + 0.1 * y + 1.14 * key,
                0.235 + 0.1 * y + key,
            ]
        } else {
            [
                0.31 + 0.1 * y + 1.12 * key,
                0.29 + 0.1 * y + 1.05 * key,
                0.28 + 0.1 * y + 0.9 * key,
            ]
        };
        let gain = self.gain.unwrap_or([1.; 3]);
        std::array::from_fn(|k| {
            let diffuse = light[k] + self.fill * ([0.84, 0.8, 0.73][k] - light[k]);
            (base[k] * gain[k] * diffuse + rim).min(255.)
        })
    }
}

pub struct Shadow {
    pub dx: f32,
    pub dz: f32,
    pub dilation: u32,
    pub width: f32,
    pub depth: f32,
    pub offset: f32,
    pub coverage: usize,
}

impl Default for Shadow {
    fn default() -> Self {
        Self {
            dx: 0.,
            dz: 0.065,
            dilation: 0,
            width: 0.,
            depth: 0.,
            offset: 0.,
            coverage: 2,
        }
    }
}

#[derive(Default)]
pub struct Fit {
    pub camera: Camera,
    pub light: Light,
    pub shadow: Shadow,
    pub table: Option<Box<[[u8; 3]; 256]>>,
    pub rim: Option<[[f32; 6]; 3]>,
    pub fitted: bool,
}

impl Fit {
    pub fn color(&self, k: usize, p: u8, detail: i32, neighbors: usize) -> u8 {
        let (strength, edge, thin) = if self.light.gain.is_some() {
            (0.075, 0.88, 0.76)
        } else {
            (0.21, 0.78, 0.64)
        };
        let edge = match neighbors {
            4 => 1.,
            3 => edge,
            _ => thin,
        };
        let edge = edge + self.light.edge * (1. - edge);
        let high = (detail as f32 * strength).clamp(-40., 40.);
        let val = ((p as f32 + high) * edge)
            .round()
            .clamp(if k == 0 { 1. } else { 0. }, 255.);
        if self.fitted {
            return self
                .table
                .as_ref()
                .map_or(val as u8, |table| table[val as usize][k]);
        }
        let lifted = (val + 0.36 * val * (1. - val / 255.)).round();
        if k == 1 && val == 251. {
            251
        } else if k == 1 && lifted == 251. {
            250
        } else if val < 255. {
            lifted.min(254.) as u8
        } else {
            255
        }
    }
}

// Quantize the corrected contour to the expanded RGB565 palette.
pub fn rim_color(coeff: &[f32; 6], k: usize, p: u8, gradient: f32, n: f32, dy: f32, dx: f32) -> u8 {
    let source = p as f32;
    let inputs = [
        80.,
        source - 80.,
        gradient,
        64. * (n - 2.),
        64. * dy,
        64. * dx,
    ];
    let delta = coeff.iter().zip(inputs).map(|(a, b)| *a * b).sum::<f32>();
    let value = (source + delta.clamp(-48., 48.)).clamp(0., 255.);
    let shift = if k == 1 { 2 } else { 3 };
    let code = (value * (255 >> shift) as f32 / 255.).round_ties_even() as u8;
    let color = (code << shift) | (code >> (8 - 2 * shift));
    if k == 0 { color.max(8) } else { color }
}

use super::GpuContext;
use glam::{Mat4, Vec3};
use std::{
    fs::File,
    io::{BufReader, Read},
    path::{Path, PathBuf},
};
use wgpu::{
    util::{BufferInitDescriptor, DeviceExt, TextureDataOrder},
    *,
};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

use std::collections::HashMap;

pub(super) struct Actor {
    pub bank: String,
    pub action: u32,
    pub frame: usize,
    pub fraction: f32,
    pub transform: Mat4,
}

struct Rig {
    mesh: Mesh,
    bones: usize,
    clips: HashMap<u32, Vec<f32>>,
}
impl Rig {
    fn load(
        gpu: &GpuContext,
        path: &Path,
        material: &BindGroupLayout,
        linear: &Sampler,
        materials: &mut Vec<BindGroup>,
    ) -> Result<Self> {
        let mut f = BufReader::new(File::open(path.with_extension("bin"))?);
        let n = number(&mut f)? as usize;
        let count = number(&mut f)?;
        let bones = number(&mut f)? as usize;
        let actions = number(&mut f)?;
        if !(1..=1_000_000).contains(&n)
            || !(3..=6_000_000).contains(&count)
            || !(1..=256).contains(&bones)
            || !(1..=512).contains(&actions)
        {
            return Err("invalid cast bank".into());
        }
        let d = &gpu.device;
        let mut read = |len, usage| -> Result<Buffer> {
            let mut data = vec![0u8; len];
            f.read_exact(&mut data)?;
            Ok(buffer(d, usage, &data))
        };
        let vertices = read(n * 36, BufferUsages::VERTEX)?;
        let indices = read(count as usize * 4, BufferUsages::INDEX)?;
        let skin = read(n * 32, BufferUsages::STORAGE)?;
        let mut clips = HashMap::new();
        for _ in 0..actions {
            let action = number(&mut f)?;
            let frames = number(&mut f)? as usize;
            if !(1..=2048).contains(&frames) {
                return Err("invalid pose count".into());
            }
            let mut data = vec![0f32; frames * bones * 16];
            f.read_exact(bytemuck::cast_slice_mut(&mut data))?;
            if clips.insert(action, data).is_some() {
                return Err("duplicate cast action".into());
            }
        }
        let view = atlas(gpu, &path.with_extension("png"))?;
        let texture = materials.len();
        materials.push(group(
            d,
            material,
            &[
                BindingResource::TextureView(&view),
                BindingResource::Sampler(linear),
                skin.as_entire_binding(),
            ],
        ));
        let mesh = Mesh {
            vertices,
            indices,
            count,
            texture,
            min: Vec3::ZERO,
            max: Vec3::ZERO,
            triangles: vec![],
            obscures_hero: false,
        };
        Ok(Self { mesh, bones, clips })
    }
    fn append_pose(&self, actor: &Actor, matrices: &mut Vec<f32>) -> Result<()> {
        let clip = self
            .clips
            .get(&actor.action)
            .ok_or_else(|| format!("{} has no action {}", actor.bank, actor.action))?;
        let width = self.bones * 16;
        let last = clip.len() / width - 1;
        let start = actor.frame.min(last) * width;
        let end = (actor.frame + 1).min(last) * width;
        for i in 0..width {
            let a = clip[start + i];
            matrices.push(a + (clip[end + i] - a) * actor.fraction);
        }
        Ok(())
    }
}

struct Mesh {
    vertices: Buffer,
    indices: Buffer,
    count: u32,
    texture: usize,
    min: Vec3,
    max: Vec3,
    triangles: Vec<[Vec3; 3]>,
    obscures_hero: bool,
}
fn number(f: &mut impl Read) -> Result<u32> {
    let mut bytes = [0; 4];
    f.read_exact(&mut bytes)?;
    Ok(u32::from_le_bytes(bytes))
}
fn buffer(d: &Device, usage: BufferUsages, contents: &[u8]) -> Buffer {
    d.create_buffer_init(&BufferInitDescriptor {
        label: None,
        usage,
        contents,
    })
}
fn meshes(d: &Device, path: &Path) -> Result<Vec<Mesh>> {
    let mut f = BufReader::new(File::open(path)?);
    let count = number(&mut f)?;
    if !(1..=4096).contains(&count) {
        return Err("invalid mesh count".into());
    }
    let mut result = Vec::new();
    for _ in 0..count {
        let n = number(&mut f)? as usize;
        let m = number(&mut f)?;
        let texture = number(&mut f)? as usize;
        if !(1..=3_000_000).contains(&n)
            || !(3..=12_000_000).contains(&m)
            || m % 3 != 0
            || texture > 63
        {
            return Err("invalid batch".into());
        }
        let mut data = vec![0f32; n * 9];
        let mut min = Vec3::splat(f32::INFINITY);
        let mut max = -min;
        {
            f.read_exact(bytemuck::cast_slice_mut(&mut data[..n * 8]))?;
            for i in (0..n).rev() {
                data.copy_within(i * 8..i * 8 + 8, i * 9);
                data[i * 9 + 8] = -1.;
                let p = Vec3::from_slice(&data[i * 9..]);
                min = min.min(p);
                max = max.max(p);
            }
        }
        let mut indices = vec![0u32; m as usize];
        f.read_exact(bytemuck::cast_slice_mut(&mut indices))?;
        if indices.iter().any(|&i| i as usize >= n) {
            return Err("invalid vertex index".into());
        }
        let mut triangles = Vec::new();
        {
            let at = |i: u32| Vec3::from_slice(&data[i as usize * 9..]);
            triangles.extend(
                indices
                    .chunks_exact(3)
                    .map(|t| [at(t[0]), at(t[1]), at(t[2])]),
            );
        }
        result.push(Mesh {
            vertices: buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&data)),
            indices: buffer(d, BufferUsages::INDEX, bytemuck::cast_slice(&indices)),
            count: m,
            texture,
            min,
            max,
            triangles,
            obscures_hero: false,
        });
    }
    Ok(result)
}
// Both the painted atlases and the compositor's frame textures use sRGB.
// Sampling decodes to linear light and the render target encodes once.
const COLOR: TextureFormat = TextureFormat::Rgba8UnormSrgb;
const DEPTH: TextureFormat = TextureFormat::Depth32Float;
fn desc(size: [u32; 2], format: TextureFormat) -> TextureDescriptor<'static> {
    TextureDescriptor {
        label: None,
        size: Extent3d {
            width: size[0],
            height: size[1],
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: 1,
        dimension: TextureDimension::D2,
        format,
        usage: TextureUsages::TEXTURE_BINDING | TextureUsages::RENDER_ATTACHMENT,
        view_formats: &[],
    }
}
fn target(d: &Device, size: [u32; 2], format: TextureFormat) -> TextureView {
    d.create_texture(&desc(size, format))
        .create_view(&Default::default())
}
fn atlas(gpu: &GpuContext, path: &Path) -> Result<TextureView> {
    let mut reader = png::Decoder::new(BufReader::new(File::open(path)?)).read_info()?;
    let size = reader
        .output_buffer_size()
        .filter(|&n| n <= 4096 * 4096 * 4)
        .ok_or("atlas too large")?;
    let mut data = vec![0; size];
    let info = reader.next_frame(&mut data)?;
    if info.color_type != png::ColorType::Rgba
        || info.bit_depth != png::BitDepth::Eight
        || info.width > 4096
        || info.height > 4096
    {
        return Err("expected RGBA8 atlas".into());
    }
    let mut texture = desc([info.width, info.height], COLOR);
    texture.usage = TextureUsages::TEXTURE_BINDING;
    Ok(gpu
        .device
        .create_texture_with_data(&gpu.queue, &texture, TextureDataOrder::LayerMajor, &data)
        .create_view(&Default::default()))
}
pub(super) struct Scene {
    world: Vec<Mesh>,
    rigs: HashMap<String, Rig>,
    dir: PathBuf,
    material: BindGroupLayout,
    linear: Sampler,
    pipeline: RenderPipeline,
    shadows: RenderPipeline,
    sky: RenderPipeline,
    camera: Buffer,
    uniform: BindGroupLayout,
    materials: Vec<BindGroup>,
    light: BindGroup,
    shadow: TextureView,
    targets: Option<([u32; 2], TextureView, TextureView)>,
}
fn layout(device: &Device, types: &[BindingType]) -> BindGroupLayout {
    device.create_bind_group_layout(&BindGroupLayoutDescriptor {
        label: None,
        entries: &types
            .iter()
            .enumerate()
            .map(|(i, ty)| BindGroupLayoutEntry {
                binding: i as u32,
                visibility: ShaderStages::VERTEX_FRAGMENT,
                ty: *ty,
                count: None,
            })
            .collect::<Vec<_>>(),
    })
}
fn group(device: &Device, layout: &BindGroupLayout, resources: &[BindingResource]) -> BindGroup {
    device.create_bind_group(&BindGroupDescriptor {
        label: None,
        layout,
        entries: &resources
            .iter()
            .enumerate()
            .map(|(i, r)| BindGroupEntry {
                binding: i as u32,
                resource: r.clone(),
            })
            .collect::<Vec<_>>(),
    })
}
fn map_file(root: &Path, map: &str) -> Option<PathBuf> {
    // Mission headers can come from external mods. Only look up a single
    // local map identifier, never a path supplied by a mission.
    if map.is_empty()
        || !map
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-' | b' '))
    {
        return None;
    }
    let path = root.join("maps").join(map).join("world.bin");
    if path.is_file() {
        return Some(path);
    }
    let legacy = root.join("lincoln.bin");
    (map == "lincoln" && legacy.is_file()).then_some(legacy)
}

// For unbaked maps, project the mission's painted background back onto
// the ground plane. Ground picks use the same triangles as the renderer.
fn terrain_mesh(d: &Device, view: &TextureView) -> Mesh {
    let w = view.texture().width() as f32;
    let h = view.texture().height() as f32 / super::SIN;
    let points = [Vec3::ZERO, Vec3::Z * h, Vec3::new(w, 0., h), Vec3::X * w];
    let vertices = points.map(|p| [p.x, 0., p.z, 0., 1., 0., p.x / w, p.z / h, -1.]);
    let faces = [[0u32, 1, 2], [0, 2, 3]];
    Mesh {
        vertices: buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&vertices)),
        indices: buffer(d, BufferUsages::INDEX, bytemuck::cast_slice(&faces)),
        count: 6,
        texture: 0,
        min: points[0],
        max: points[2],
        triangles: faces.map(|f| f.map(|i| points[i as usize])).to_vec(),
        obscures_hero: false,
    }
}

#[test]
fn scene_selection_is_local_and_map_specific() {
    let root = tempfile::tempdir().unwrap();
    let legacy = root.path().join("lincoln.bin");
    File::create(&legacy).unwrap();
    assert_eq!(map_file(root.path(), "lincoln"), Some(legacy));
    assert_eq!(map_file(root.path(), "derby"), None);
    let dir = root.path().join("maps/derby");
    std::fs::create_dir_all(&dir).unwrap();
    let file = dir.join("world.bin");
    File::create(&file).unwrap();
    assert_eq!(map_file(root.path(), "derby"), Some(file));
    assert_eq!(map_file(root.path(), "../maps/derby"), None);
}

impl Scene {
    pub(super) fn load(gpu: &GpuContext, map: &str, terrain: Option<TextureView>) -> Result<Self> {
        let dir = std::env::var_os("ROBINHOOD_3D_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../output/third-person")
            });
        let d = &gpu.device;
        let file = map_file(&dir, map);
        let world = if let Some(path) = &file {
            tracing::info!(map, ?path, "Loading 3D map");
            meshes(d, path)?
        } else {
            tracing::warn!(
                map,
                "No baked exterior, using the mission background as 3D ground"
            );
            vec![terrain_mesh(
                d,
                terrain.as_ref().ok_or("no mission background")?,
            )]
        };
        let storage = BindingType::Buffer {
            ty: BufferBindingType::Storage { read_only: true },
            has_dynamic_offset: false,
            min_binding_size: None,
        };
        let camera = buffer(d, BufferUsages::UNIFORM | BufferUsages::COPY_DST, &[0; 208]);
        let uniform = layout(
            d,
            &[
                BindingType::Buffer {
                    ty: BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: None,
                },
                storage,
            ],
        );
        let tex = |sample_type| BindingType::Texture {
            sample_type,
            view_dimension: TextureViewDimension::D2,
            multisampled: false,
        };
        let material = layout(
            d,
            &[
                tex(TextureSampleType::Float { filterable: true }),
                BindingType::Sampler(SamplerBindingType::Filtering),
                storage,
            ],
        );
        let lighting = layout(
            d,
            &[
                tex(TextureSampleType::Depth),
                BindingType::Sampler(SamplerBindingType::Comparison),
            ],
        );
        let sampler = |compare| {
            d.create_sampler(&SamplerDescriptor {
                mag_filter: FilterMode::Linear,
                min_filter: FilterMode::Linear,
                compare,
                ..Default::default()
            })
        };
        let linear = sampler(None);
        let mut materials = vec![];
        let rigid = buffer(d, BufferUsages::STORAGE, &[0; 32]);
        for i in 0..=world.iter().map(|m| m.texture).max().unwrap_or(0) {
            let view = match &file {
                Some(path) => atlas(gpu, &path.with_file_name(format!("tex{i}.png")))?,
                None => terrain.clone().ok_or("missing ground texture")?,
            };
            materials.push(group(
                d,
                &material,
                &[
                    BindingResource::TextureView(&view),
                    BindingResource::Sampler(&linear),
                    rigid.as_entire_binding(),
                ],
            ));
        }
        let shadow = target(d, [1024; 2], DEPTH);
        let light = group(
            d,
            &lighting,
            &[
                BindingResource::TextureView(&shadow),
                BindingResource::Sampler(&sampler(Some(CompareFunction::LessEqual))),
            ],
        );
        let module = d.create_shader_module(include_wgsl!("scene.wgsl"));
        let buffers = [
            Some(VertexBufferLayout {
                array_stride: 36,
                step_mode: VertexStepMode::Vertex,
                attributes: &vertex_attr_array![0=>Float32x3,1=>Float32x3,2=>Float32x3],
            }),
            Some(VertexBufferLayout {
                array_stride: 68,
                step_mode: VertexStepMode::Instance,
                attributes: &vertex_attr_array![3=>Float32x4,4=>Float32x4,5=>Float32x4,6=>Float32x4,7=>Float32],
            }),
        ];
        let color = [Some(COLOR.into())];
        let make =
            |vs: &str, fs: &str, groups: &[Option<&BindGroupLayout>], sky: bool, shadow: bool| {
                let layout = d.create_pipeline_layout(&PipelineLayoutDescriptor {
                    label: None,
                    bind_group_layouts: groups,
                    immediate_size: 0,
                });
                d.create_render_pipeline(&RenderPipelineDescriptor {
                    label: Some(vs),
                    layout: Some(&layout),
                    vertex: VertexState {
                        module: &module,
                        entry_point: Some(vs),
                        buffers: if sky { &[] } else { &buffers },
                        compilation_options: Default::default(),
                    },
                    fragment: Some(FragmentState {
                        module: &module,
                        entry_point: Some(fs),
                        targets: if shadow { &[] } else { &color },
                        compilation_options: Default::default(),
                    }),
                    primitive: Default::default(),
                    depth_stencil: Some(DepthStencilState {
                        format: DEPTH,
                        depth_write_enabled: Some(!sky),
                        depth_compare: Some(CompareFunction::LessEqual),
                        stencil: Default::default(),
                        bias: if shadow {
                            DepthBiasState {
                                constant: 2,
                                slope_scale: 1.75,
                                clamp: 0.,
                            }
                        } else {
                            Default::default()
                        },
                    }),
                    multisample: Default::default(),
                    multiview_mask: None,
                    cache: None,
                })
            };
        let pipeline = make(
            "vertex",
            "surface",
            &[Some(&uniform), Some(&material), Some(&lighting)],
            false,
            false,
        );
        let shadows = make(
            "caster",
            "cutout",
            &[Some(&uniform), Some(&material)],
            false,
            true,
        );
        let sky = make("horizon", "air", &[Some(&uniform)], true, false);
        Ok(Self {
            world,
            rigs: HashMap::new(),
            dir: dir.join("cast"),
            material,
            linear,
            pipeline,
            shadows,
            sky,
            camera,
            uniform,
            materials,
            light,
            shadow,
            targets: None,
        })
    }

    pub(super) fn raycast(&self, origin: Vec3, dir: Vec3, mut limit: f32, picking: bool) -> f32 {
        for mesh in &self.world {
            if picking && mesh.obscures_hero {
                continue;
            }
            let end = origin + dir * limit;
            if origin.min(end).cmpgt(mesh.max).any() || origin.max(end).cmplt(mesh.min).any() {
                continue;
            }
            for &[a, b, c] in &mesh.triangles {
                let edge = b - a;
                let normal = dir.cross(c - a);
                let det = edge.dot(normal);
                if det.abs() < 1e-6 {
                    continue;
                }
                let offset = origin - a;
                let u = offset.dot(normal) / det;
                if !(0. ..=1.).contains(&u) {
                    continue;
                }
                let q = offset.cross(edge);
                let v = dir.dot(q) / det;
                if v < 0. || u + v > 1. {
                    continue;
                }
                let t = (c - a).dot(q) / det;
                if t > 0.1 && t < limit {
                    limit = t;
                }
            }
        }
        limit
    }
    pub(super) fn draw(
        &mut self,
        gpu: &GpuContext,
        size: [u32; 2],
        view: Mat4,
        eye: Vec3,
        focus: Vec3,
        blend: f32,
        actors: &[Actor],
    ) -> Result<TextureView> {
        let d = &gpu.device;
        if self.targets.as_ref().map(|t| t.0) != Some(size) {
            self.targets = Some((size, target(d, size, COLOR), target(d, size, DEPTH)));
        }
        let (_, color, depth) = self.targets.as_ref().unwrap();
        // Hide small props crossing the sightline to the hero's legs. Keep
        // their shadows and let the orbit camera collide with larger walls.
        let lower_body = focus - Vec3::Y * 25.;
        for mesh in &mut self.world {
            let size = mesh.max - mesh.min;
            mesh.obscures_hero = blend > 0.85
                && size.max_element() < 185.
                && size.y > 24.
                && (1..10).any(|i| {
                    let p = eye.lerp(lower_body, i as f32 / 10.);
                    p.clamp(mesh.min, mesh.max).distance_squared(p) < 64.
                });
        }
        let sun = Vec3::new(-0.48, 0.87, 0.18).normalize();
        let light =
            glam::camera::rh::proj::directx::orthographic(-330., 330., -330., 330., 1., 2000.)
                * glam::camera::rh::view::look_at_mat4(focus + sun * 1000., focus, Vec3::Y);
        let data = [
            view.to_cols_array().as_slice(),
            view.inverse().to_cols_array().as_slice(),
            light.to_cols_array().as_slice(),
            &eye.extend(blend).to_array(),
        ]
        .concat();
        gpu.queue
            .write_buffer(&self.camera, 0, bytemuck::cast_slice(&data));
        let mut matrices = Mat4::IDENTITY.to_cols_array().to_vec();
        matrices.push(0.);
        let mut palette = Mat4::IDENTITY.to_cols_array().to_vec();
        for actor in actors {
            if !self.rigs.contains_key(&actor.bank) {
                if actor.bank.contains(['/', '\\']) || actor.bank.starts_with('.') {
                    return Err("invalid bank path".into());
                }
                let rig = Rig::load(
                    gpu,
                    &self.dir.join(&actor.bank),
                    &self.material,
                    &self.linear,
                    &mut self.materials,
                )
                .map_err(|e| format!("{}: {e}", actor.bank))?;
                self.rigs.insert(actor.bank.clone(), rig);
            }
            matrices.extend(actor.transform.to_cols_array());
            matrices.push((palette.len() / 16) as f32);
            self.rigs[&actor.bank].append_pose(actor, &mut palette)?;
        }
        let poses = buffer(d, BufferUsages::STORAGE, bytemuck::cast_slice(&palette));
        let globals = group(
            d,
            &self.uniform,
            &[self.camera.as_entire_binding(), poses.as_entire_binding()],
        );
        let instances = buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&matrices));
        let mut encoder = d.create_command_encoder(&Default::default());
        for shadow in [true, false] {
            let colors = [Some(RenderPassColorAttachment {
                view: color,
                depth_slice: None,
                resolve_target: None,
                ops: Operations {
                    load: LoadOp::Clear(Color::BLACK),
                    store: StoreOp::Store,
                },
            })];
            let mut pass = encoder.begin_render_pass(&RenderPassDescriptor {
                label: Some("Mission 3D"),
                color_attachments: if shadow { &[] } else { &colors },
                depth_stencil_attachment: Some(RenderPassDepthStencilAttachment {
                    view: if shadow { &self.shadow } else { depth },
                    depth_ops: Some(Operations {
                        load: LoadOp::Clear(1.),
                        store: StoreOp::Store,
                    }),
                    stencil_ops: None,
                }),
                ..Default::default()
            });
            pass.set_bind_group(0, &globals, &[]);
            if !shadow {
                pass.set_pipeline(&self.sky);
                pass.draw(0..3, 0..1);
                pass.set_bind_group(2, &self.light, &[]);
            }
            pass.set_pipeline(if shadow {
                &self.shadows
            } else {
                &self.pipeline
            });
            pass.set_vertex_buffer(1, instances.slice(..));
            let mut draw = |mesh: &Mesh, i: u32| {
                pass.set_bind_group(1, &self.materials[mesh.texture], &[]);
                pass.set_vertex_buffer(0, mesh.vertices.slice(..));

                pass.set_index_buffer(mesh.indices.slice(..), IndexFormat::Uint32);
                pass.draw_indexed(0..mesh.count, 0, i..i + 1);
            };
            let projection = if shadow { light } else { view };
            let [x, y, z, w] = [0, 1, 2, 3].map(|i| projection.row(i));
            let planes = [w + x, w - x, w + y, w - y, z, w - z];
            let visible = |min: Vec3, max: Vec3| {
                planes.iter().all(|plane| {
                    let n = plane.truncate();
                    n.dot(Vec3::select(n.cmpgt(Vec3::ZERO), max, min)) + plane.w >= 0.
                })
            };
            for mesh in &self.world {
                if (shadow || !mesh.obscures_hero) && visible(mesh.min, mesh.max) {
                    draw(mesh, 0);
                }
            }
            for (i, actor) in actors.iter().enumerate() {
                let p = actor.transform.w_axis.truncate();
                if !visible(p - Vec3::splat(75.), p + Vec3::splat(75.)) {
                    continue;
                }
                draw(&self.rigs[&actor.bank].mesh, i as u32 + 1);
            }
        }
        gpu.queue.submit([encoder.finish()]);
        Ok(color.clone())
    }
}

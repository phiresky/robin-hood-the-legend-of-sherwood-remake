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
fn meshes(d: &Device, path: &Path, world: bool) -> Result<Vec<Mesh>> {
    let mut f = BufReader::new(File::open(path)?);
    let count = number(&mut f)?;
    if !(1..=4096).contains(&count) {
        return Err("invalid mesh count".into());
    }
    let mut result = Vec::new();
    for _ in 0..count {
        let n = number(&mut f)? as usize;
        let m = number(&mut f)?;
        let texture = if world { number(&mut f)? as usize } else { 0 };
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
        if world {
            f.read_exact(bytemuck::cast_slice_mut(&mut data[..n * 8]))?;
            for i in (0..n).rev() {
                data.copy_within(i * 8..i * 8 + 8, i * 9);
                data[i * 9 + 8] = -1.;
                let p = Vec3::from_slice(&data[i * 9..]);
                min = min.min(p);
                max = max.max(p);
            }
        } else {
            f.read_exact(bytemuck::cast_slice_mut(&mut data))?;
        }
        let mut indices = vec![0u32; m as usize];
        f.read_exact(bytemuck::cast_slice_mut(&mut indices))?;
        if indices.iter().any(|&i| i as usize >= n) {
            return Err("invalid vertex index".into());
        }
        let mut triangles = Vec::new();
        if world {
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
const COLOR: TextureFormat = TextureFormat::Rgba8Unorm;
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
    actors: Vec<Vec<Mesh>>,
    pipeline: RenderPipeline,
    shadows: RenderPipeline,
    sky: RenderPipeline,
    camera: Buffer,
    globals: BindGroup,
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
impl Scene {
    pub(super) fn load(gpu: &GpuContext) -> Result<Self> {
        let dir = std::env::var_os("ROBINHOOD_3D_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../output/third-person")
            });
        let d = &gpu.device;
        let world = meshes(d, &dir.join("lincoln.bin"), true)?;
        let names = ["robin", "guard", "richard"];
        let mut actors = names
            .map(|name| meshes(d, &dir.join(format!("{name}.bin")), false))
            .into_iter()
            .collect::<Result<Vec<_>>>()?;
        let camera = buffer(d, BufferUsages::UNIFORM | BufferUsages::COPY_DST, &[0; 208]);
        let uniform = layout(
            d,
            &[BindingType::Buffer {
                ty: BufferBindingType::Uniform,
                has_dynamic_offset: false,
                min_binding_size: None,
            }],
        );
        let globals = group(d, &uniform, &[camera.as_entire_binding()]);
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
        for i in 0..=world.iter().map(|m| m.texture).max().unwrap_or(0) {
            let view = atlas(gpu, &dir.join(format!("tex{i}.png")))?;
            materials.push(group(
                d,
                &material,
                &[
                    BindingResource::TextureView(&view),
                    BindingResource::Sampler(&linear),
                ],
            ));
        }
        for (name, frames) in names.into_iter().zip(&mut actors) {
            let view = atlas(gpu, &dir.join(format!("{name}.png")))?;
            for frame in frames {
                frame.texture = materials.len();
            }
            materials.push(group(
                d,
                &material,
                &[
                    BindingResource::TextureView(&view),
                    BindingResource::Sampler(&linear),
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
            Some(VertexBufferLayout {
                array_stride: 36,
                step_mode: VertexStepMode::Vertex,
                attributes: &vertex_attr_array![8=>Float32x3,9=>Float32x3],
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
            actors,
            pipeline,
            shadows,
            sky,
            camera,
            globals,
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
        actors: &[(usize, f32, Mat4)],
    ) -> TextureView {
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
            mesh.obscures_hero = size.max_element() < 185.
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
            &eye.extend(1.).to_array(),
        ]
        .concat();
        gpu.queue
            .write_buffer(&self.camera, 0, bytemuck::cast_slice(&data));
        let mut matrices = Mat4::IDENTITY.to_cols_array().to_vec();
        matrices.push(0.);
        for &(model, phase, transform) in actors {
            matrices.extend(transform.to_cols_array());
            matrices.push((phase * self.actors[model].len() as f32).fract());
        }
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
                label: Some("Lincoln"),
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
            pass.set_bind_group(0, &self.globals, &[]);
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
            let mut draw = |mesh: &Mesh, next: &Mesh, i: u32| {
                pass.set_bind_group(1, &self.materials[mesh.texture], &[]);
                pass.set_vertex_buffer(0, mesh.vertices.slice(..));
                pass.set_vertex_buffer(2, next.vertices.slice(..));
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
                    draw(mesh, mesh, 0);
                }
            }
            for (i, &(model, phase, transform)) in actors.iter().enumerate() {
                let p = transform.w_axis.truncate();
                if !visible(p - Vec3::splat(75.), p + Vec3::splat(75.)) {
                    continue;
                }
                let frames = &self.actors[model];
                let index = (phase * frames.len() as f32) as usize % frames.len();
                draw(
                    &frames[index],
                    &frames[(index + 1) % frames.len()],
                    i as u32 + 1,
                );
            }
        }
        gpu.queue.submit([encoder.finish()]);
        color.clone()
    }
}

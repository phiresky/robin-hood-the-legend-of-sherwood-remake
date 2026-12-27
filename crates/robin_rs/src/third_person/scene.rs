use super::GpuContext;
use glam::{Mat4, Vec3};
use std::{
    fs::File,
    io::{BufReader, Read, Seek},
    path::{Path, PathBuf},
};
use wgpu::{
    util::{BufferInitDescriptor, DeviceExt, TextureDataOrder},
    *,
};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

use std::collections::HashMap;

pub(super) struct Actor {
    pub id: robin_engine::element::EntityId,
    pub bank: String,
    pub action: u32,
    pub frame: usize,
    pub fraction: f32,
    pub transform: Mat4,
}

struct Rig {
    vertices: Buffer,
    indices: Buffer,
    count: u32,
    skin: Buffer,
    positions: Vec<Vec3>,
    skinning: Vec<[u32; 8]>,
    faces: Vec<[u32; 3]>,
    bones: usize,
    clips: HashMap<u32, Vec<f32>>,
}
impl Rig {
    fn load(gpu: &GpuContext, path: &Path) -> Result<Self> {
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
        let mut raw = vec![0f32; n * 9];
        f.read_exact(bytemuck::cast_slice_mut(&mut raw))?;
        let vertices = buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&raw));
        let positions = raw.chunks_exact(9).map(Vec3::from_slice).collect();
        let mut faces = vec![[0u32; 3]; count as usize / 3];
        if count % 3 != 0 {
            return Err("invalid triangle count".into());
        }
        f.read_exact(bytemuck::cast_slice_mut(&mut faces))?;
        if faces.iter().flatten().any(|&i| i as usize >= n) {
            return Err("invalid cast index".into());
        }
        let indices = buffer(d, BufferUsages::INDEX, bytemuck::cast_slice(&faces));
        let mut skinning = vec![[0u32; 8]; n];
        f.read_exact(bytemuck::cast_slice_mut(&mut skinning))?;
        if skinning
            .iter()
            .any(|s| s[..4].iter().any(|&i| i as usize >= bones))
        {
            return Err("invalid joint".into());
        }
        let skin = buffer(d, BufferUsages::STORAGE, bytemuck::cast_slice(&skinning));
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
        Ok(Self {
            vertices,
            indices,
            count,
            skin,
            bones,
            clips,
            positions,
            skinning,
            faces,
        })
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
    bounds: Vec<(Vec3, Vec3)>,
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
// Scan just the headers to start texture streaming before mesh conversion.
fn texture_count(path: &Path) -> Result<usize> {
    let mut f = File::open(path)?;
    let count = number(&mut f)?;
    if !(1..=4096).contains(&count) {
        return Err("invalid mesh count".into());
    }
    let mut pages = 0;
    for _ in 0..count {
        let vertices = number(&mut f)?;
        let indices = number(&mut f)?;
        let page = number(&mut f)?;
        if page > 63 {
            return Err("invalid texture index".into());
        }
        pages = pages.max(page as usize + 1);
        f.seek_relative(i64::from(vertices) * 32 + i64::from(indices) * 4)?;
    }
    Ok(pages)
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
            bounds: triangle_bounds(&triangles),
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
fn cached_rgba(path: &Path) -> Result<Option<(u32, u32, Vec<u8>)>> {
    let cache = path.with_extension("rgba.zst");
    if !cache.is_file() || cache.metadata()?.modified()? < path.metadata()?.modified()? {
        return Ok(None);
    }
    let mut f = File::open(cache)?;
    let mut header = [0; 4];
    f.read_exact(&mut header)?;
    let (w, h) = (number(&mut f)?, number(&mut f)?);
    if &header != b"RHA1" || !(1..=4096).contains(&w) || !(1..=4096).contains(&h) {
        return Err("invalid cached texture header".into());
    }
    let len = (w * h * 4) as usize;
    let mut compressed = Vec::new();
    f.take(70 * 1024 * 1024).read_to_end(&mut compressed)?;
    let data = zstd::bulk::decompress(&compressed, len)?;
    if data.len() != len {
        return Err("invalid cached texture size".into());
    }
    Ok(Some((w, h, data)))
}

#[test]
fn cached_texture_validates_dimensions_and_decoded_size() {
    let dir = tempfile::tempdir().unwrap();
    let png = dir.path().join("tex0.png");
    std::fs::write(&png, []).unwrap();
    assert!(cached_rgba(&png).unwrap().is_none());
    let cache = png.with_extension("rgba.zst");
    let mut data = b"RHA1".to_vec();
    data.extend(1u32.to_le_bytes());
    data.extend(1u32.to_le_bytes());
    data.extend(zstd::bulk::compress(&[1, 2, 3, 4], 1).unwrap());
    std::fs::write(&cache, &data).unwrap();
    assert_eq!(cached_rgba(&png).unwrap(), Some((1, 1, vec![1, 2, 3, 4])));
    data[4] = 2;
    std::fs::write(&cache, &data).unwrap();
    assert!(cached_rgba(&png).is_err());
    data[6] = 1;
    std::fs::write(&cache, &data).unwrap();
    assert!(cached_rgba(&png).is_err());
}

fn png_rgba(path: &Path) -> Result<(u32, u32, Vec<u8>)> {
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
    Ok((info.width, info.height, data))
}

fn atlas(gpu: &GpuContext, path: &Path) -> Result<TextureView> {
    let start = std::time::Instant::now();
    let cached = cached_rgba(path).unwrap_or_else(|err| {
        tracing::warn!(?path,%err,"Reading PNG after invalid 3D texture cache");
        None
    });
    let fast = cached.is_some();
    let (w, h, data) = match cached {
        Some(image) => image,
        None => png_rgba(path)?,
    };
    tracing::debug!(
        ?path,
        fast,
        elapsed_ms = start.elapsed().as_millis(),
        "Decoded 3D texture"
    );
    let mut texture = desc([w, h], COLOR);
    texture.usage = TextureUsages::TEXTURE_BINDING;
    Ok(gpu
        .device
        .create_texture_with_data(&gpu.queue, &texture, TextureDataOrder::LayerMajor, &data)
        .create_view(&Default::default()))
}
pub(super) struct Scene {
    world: Vec<Mesh>,
    rigs: HashMap<String, Rig>,
    variants: HashMap<String, String>,
    uniforms: HashMap<String, BindGroup>,
    dir: PathBuf,
    material: BindGroupLayout,
    linear: Sampler,
    pipeline: RenderPipeline,
    ring_pipeline: RenderPipeline,
    rigid: Buffer,
    shadows: RenderPipeline,
    sky: RenderPipeline,
    camera: Buffer,
    uniform: BindGroupLayout,
    materials: Vec<BindGroup>,
    light: BindGroup,
    shadow: TextureView,
    actor_shadow: TextureView,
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
        bounds: vec![(points[0], points[2])],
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

pub(super) fn data_dir() -> PathBuf {
    std::env::var_os("ROBINHOOD_3D_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../output/third-person")
        })
}

// A numbered bank keeps its own texture and resolves only its mesh and pose
// palette through the optional family index.
fn cast_variants(dir: &Path) -> Result<HashMap<String, String>> {
    let file = match File::open(dir.join("variants.json")) {
        Ok(file) => file,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(HashMap::new()),
        Err(err) => return Err(err.into()),
    };
    let variants: HashMap<String, String> = serde_json::from_reader(BufReader::new(file))?;
    for (bank, family) in &variants {
        if family.is_empty()
            || !family
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-' | b' '))
            || !bank.strip_prefix(family).is_some_and(|suffix| {
                suffix.len() == 2 && suffix.bytes().all(|c| c.is_ascii_digit())
            })
            || variants.contains_key(family)
        {
            return Err(format!("invalid cast variant {bank:?} → {family:?}").into());
        }
    }
    Ok(variants)
}

fn rig_name<'a>(variants: &'a HashMap<String, String>, bank: &'a str) -> &'a str {
    variants.get(bank).map_or(bank, String::as_str)
}

#[test]
fn cast_variants_share_rigs_and_leave_standalone_banks_unchanged() {
    let dir = tempfile::tempdir().unwrap();
    let empty = cast_variants(dir.path()).unwrap();
    assert_eq!(rig_name(&empty, "Soldier A03"), "Soldier A03");
    std::fs::write(
        dir.path().join("variants.json"),
        r#"{"Soldier A00":"Soldier A","Soldier A03":"Soldier A"}"#,
    )
    .unwrap();
    let variants = cast_variants(dir.path()).unwrap();
    assert_eq!(rig_name(&variants, "Soldier A00"), "Soldier A");
    assert_eq!(rig_name(&variants, "Soldier A03"), "Soldier A");
    assert_eq!(rig_name(&variants, "RobinHood"), "RobinHood");
}

#[test]
fn cast_variants_reject_invalid_names_and_broken_manifests() {
    let dir = tempfile::tempdir().unwrap();
    for invalid in [
        r#"{"../Guard00":"../Guard"}"#,
        r#"{"Guard00":"Knight"}"#,
        r#"{"GuardXX":"Guard"}"#,
        r#"{"Guard0001":"Guard00","Guard00":"Guard"}"#,
        "{",
    ] {
        std::fs::write(dir.path().join("variants.json"), invalid).unwrap();
        assert!(cast_variants(dir.path()).is_err());
    }
}

// The complete cast always includes Robin, even for missions without him.
pub(super) fn cast_installed(root: &Path) -> bool {
    let robin = root.join("cast/RobinHood.bin");
    robin.is_file() && robin.with_extension("png").is_file()
}

#[test]
fn cast_requires_mesh_and_texture_but_no_cache_or_map() {
    let root = tempfile::tempdir().unwrap();
    let dir = root.path();
    assert!(!cast_installed(dir));
    std::fs::create_dir(dir.join("cast")).unwrap();
    std::fs::write(dir.join("cast/RobinHood.bin"), []).unwrap();
    assert!(!cast_installed(dir));
    std::fs::write(dir.join("cast/RobinHood.png"), []).unwrap();
    assert!(cast_installed(dir));
}

impl Scene {
    pub(super) fn load(gpu: &GpuContext, map: &str, terrain: Option<TextureView>) -> Result<Self> {
        let dir = data_dir();
        let d = &gpu.device;
        let file = map_file(&dir, map);
        let start = std::time::Instant::now();
        let (world, views) = if let Some(path) = &file {
            tracing::info!(map, ?path, "Loading 3D map");
            let count = texture_count(path)?;
            // Limit parallel decodes to two large pages plus geometry.
            std::thread::scope(|scope| -> Result<_> {
                let workers = [0, 1].map(|first| {
                    scope.spawn(move || {
                        (first..count)
                            .step_by(2)
                            .map(|i| {
                                atlas(gpu, &path.with_file_name(format!("tex{i}.png")))
                                    .map(|texture| (i, texture))
                                    .map_err(|e| e.to_string())
                            })
                            .collect::<std::result::Result<Vec<_>, String>>()
                    })
                });
                let world = meshes(d, path)?;
                tracing::info!(
                    map,
                    elapsed_ms = start.elapsed().as_millis(),
                    "3D geometry ready"
                );
                let mut views = Vec::with_capacity(count);
                for worker in workers {
                    views.extend(worker.join().map_err(|_| "3D atlas worker failed")??);
                }
                views.sort_unstable_by_key(|(i, _)| *i);
                Ok((
                    world,
                    views.into_iter().map(|(_, view)| view).collect::<Vec<_>>(),
                ))
            })?
        } else {
            tracing::warn!(
                map,
                "No baked exterior, using the mission background as 3D ground"
            );
            let view = terrain.ok_or("no mission background")?;
            (vec![terrain_mesh(d, &view)], vec![view])
        };
        let storage = BindingType::Buffer {
            ty: BufferBindingType::Storage { read_only: true },
            has_dynamic_offset: false,
            min_binding_size: None,
        };
        let camera = buffer(d, BufferUsages::UNIFORM | BufferUsages::COPY_DST, &[0; 272]);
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
                tex(TextureSampleType::Depth),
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
        if world.iter().any(|m| m.texture >= views.len()) {
            return Err("map changed during load".into());
        }
        for view in views {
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
        tracing::info!(
            map,
            elapsed_ms = start.elapsed().as_millis(),
            "3D textures queued"
        );
        let shadow = target(d, [1024; 2], DEPTH);
        let actor_shadow = target(d, [1536; 2], DEPTH);
        let light = group(
            d,
            &lighting,
            &[
                BindingResource::TextureView(&shadow),
                BindingResource::Sampler(&sampler(Some(CompareFunction::LessEqual))),
                BindingResource::TextureView(&actor_shadow),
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
        let translucent = [Some(ColorTargetState {
            format: COLOR,
            blend: Some(BlendState::ALPHA_BLENDING),
            write_mask: ColorWrites::ALL,
        })];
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
                        targets: if shadow {
                            &[]
                        } else if fs == "ring" {
                            &translucent
                        } else {
                            &color
                        },
                        compilation_options: Default::default(),
                    }),
                    primitive: Default::default(),
                    depth_stencil: Some(DepthStencilState {
                        format: DEPTH,
                        depth_write_enabled: Some(!sky && fs != "ring"),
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
        let ring_pipeline = make(
            "vertex",
            "ring",
            &[Some(&uniform), Some(&material)],
            false,
            false,
        );
        Ok(Self {
            world,
            rigs: HashMap::new(),
            variants: cast_variants(&dir.join("cast"))?,
            uniforms: HashMap::new(),
            dir: dir.join("cast"),
            material,
            linear,
            pipeline,
            ring_pipeline,
            rigid,
            shadows,
            sky,
            camera,
            uniform,
            materials,
            light,
            shadow,
            actor_shadow,
            targets: None,
        })
    }

    // Only skin actors close to the pointer ray. Reuse the exact frame
    // interpolation and skinning weights used to draw the presented pose.
    pub(super) fn actor_hit(&self, actor: &Actor, origin: Vec3, ray: Vec3, limit: f32) -> f32 {
        let offset = actor.transform.w_axis.truncate() - origin;
        if (offset - ray * offset.dot(ray).clamp(0., limit)).length_squared() > 75. * 75. {
            return limit;
        }
        let rig = &self.rigs[rig_name(&self.variants, &actor.bank)];
        let mut palette = Vec::new();
        rig.append_pose(actor, &mut palette)
            .expect("presented pose must be loaded");
        let joints: Vec<_> = palette
            .chunks_exact(16)
            .map(|p| actor.transform * Mat4::from_cols_slice(p))
            .collect();
        let vertices: Vec<_> = rig
            .positions
            .iter()
            .zip(&rig.skinning)
            .map(|(&p, s)| {
                let mut v = Vec3::ZERO;
                for k in 0..4 {
                    let w = f32::from_bits(s[4 + k]);
                    if w > 0. {
                        v += joints[s[k] as usize].transform_point3(p) * w;
                    }
                }
                v
            })
            .collect();
        intersect(
            origin,
            ray,
            limit,
            rig.faces.iter().map(|f| f.map(|i| vertices[i as usize])),
        )
    }

    pub(super) fn raycast(&self, origin: Vec3, dir: Vec3, mut limit: f32, picking: bool) -> f32 {
        let inv = dir.recip();
        for mesh in &self.world {
            if picking && mesh.obscures_hero {
                continue;
            }
            if !crosses_box(origin, inv, limit, mesh.min, mesh.max) {
                continue;
            }
            for (&(min, max), faces) in mesh.bounds.iter().zip(mesh.triangles.chunks(BATCH)) {
                if crosses_box(origin, inv, limit, min, max) {
                    limit = intersect(origin, dir, limit, faces.iter().copied());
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
        rings: &[(Vec3, bool)],
        icons: &[super::Billboard],
        marks: &crate::markers::SelectionMarkRenderer,
        mark_frame: u16,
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
        let actor_light =
            glam::camera::rh::proj::directx::orthographic(-400., 400., -400., 400., 1., 2000.)
                * glam::camera::rh::view::look_at_mat4(
                    focus + Vec3::new(-250., 1000., 100.),
                    focus,
                    Vec3::Y,
                );
        let data = [
            view.to_cols_array().as_slice(),
            view.inverse().to_cols_array().as_slice(),
            light.to_cols_array().as_slice(),
            &eye.extend(blend).to_array(),
            actor_light.to_cols_array().as_slice(),
        ]
        .concat();
        gpu.queue
            .write_buffer(&self.camera, 0, bytemuck::cast_slice(&data));
        let mut matrices = Mat4::IDENTITY.to_cols_array().to_vec();
        matrices.push(0.);
        let mut palette = Mat4::IDENTITY.to_cols_array().to_vec();
        for actor in actors {
            let name = rig_name(&self.variants, &actor.bank);
            if !self.uniforms.contains_key(&actor.bank) {
                if actor.bank.contains(['/', '\\']) || actor.bank.starts_with('.') {
                    return Err("invalid bank path".into());
                }
                if !self.rigs.contains_key(name) {
                    let rig =
                        Rig::load(gpu, &self.dir.join(name)).map_err(|e| format!("{name}: {e}"))?;
                    self.rigs.insert(name.to_owned(), rig);
                }
                let view = atlas(gpu, &self.dir.join(&actor.bank).with_extension("png"))
                    .map_err(|e| format!("{}: {e}", actor.bank))?;
                let binding = group(
                    d,
                    &self.material,
                    &[
                        BindingResource::TextureView(&view),
                        BindingResource::Sampler(&self.linear),
                        self.rigs[name].skin.as_entire_binding(),
                    ],
                );
                self.uniforms.insert(actor.bank.clone(), binding);
            }
            matrices.extend(actor.transform.to_cols_array());
            matrices.push((palette.len() / 16) as f32);
            self.rigs[name].append_pose(actor, &mut palette)?;
        }
        let poses = buffer(d, BufferUsages::STORAGE, bytemuck::cast_slice(&palette));
        let globals = group(
            d,
            &self.uniform,
            &[self.camera.as_entire_binding(), poses.as_entire_binding()],
        );
        let instances = buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&matrices));
        // Unproject the animated isometric footprint into a horizontal
        // plane. Depth testing keeps boots and walls in front of the ring.
        let mut decals = Vec::new();
        for combat in [false, true] {
            let Some(view) = marks.texture(mark_frame, combat) else {
                continue;
            };
            let mut verts = Vec::new();
            for &(p, red) in rings {
                if red != combat {
                    continue;
                }
                for (u, v) in [(0., 0.), (1., 0.), (0., 1.), (0., 1.), (1., 0.), (1., 1.)] {
                    verts.push([
                        p.x + (u - 0.5) * view.texture().width() as f32,
                        p.y + 1.,
                        p.z + (v - 0.5) * view.texture().width() as f32,
                        mark_frame as f32,
                        1.,
                        if combat { 1. } else { 0. },
                        u,
                        v,
                        -2.,
                    ]);
                }
            }
            if !verts.is_empty() {
                let material = group(
                    d,
                    &self.material,
                    &[
                        BindingResource::TextureView(view),
                        BindingResource::Sampler(&self.linear),
                        self.rigid.as_entire_binding(),
                    ],
                );
                decals.push((
                    material,
                    buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&verts)),
                    verts.len() as u32,
                ));
            }
        }
        // Camera-facing, world-sized TitBits share the opaque depth buffer.
        // Sort translucent faces back to front and let each fragment test
        // against the scene, including the animated characters.
        let right = view.row(0).truncate().normalize();
        let up = view.row(1).truncate().normalize();
        let mut sprites = Vec::new();
        for (point, texture, rect) in icons {
            let anchor = Vec3::new(point.x, point.z / super::COS, point.y / super::SIN);
            let clip = view * anchor.extend(1.);
            if clip.w <= 0. || clip.z < 0. || clip.z > clip.w {
                continue;
            }
            let verts =
                [(0., 0.), (1., 0.), (0., 1.), (0., 1.), (1., 0.), (1., 1.)].map(|(u, v)| {
                    let p = anchor + right * (rect.x as f32 + u * rect.w as f32)
                        - up * (rect.y as f32 + v * rect.h as f32);
                    [p.x, p.y, p.z, 0., 1., 0., u, v, -1.]
                });
            sprites.push((clip.z / clip.w, texture, verts));
        }
        sprites.sort_by(|a, b| b.0.total_cmp(&a.0));
        for (_, texture, verts) in sprites {
            let material = group(
                d,
                &self.material,
                &[
                    BindingResource::TextureView(texture),
                    BindingResource::Sampler(&self.linear),
                    self.rigid.as_entire_binding(),
                ],
            );
            decals.push((
                material,
                buffer(d, BufferUsages::VERTEX, bytemuck::cast_slice(&verts)),
                6,
            ));
        }
        let mut encoder = d.create_command_encoder(&Default::default());
        for (shadow, actors_only) in [(true, false), (true, true), (false, false)] {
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
                    view: if actors_only {
                        &self.actor_shadow
                    } else if shadow {
                        &self.shadow
                    } else {
                        depth
                    },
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
            let mut draw =
                |vertices: &Buffer, indices: &Buffer, count: u32, material: &BindGroup, i: u32| {
                    pass.set_bind_group(1, material, &[]);
                    pass.set_vertex_buffer(0, vertices.slice(..));
                    pass.set_index_buffer(indices.slice(..), IndexFormat::Uint32);
                    pass.draw_indexed(0..count, 0, i..i + 1);
                };
            let projection = if actors_only {
                actor_light
            } else if shadow {
                light
            } else {
                view
            };
            let [x, y, z, w] = [0, 1, 2, 3].map(|i| projection.row(i));
            let planes = [w + x, w - x, w + y, w - y, z, w - z];
            let visible = |min: Vec3, max: Vec3| {
                planes.iter().all(|plane| {
                    let n = plane.truncate();
                    n.dot(Vec3::select(n.cmpgt(Vec3::ZERO), max, min)) + plane.w >= 0.
                })
            };
            if !actors_only {
                for mesh in &self.world {
                    if (shadow || !mesh.obscures_hero) && visible(mesh.min, mesh.max) {
                        draw(
                            &mesh.vertices,
                            &mesh.indices,
                            mesh.count,
                            &self.materials[mesh.texture],
                            0,
                        );
                    }
                }
                if shadow {
                    continue;
                }
            }
            for (i, actor) in actors.iter().enumerate() {
                let p = actor.transform.w_axis.truncate();
                if !visible(p - Vec3::splat(75.), p + Vec3::splat(75.)) {
                    continue;
                }
                let rig = &self.rigs[rig_name(&self.variants, &actor.bank)];
                draw(
                    &rig.vertices,
                    &rig.indices,
                    rig.count,
                    &self.uniforms[&actor.bank],
                    i as u32 + 1,
                );
            }
            if !shadow {
                pass.set_pipeline(&self.ring_pipeline);
                for (material, vertices, count) in &decals {
                    pass.set_bind_group(1, material, &[]);
                    pass.set_vertex_buffer(0, vertices.slice(..));
                    pass.draw(0..*count, 0..1);
                }
            }
        }
        gpu.queue.submit([encoder.finish()]);
        Ok(color.clone())
    }
}

// Keep neighboring triangles together, so pointer and icon visibility
// checks can skip most of a large terrain or building mesh.
const BATCH: usize = 128;
fn triangle_bounds(faces: &[[Vec3; 3]]) -> Vec<(Vec3, Vec3)> {
    faces
        .chunks(BATCH)
        .map(|chunk| {
            let start = chunk[0][0];
            chunk
                .iter()
                .flatten()
                .fold((start, start), |(lo, hi), &p| (lo.min(p), hi.max(p)))
        })
        .collect()
}

fn crosses_box(origin: Vec3, inv: Vec3, limit: f32, min: Vec3, max: Vec3) -> bool {
    let mut near = 0f32;
    let mut far = limit;
    for i in 0..3 {
        if inv[i].is_infinite() {
            if origin[i] < min[i] || origin[i] > max[i] {
                return false;
            }
        } else {
            let a = (min[i] - origin[i]) * inv[i];
            let b = (max[i] - origin[i]) * inv[i];
            near = near.max(a.min(b));
            far = far.min(a.max(b));
            if near > far {
                return false;
            }
        }
    }
    true
}

#[test]
fn picking_obeys_nearest_surface_and_depth_limit() {
    let ray = Vec3::Z;
    let face = |z| {
        [
            Vec3::new(-1., -1., z),
            Vec3::new(1., -1., z),
            Vec3::new(0., 1., z),
        ]
    };
    let faces = [face(6.), face(2.), face(-3.)];
    let (min, max) = triangle_bounds(&faces)[0];
    assert!(crosses_box(Vec3::ZERO, ray.recip(), 8., min, max));
    assert!(!crosses_box(Vec3::X * 2., ray.recip(), 8., min, max));
    assert_eq!(intersect(Vec3::ZERO, ray, 8., faces.into_iter()), 2.);
    assert_eq!(intersect(Vec3::ZERO, ray, 1., faces.into_iter()), 1.);
}

fn intersect(
    origin: Vec3,
    dir: Vec3,
    mut limit: f32,
    triangles: impl Iterator<Item = [Vec3; 3]>,
) -> f32 {
    for [a, b, c] in triangles {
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
    limit
}

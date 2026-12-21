//! Optional native presentation of the live Lincoln mission.
mod scene;
use crate::{gfx_types::GameEvent, window::GpuContext};
use glam::{Mat4, Vec3};
use robin_engine::{
    coordinates::MapVec,
    engine::{LevelAssets, PresentationView},
    player_command::{PlayerCommand, PlayerId},
};
use scene::Scene;
use std::collections::BTreeSet;
use winit::keyboard::KeyCode;

// Undo the editor's 35-degree isometric projection before orbiting the camera.
const SIN: f32 = 0.57357645;
const COS: f32 = 0.81915206;

#[derive(Default)]
pub(crate) struct Mode {
    active: bool,
    drag: bool,
    camera: Camera,
    scene: Option<Box<Scene>>,
    // Keep picking in sync with the last frame presented to the player.
    projection: Option<(Mat4, Vec3, [u32; 2])>,
    people: Vec<Vec3>,
    strides: std::collections::HashMap<robin_engine::element::EntityId, Stride>,
}

// Animation is a presentation cache. Multiple renders of one simulation tick
// (pause, screenshots) must sample the same pose without consuming a step.
#[derive(Default, serde::Serialize, serde::Deserialize)]
struct Stride {
    last: Option<([f32; 3], u32)>,
    phase: f32,
}

impl Stride {
    fn sample(&mut self, position: Vec3, tick: u32, moving: bool) -> f32 {
        if let Some((previous, frame)) = self.last {
            let distance = (position - Vec3::from_array(previous)).with_y(0.).length();
            if tick < frame || tick - frame > 30 || distance > 90. {
                self.phase = 0.;
            } else if distance > 0.001 {
                // One full left-right cycle covers roughly 1.45 metres.
                self.phase = (self.phase + distance / (1.45 * 31.5)).fract();
            } else if tick != frame && !moving {
                self.phase = 0.;
            }
        }
        self.last = Some((position.to_array(), tick));
        self.phase
    }
}

#[derive(serde::Serialize, serde::Deserialize)]
struct Camera {
    yaw: f32,
    pitch: f32,
    distance: f32,
}

impl Default for Camera {
    fn default() -> Self {
        Self {
            yaw: 1.06,
            pitch: 0.32,
            distance: 139.,
        }
    }
}

impl Camera {
    fn forward(&self) -> Vec3 {
        Vec3::new(self.yaw.sin(), 0., -self.yaw.cos())
    }
    fn movement(&self, keys: &BTreeSet<KeyCode>) -> Option<MapVec> {
        let axis = |a, b| keys.contains(&a) as i32 as f32 - keys.contains(&b) as i32 as f32;
        let f = self.forward();
        let delta = f * axis(KeyCode::KeyW, KeyCode::KeyS)
            + f.cross(Vec3::Y) * axis(KeyCode::KeyD, KeyCode::KeyA);
        (delta.length_squared() > 0.).then(|| MapVec::new(delta.x, delta.z * SIN))
    }
}

impl Mode {
    pub(crate) fn pick(
        &self,
        point: robin_engine::coordinates::ScreenPoint,
    ) -> Option<robin_engine::coordinates::MapPoint> {
        let (inverse, eye, [w, h]) = self.projection?;
        let ndc = Vec3::new(
            point.x * 2. / w as f32 - 1.,
            1. - point.y * 2. / h as f32,
            0.5,
        );
        let ray = (inverse.project_point3(ndc) - eye).normalize();
        let mut depth = self.scene.as_ref()?.raycast(eye, ray, 2450., true);
        let mut hit = (depth < 2450.).then_some(eye + ray * depth);
        // A chain of spheres approximates each visible character. Send the
        // hit to the middle of its sprite for the mission's action resolver.
        for &feet in &self.people {
            for height in [10., 27., 44.] {
                let center = feet + Vec3::Y * height;
                let t = (center - eye).dot(ray);
                if t > 0. && t < depth && (eye + ray * t).distance_squared(center) < 121. {
                    depth = t;
                    hit = Some(feet + Vec3::Y * 24.);
                }
            }
        }
        hit.map(|p| robin_engine::coordinates::MapPoint::new(p.x, p.z * SIN - p.y * COS))
    }
    pub(crate) fn active(&self) -> bool {
        self.active
    }
    pub(crate) fn input(
        &mut self,
        assets: &LevelAssets,
        toggle: bool,
        events: &mut Vec<GameEvent>,
        keys: &BTreeSet<KeyCode>,
        game: &PresentationView<'_>,
        seat: PlayerId,
    ) -> Option<PlayerCommand> {
        if !lincoln(assets) {
            self.active = false;
            return None;
        }
        if toggle {
            self.active = !self.active;
            self.strides.clear();
            self.drag = false;
        }
        if !self.active {
            return None;
        }
        let c = &mut self.camera;
        events.retain(|e| {
            match *e {
                GameEvent::MouseDown(_, _, 2, _) => self.drag = true,
                GameEvent::MouseUp(_, _, 2) => self.drag = false,
                GameEvent::MouseMove { xrel, yrel, .. } if self.drag => {
                    c.yaw += xrel as f32 * 0.007;
                    c.pitch += yrel as f32 * 0.005;
                }
                GameEvent::MouseWheel(delta) => {
                    c.distance = (c.distance - delta as f32 * 12.).clamp(68., 350.)
                }
                _ => return true,
            }
            false
        });
        c.pitch = c.pitch.clamp(-0.15, 1.15);
        let id = *game
            .hero_selection(seat)
            .first()
            .or_else(|| game.pc_ids().first())?;
        Some(PlayerCommand::DirectMove {
            actors: vec![id],
            direction: c.movement(keys)?,
            running: keys.contains(&KeyCode::ShiftLeft) || keys.contains(&KeyCode::ShiftRight),
        })
    }

    pub(crate) fn render(
        &mut self,
        gpu: &GpuContext,
        game: &PresentationView<'_>,
        assets: &LevelAssets,
        seat: PlayerId,
        size: [u32; 2],
    ) -> Option<wgpu::TextureView> {
        if !lincoln(assets) {
            self.active = false;
        }
        if !self.active || size.contains(&0) {
            return None;
        }
        let id = *game
            .hero_selection(seat)
            .first()
            .or_else(|| game.pc_ids().first())?;
        let pos = |id| {
            let p = game.get_entity(id)?.element_data().position();
            Some(Vec3::new(p.x as f32, p.z as f32 / COS, p.y as f32 / SIN))
        };
        let focus = pos(id)? + Vec3::Y * 39.;
        if self.scene.is_none() {
            match Scene::load(gpu) {
                Ok(scene) => self.scene = Some(Box::new(scene)),
                Err(err) => {
                    eprintln!("Cannot load Lincoln 3D assets: {err}");
                    self.active = false;
                    return None;
                }
            }
        }
        let scene = self.scene.as_mut()?;
        let c = &self.camera;
        let back = Vec3::Y * c.pitch.sin() - c.forward() * c.pitch.cos();
        let eye = focus + back * (scene.raycast(focus, back, c.distance + 5., false) - 5.).max(32.);
        let view = glam::camera::rh::proj::directx::perspective(
            0.94,
            size[0] as f32 / size[1] as f32,
            2.,
            3200.,
        ) * glam::camera::rh::view::look_at_mat4(eye, focus, Vec3::Y);
        let mut actors = vec![];
        self.projection = Some((view.inverse(), eye, size));
        self.people.clear();
        for actor in game.pc_ids().iter().copied().chain(game.npc_ids()) {
            let Some(e) = game.get_entity(actor) else {
                continue;
            };
            if !e.is_active()
                || !e.is_human()
                || e.element_data().hidden_in_building
                || (!e.is_pc() && !game.fog_entity_visible(actor))
            {
                continue;
            }
            let Some(p) = pos(actor) else { continue };
            if p.distance(eye) > 1700. {
                continue;
            }
            self.people.push(p);
            let model = if e.is_pc() {
                0
            } else if e.is_soldier() {
                1
            } else {
                2
            };
            let phase = self.strides.entry(actor).or_default().sample(
                p,
                game.frame_counter(),
                e.is_in_motion(),
            );
            let rotation = std::f32::consts::PI * (1. - e.element_data().direction() as f32 / 8.);
            let mut transform = Mat4::from_translation(p)
                * Mat4::from_rotation_y(rotation)
                * Mat4::from_scale(Vec3::splat(31.5));
            if e.is_dead() || e.is_unconscious() {
                transform =
                    Mat4::from_translation(Vec3::Y * 6.) * transform * Mat4::from_rotation_x(1.57);
            }
            actors.push((model, phase, transform));
        }
        Some(scene.draw(gpu, size, view, eye, focus, &actors))
    }
}

fn lincoln(assets: &LevelAssets) -> bool {
    assets
        .scripts
        .mission_name
        .as_deref()
        .is_some_and(|s| s.eq_ignore_ascii_case("H01_Lin_VL"))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn direct_steps_change_pose_even_when_sprite_timer_is_zero() {
        let mut stride = Stride::default();
        assert_eq!(stride.sample(Vec3::ZERO, 1, false), 0.);
        let a = stride.sample(Vec3::X * 4., 2, false);
        assert!(a > 0.);
        assert_eq!(stride.sample(Vec3::X * 4., 2, false), a);
        let b = stride.sample(Vec3::X * 9., 3, true);
        assert!(b > a);
        assert_eq!(stride.sample(Vec3::X * 9., 4, false), 0.);
        assert_eq!(stride.sample(Vec3::Z * 500., 5, true), 0.);
    }
    #[test]
    fn movement_follows_camera() {
        let mut camera = Camera {
            yaw: std::f32::consts::FRAC_PI_2,
            ..Default::default()
        };
        let keys = BTreeSet::from([KeyCode::KeyW]);
        assert_eq!(camera.movement(&keys).unwrap().x, 1.);
        camera.yaw = 0.;
        assert_eq!(camera.movement(&keys).unwrap().y, -SIN);
        assert!(
            camera
                .movement(&BTreeSet::from([KeyCode::KeyW, KeyCode::KeyS]))
                .is_none()
        );
    }
}

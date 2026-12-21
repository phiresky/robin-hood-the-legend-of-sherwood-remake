//! Optional native presentation of the current mission.
mod animation;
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
    map: String,
    target: View,
    progress: f32,
    last_present: Option<std::time::Instant>,
    drag: bool,
    camera: Camera,
    scene: Option<Box<Scene>>,
    // Keep picking in sync with the last frame presented to the player.
    projection: Option<(Mat4, [u32; 2])>,
    people: Vec<Vec3>,
}

#[derive(Default, Clone, Copy, PartialEq, serde::Serialize, serde::Deserialize)]
enum View {
    #[default]
    Flat,
    Isometric,
    Follow,
}

impl View {
    fn target(self) -> f32 {
        match self {
            Self::Flat => 0.,
            Self::Isometric => 1.,
            Self::Follow => 2.,
        }
    }
}
fn smooth(t: f32) -> f32 {
    let t = t.clamp(0., 1.);
    t * t * (3. - 2. * t)
}

// Keep the focus plane at clip w=1 in both projections, so interpolation
// changes perspective continuously without a sudden change in scale.
fn projection(size: [u32; 2], half_height: f32, distance: f32, blend: f32) -> Mat4 {
    use glam::camera::rh::proj::directx::{orthographic, perspective};
    let aspect = size[0] as f32 / size[1] as f32;
    let x = half_height * aspect;
    let ortho = orthographic(-x, x, -half_height, half_height, 2., 6500.);
    let perspective = perspective(2. * (half_height / distance).atan(), aspect, 2., 6500.);
    ortho * (1. - blend) + perspective * (blend / distance)
}

fn iso_focus(viewport: &crate::host::ViewportState, size: [u32; 2], height: f32) -> Vec3 {
    let pos = viewport.view_position;
    let zoom = viewport.zoom_factor;
    Vec3::new(
        pos.x + size[0] as f32 / (2. * zoom),
        height,
        (pos.y + size[1] as f32 / (2. * zoom) + height * COS) / SIN,
    )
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
    // Choose once on entry, leaving subsequent orbit control to the player.
    // Edge spawns need a view into the level. Test both the eye and the
    // legs so low cover cannot obscure the whole character on entry.
    fn frame_spawn(
        &mut self,
        focus: Vec3,
        center: Vec3,
        mut trace: impl FnMut(Vec3, Vec3, f32) -> f32,
    ) {
        let inward = (center - focus).with_y(0.).normalize_or_zero();
        let base = if inward == Vec3::ZERO {
            self.yaw
        } else {
            inward.x.atan2(-inward.z)
        };
        let mut best = f32::NEG_INFINITY;
        for step in [0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6] {
            let yaw = base + step as f32 * std::f32::consts::FRAC_PI_6;
            let forward = Vec3::new(yaw.sin(), 0., -yaw.cos());
            let back = Vec3::Y * self.pitch.sin() - forward * self.pitch.cos();
            let length = self.distance + 5.;
            let clearance = trace(focus, back, length) / length;
            let feet = focus - Vec3::Y * 31.;
            let to_eye = focus + back * self.distance - feet;
            let visible = trace(feet, to_eye.normalize(), to_eye.length()) / to_eye.length();
            let ahead = trace(focus, forward, 220.) / 220.;
            let score = 3. * clearance.min(visible) + forward.dot(inward) + ahead;
            if score > best {
                best = score;
                self.yaw = yaw;
            }
            if score >= 4.95 {
                break;
            }
        }
    }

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
    pub(crate) fn for_map(name: &str) -> Self {
        Self {
            map: name.to_ascii_lowercase(),
            ..Self::default()
        }
    }

    pub(crate) fn needs_terrain(&self) -> bool {
        self.active() && self.scene.is_none()
    }

    pub(crate) fn pick(
        &self,
        point: robin_engine::coordinates::ScreenPoint,
    ) -> Option<robin_engine::coordinates::MapPoint> {
        let (inverse, [w, h]) = self.projection?;
        let ndc = Vec3::new(
            point.x * 2. / w as f32 - 1.,
            1. - point.y * 2. / h as f32,
            0.5,
        );
        let eye = inverse.project_point3(ndc.with_z(0.));
        let ray = (inverse.project_point3(ndc.with_z(0.99)) - eye).normalize();
        let mut depth = self.scene.as_ref()?.raycast(eye, ray, 6500., true);
        let mut hit = (depth < 6500.).then_some(eye + ray * depth);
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
        self.target != View::Flat || self.progress > 0.
    }
    pub(crate) fn following(&self) -> bool {
        self.target == View::Follow
    }
    fn reset(&mut self) {
        self.target = View::Flat;
        self.progress = 0.;
        self.last_present = None;
        self.projection = None;
    }
    pub(crate) fn input(
        &mut self,
        toggle: bool,
        events: &mut Vec<GameEvent>,
        keys: &BTreeSet<KeyCode>,
        game: &PresentationView<'_>,
        seat: PlayerId,
    ) -> Option<PlayerCommand> {
        if toggle {
            let desired =
                if keys.contains(&KeyCode::ShiftLeft) || keys.contains(&KeyCode::ShiftRight) {
                    View::Isometric
                } else {
                    View::Follow
                };
            self.target = if self.target == desired {
                View::Flat
            } else {
                desired
            };
            self.drag = false;
        }
        if self.target == View::Flat {
            return None;
        }
        let orbit = self.following();
        let c = &mut self.camera;
        if orbit {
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
        }
        let movement = Camera {
            yaw: c.yaw * smooth(self.progress - 1.),
            ..Default::default()
        };
        let id = *game
            .hero_selection(seat)
            .first()
            .or_else(|| game.pc_ids().first())?;
        Some(PlayerCommand::DirectMove {
            actors: vec![id],
            direction: movement.movement(keys)?,
            running: keys.contains(&KeyCode::ShiftLeft) || keys.contains(&KeyCode::ShiftRight),
        })
    }

    pub(crate) fn render(
        &mut self,
        gpu: &GpuContext,
        terrain: Option<wgpu::TextureView>,
        game: &PresentationView<'_>,
        assets: &LevelAssets,
        seat: PlayerId,
        size: [u32; 2],
        viewport: &crate::host::ViewportState,
    ) -> Option<(wgpu::TextureView, f32)> {
        if !self.active() || size.contains(&0) {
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
            match Scene::load(gpu, &self.map, terrain) {
                Ok(scene) => {
                    let size = viewport.level_size;
                    let center = Vec3::new(size.x * 0.5, 0., size.y * 0.5 / SIN);
                    self.camera
                        .frame_spawn(focus, center, |origin, dir, limit| {
                            scene.raycast(origin, dir, limit, false)
                        });
                    self.scene = Some(Box::new(scene));
                }
                Err(err) => {
                    eprintln!("Cannot load 3D assets for {}: {err}", self.map);
                    self.reset();
                    return None;
                }
            }
        }
        let now = std::time::Instant::now();
        let dt = self
            .last_present
            .replace(now)
            .map_or(0., |last| now.duration_since(last).as_secs_f32().min(0.12));
        let remaining = self.target.target() - self.progress;
        let rate = if self.progress < 1. || (self.progress == 1. && remaining < 0.) {
            4.5
        } else {
            1.35
        };
        self.progress += remaining.clamp(-dt * rate, dt * rate);
        if self.progress <= 0. && self.target == View::Flat {
            self.reset();
            return None;
        }
        let opacity = smooth(self.progress);
        let t = smooth(self.progress - 1.);
        let scene = self.scene.as_mut()?;
        let c = &self.camera;
        let focus = iso_focus(viewport, size, focus.y).lerp(focus, t);
        let pitch = 35f32.to_radians() * (1. - t) + c.pitch * t;
        let yaw =
            (c.yaw + std::f32::consts::PI).rem_euclid(std::f32::consts::TAU) - std::f32::consts::PI;
        let back = Vec3::new(
            -(yaw * t).sin() * pitch.cos(),
            pitch.sin(),
            (yaw * t).cos() * pitch.cos(),
        );
        let follow = if t > 0. {
            let dir = Vec3::Y * c.pitch.sin() - c.forward() * c.pitch.cos();
            (scene.raycast(focus, dir, c.distance + 5., false) - 5.).max(32.)
        } else {
            c.distance
        };
        let distance = 2100. * (follow / 2100.).powf(t);
        let half = size[1] as f32 / (2. * viewport.zoom_factor);
        let height = half * (follow * 0.47_f32.tan() / half).powf(t);
        let eye = focus + back * distance;
        let view = projection(size, height, distance, t)
            * glam::camera::rh::view::look_at_mat4(eye, focus, Vec3::Y);
        let mut actors = vec![];
        self.projection = Some((view.inverse(), size));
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
            if p.distance(focus) > 1700. + 2. * height {
                continue;
            }
            self.people.push(p);
            let (bank, action, frame, fraction) = animation::sample(e, assets);
            let rotation = std::f32::consts::PI * (1. - e.element_data().direction() as f32 / 8.);
            let transform = Mat4::from_translation(p)
                * Mat4::from_rotation_y(rotation)
                * Mat4::from_scale(Vec3::splat(31.5));
            actors.push(scene::Actor {
                bank,
                action,
                frame,
                fraction,
                transform,
            });
        }
        match scene.draw(gpu, size, view, eye, focus, t, &actors) {
            Ok(texture) => Some((texture, opacity)),
            Err(error) => {
                eprintln!("Cannot draw campaign cast: {error}");
                self.reset();
                None
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn isometric_projection_matches_scrolled_sprite_map() {
        use robin_engine::coordinates::MapPoint;
        let mut viewport = crate::host::ViewportState::new(1024., 768.);
        viewport.view_position = MapPoint::new(1432., 908.);
        viewport.zoom_factor = 1.35;
        let size = [1024, 768];
        let focus = iso_focus(&viewport, size, 269.);
        let eye = focus + Vec3::new(0., SIN, COS) * 2100.;
        let view = projection(size, 384. / viewport.zoom_factor, 2100., 0.)
            * glam::camera::rh::view::look_at_mat4(eye, focus, Vec3::Y);
        for (x, y, z) in [
            (1937., 1604., 220.),
            (1800., 1200., 0.),
            (1655., 1520., 312.),
        ] {
            let projected = view.project_point3(Vec3::new(x, z / COS, y / SIN));
            let expected = viewport.map_to_screen_unclamped(MapPoint::new(x, y - z));
            assert!(((1. + projected.x) * 512. - expected.x).abs() < 0.01);
            assert!(((1. - projected.y) * 384. - expected.y).abs() < 0.01);
        }
    }
    #[test]
    fn initial_view_faces_inland_and_avoids_cover() {
        let mut camera = Camera::default();
        let focus = Vec3::new(990., 39., 500.);
        let center = Vec3::new(500., 0., 500.);
        camera.frame_spawn(focus, center, |_, _, limit| limit);
        assert!(camera.forward().x < -0.99);
        camera.frame_spawn(
            focus,
            center,
            |_, dir, limit| {
                if dir.x > 0.9 { 15. } else { limit }
            },
        );
        assert!(camera.forward().x < 0.);
        assert!(camera.forward().z.abs() > 0.4);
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

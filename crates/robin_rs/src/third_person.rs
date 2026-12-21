//! Optional native presentation of the current mission.
mod animation;
mod scene;
use crate::{gfx_types::GameEvent, window::GpuContext};
use glam::{Mat4, Vec3};
use robin_engine::{
    coordinates::{MapPoint, MapVec, ScreenPoint},
    engine::{LevelAssets, PresentationView},
    player_command::{PlayerCommand, PlayerId},
};
use scene::Scene;
use std::collections::BTreeSet;
use winit::keyboard::KeyCode;

// Undo the editor's 35-degree isometric projection before orbiting the camera.
const SIN: f32 = 0.57357645;
const COS: f32 = 0.81915206;
pub(crate) type Billboard = (
    robin_engine::coordinates::WorldPoint3D,
    wgpu::TextureView,
    crate::gfx_types::Rect,
);

#[derive(Default)]
pub(crate) struct Mode {
    map: String,
    target: View,
    progress: f32,
    last_present: Option<std::time::Instant>,
    free_pointer: bool,
    combat_pointer: bool,
    auto_follow: bool,
    manual_hold: f32,
    last_focus: Option<Vec3>,
    camera: Camera,
    scene: Option<Box<Scene>>,
    loading: Option<std::thread::JoinHandle<Result<Box<Scene>, String>>>,
    // Keep picking in sync with the last frame presented to the player.
    projection: Option<(Mat4, Mat4, [u32; 2])>,
    people: Vec<scene::Actor>,
    pointer: Option<(ScreenPoint, Option<MapPoint>)>,
    bow_order: Option<(PlayerId, Vec<robin_engine::element::EntityId>)>,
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
    // Keep both the shoulder pivot and the eye on the hero's side of
    // nearby walls. Drop the offset in narrow passages.
    fn placement(&self, focus: Vec3, mut trace: impl FnMut(Vec3, Vec3, f32) -> f32) -> (Vec3, f32) {
        let right = self.forward().cross(Vec3::Y);
        let back = Vec3::Y * self.pitch.sin() - self.forward() * self.pitch.cos();
        let clearance = (trace(focus, right, 23.) - 5.).max(0.);
        let shoulder = right * clearance;
        let length = (trace(focus + shoulder, back, self.distance + 5.) - 5.).max(4.);
        let to_eye = shoulder + back * length;
        if length >= 65.
            && trace(focus, to_eye.normalize(), to_eye.length()) >= to_eye.length() - 0.1
        {
            return (shoulder, length);
        }
        (
            Vec3::ZERO,
            (trace(focus, back, self.distance + 5.) - 5.).max(4.),
        )
    }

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

    fn align_to(&mut self, direction: i16, dt: f32) {
        let target = direction as f32 * std::f32::consts::FRAC_PI_8;
        let delta = wrap_yaw(target - self.yaw);
        let turn = delta * (1. - (-2.0 * dt).exp());
        self.yaw = wrap_yaw(self.yaw + turn.clamp(-1.3 * dt, 1.3 * dt));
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

fn wrap_yaw(angle: f32) -> f32 {
    (angle + std::f32::consts::PI).rem_euclid(std::f32::consts::TAU) - std::f32::consts::PI
}

impl Mode {
    pub(crate) fn project(
        &self,
        point: robin_engine::coordinates::WorldPoint3D,
    ) -> Option<(robin_engine::coordinates::ScreenPoint, f32)> {
        let (view, _, [w, h]) = self.projection?;
        let clip = view * Vec3::new(point.x, point.z / COS, point.y / SIN).extend(1.);
        if clip.w <= 0. || clip.z < 0. || clip.z > clip.w {
            return None;
        }
        let scale = view.row(0).truncate().length() * w as f32 * 0.5 / clip.w;
        Some((
            robin_engine::coordinates::ScreenPoint::new(
                (1. + clip.x / clip.w) * w as f32 * 0.5,
                (1. - clip.y / clip.w) * h as f32 * 0.5,
            ),
            scale,
        ))
    }

    pub(crate) fn visible(&self, point: robin_engine::coordinates::WorldPoint3D) -> bool {
        let Some((view, inverse, _)) = self.projection else {
            return false;
        };
        let Some(scene) = self.scene.as_ref() else {
            return false;
        };
        let target = Vec3::new(point.x, point.z / COS, point.y / SIN);
        let origin = inverse.project_point3(view.project_point3(target).with_z(0.));
        let delta = target - origin;
        let limit = (delta.length() - 1.).max(0.);
        scene.raycast(origin, delta.normalize_or_zero(), limit, true) >= limit
    }

    pub(crate) fn listener(
        &self,
        game: &PresentationView<'_>,
        seat: PlayerId,
    ) -> Option<(robin_engine::coordinates::MapPoint, f32, f32)> {
        let weight = smooth(self.progress - 1.);
        if weight == 0. {
            return None;
        }
        let id = game
            .hero_selection(seat)
            .first()
            .or_else(|| game.pc_ids().first())?;
        let point = game.get_entity(*id)?.element_data().position_map();
        Some((point, weight, wrap_yaw(self.camera.yaw) * weight))
    }

    pub(crate) fn mouse_look(&self) -> bool {
        self.following() && !self.free_pointer && !self.combat_pointer
    }

    pub(crate) fn combat_input(&mut self, fighting: bool, dragging: bool) {
        let active = fighting || (self.combat_pointer && dragging);
        if self.combat_pointer != active {
            self.free_pointer = false;
            self.manual_hold = 1.2;
        }
        self.combat_pointer = active;
    }

    pub(crate) fn pointer_input(
        &mut self,
        events: &mut Vec<GameEvent>,
        raw: Option<(f64, f64)>,
        center: (i32, i32),
    ) {
        if self.combat_pointer {
            return;
        }
        let mut relative = (0., 0.);
        let mut changed = false;
        events.retain_mut(|event| {
            match event {
                GameEvent::MouseDown(_, _, 2, _) | GameEvent::MouseUp(_, _, 2) => {
                    self.free_pointer = matches!(event, GameEvent::MouseDown(..));
                    changed = true;
                    return false;
                }
                GameEvent::WindowFocusChanged(_) => {
                    self.free_pointer = false;
                    changed = true;
                }
                GameEvent::MouseMove { xrel, yrel, .. } if !self.free_pointer => {
                    relative.0 += *xrel as f64;
                    relative.1 += *yrel as f64;
                    return false;
                }
                GameEvent::MouseDown(x, y, ..) | GameEvent::MouseUp(x, y, _)
                    if !self.free_pointer =>
                {
                    (*x, *y) = center;
                }
                _ => {}
            }
            true
        });
        if self.free_pointer {
            return;
        }
        let (dx, dy) = raw.unwrap_or(relative);
        if !changed && (dx != 0. || dy != 0.) {
            self.camera.yaw = wrap_yaw(self.camera.yaw + dx as f32 * 0.004);
            self.camera.pitch = (self.camera.pitch + dy as f32 * 0.003).clamp(-0.15, 1.15);
            self.manual_hold = 1.2;
        }
        events.push(GameEvent::MouseMove {
            x: center.0,
            y: center.1,
            xrel: 0,
            yrel: 0,
        });
    }

    pub(crate) fn for_map(name: &str) -> Self {
        Self {
            map: name.to_ascii_lowercase(),
            ..Self::default()
        }
    }

    pub(crate) fn needs_terrain(&self) -> bool {
        self.target != View::Flat && self.scene.is_none() && self.loading.is_none()
    }

    fn ray(&self, point: ScreenPoint) -> Option<(Vec3, Vec3)> {
        let (_, inverse, [w, h]) = self.projection?;
        let ndc = Vec3::new(
            point.x * 2. / w as f32 - 1.,
            1. - point.y * 2. / h as f32,
            0.,
        );
        let eye = inverse.project_point3(ndc);
        Some((
            eye,
            (inverse.project_point3(ndc.with_z(0.99)) - eye).normalize(),
        ))
    }

    pub(crate) fn update_pointer(
        &mut self,
        point: ScreenPoint,
        engine: &robin_engine::engine::Engine,
        assets: &LevelAssets,
        seat: PlayerId,
        order: &[robin_engine::element::EntityId],
    ) -> Option<MapPoint> {
        self.pointer = None;
        self.bow_order = (engine.selected_action_for_seat(seat)
            == robin_engine::profiles::Action::Bow
            || engine.planned_action_for_seat(seat) == robin_engine::profiles::Action::Bow)
            .then(|| (seat, order.to_vec()));
        let hit = self.pick(point, engine, assets);
        self.pointer = Some((point, hit));
        hit
    }

    pub(crate) fn pick(
        &self,
        point: ScreenPoint,
        engine: &robin_engine::engine::Engine,
        assets: &LevelAssets,
    ) -> Option<MapPoint> {
        if let Some((cached, hit)) = self.pointer
            && cached == point
        {
            return hit;
        }
        let (eye, ray) = self.ray(point)?;
        let scene = self.scene.as_ref()?;
        let mut depth = scene.raycast(eye, ray, 6500., true);
        let mut target = None;
        for actor in &self.people {
            let t = scene.actor_hit(actor, eye, ray, depth);
            if t < depth {
                target = Some(actor.id);
                depth = t;
            }
        }
        // A 2D overlap can reverse the camera's depth order. Check that the
        // command resolver will pick the same actor before offering a shot.
        let bow_target = |p| {
            self.bow_order.as_ref().and_then(|(seat, order)| {
                engine.find_focusable_entity_for_seat(
                    *seat,
                    assets,
                    order,
                    p,
                    robin_engine::element::Focus::Bow,
                )
            })
        };
        if let Some(id) = target {
            // The simulation still tests the active sprite mask. Find a solid
            // pixel on the chosen actor, including crouching and prone poses.
            let entity = engine.get_entity(id)?;
            let pos = entity.sprite_visual_map_position();
            for dy in [20., 15., 25., 10., 30., 5., 35., 0.] {
                for dx in [0., -4., 4., -8., 8.] {
                    let p = MapPoint::new(pos.x + dx, pos.y - dy);
                    if engine.is_point_on_sprite(assets, entity, p, entity.element_data().blipped)
                        && bow_target(p).is_none_or(|resolved| resolved == id)
                    {
                        return Some(p);
                    }
                }
            }
            return None;
        }
        let p = eye + ray * depth;
        let map = MapPoint::new(p.x, p.z * SIN - p.y * COS);
        if depth >= 6500.
            || bow_target(map).is_some_and(|id| engine.get_entity(id).is_some_and(|e| e.is_human()))
        {
            return None;
        }
        Some(map)
    }
    pub(crate) fn active(&self) -> bool {
        self.scene.is_some() && (self.target != View::Flat || self.progress > 0.)
    }
    pub(crate) fn following(&self) -> bool {
        self.scene.is_some() && self.target == View::Follow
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
            if self.target == View::Flat
                && self.scene.is_none()
                && !scene::cast_installed(&scene::data_dir())
            {
                return None;
            }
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
            self.free_pointer = false;
            self.combat_pointer = false;
            self.manual_hold = 0.6;
            self.last_focus = None;
        }
        if self.target == View::Flat || self.scene.is_none() {
            return None;
        }
        let orbit = self.following();
        let c = &mut self.camera;
        if orbit {
            events.retain(|e| {
                match *e {
                    GameEvent::MouseWheel(delta) => {
                        c.distance = (c.distance - delta as f32 * 12.).clamp(68., 350.)
                    }
                    _ => return true,
                }
                false
            });
            c.pitch = c.pitch.clamp(-0.15, 1.15);
        }
        // Steering from a camera-relative sideways/backward command must
        // not turn that same command into an endless circle.
        self.auto_follow = orbit
            && !self.combat_pointer
            && !self.free_pointer
            && ![KeyCode::KeyA, KeyCode::KeyD, KeyCode::KeyS]
                .iter()
                .any(|key| keys.contains(key));
        let movement = Camera {
            yaw: wrap_yaw(c.yaw) * smooth(self.progress - 1.),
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
        icons: &[Billboard],
        marks: &crate::markers::SelectionMarkRenderer,
        mark_frame: u16,
    ) -> Option<(wgpu::TextureView, f32)> {
        if (self.target == View::Flat && self.progress <= 0.) || size.contains(&0) {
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
            // Until the worker finishes, keep rendering and accepting input
            // in the tactical view. A second toggle cancels the transition.
            if self.loading.is_none() {
                let gpu = gpu.clone();
                let map = self.map.clone();
                self.loading = Some(std::thread::spawn(move || {
                    let start = std::time::Instant::now();
                    let scene = Scene::load(&gpu, &map, terrain).map_err(|e| e.to_string())?;
                    tracing::info!(
                        map,
                        elapsed_ms = start.elapsed().as_millis(),
                        "3D exterior ready"
                    );
                    Ok(Box::new(scene))
                }));
                return None;
            }
            if !self.loading.as_ref()?.is_finished() {
                return None;
            }
            match self
                .loading
                .take()?
                .join()
                .unwrap_or_else(|_| Err("3D worker panicked".into()))
            {
                Ok(scene) => {
                    let size = viewport.level_size;
                    let center = Vec3::new(size.x * 0.5, 0., size.y * 0.5 / SIN);
                    self.camera
                        .frame_spawn(focus, center, |origin, dir, limit| {
                            scene.raycast(origin, dir, limit, false)
                        });
                    self.scene = Some(scene);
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
        let moving = self
            .last_focus
            .replace(focus)
            .is_some_and(|last| last.distance_squared(focus) > 0.0001);
        self.manual_hold = (self.manual_hold - dt).max(0.);
        if moving && self.auto_follow && self.manual_hold == 0. && t >= 1. {
            self.camera
                .align_to(game.get_entity(id)?.element_data().direction(), dt);
        }
        let scene = self.scene.as_mut()?;
        let trace = |origin, dir, limit| scene.raycast(origin, dir, limit, false);
        let (mut shoulder, mut follow) = if t > 0. {
            self.camera.placement(focus, trace)
        } else {
            (Vec3::ZERO, self.camera.distance)
        };
        // The hero may have moved against a wall since the last orbit.
        // Recover an open angle before leaving the tactical projection.
        if self.target == View::Follow
            && follow < 48.
            && (t < 1. || (!self.combat_pointer && self.manual_hold == 0.))
        {
            let old = self.camera.yaw;
            let center = focus + self.camera.forward() * 100.;
            self.camera.frame_spawn(focus, center, trace);
            let open = self.camera.placement(focus, trace);
            if open.1 > follow + 10. {
                (shoulder, follow) = open;
            } else {
                self.camera.yaw = old;
            }
        }
        let c = &self.camera;
        let focus = iso_focus(viewport, size, focus.y).lerp(focus + shoulder, t);
        let pitch = 35f32.to_radians() * (1. - t) + c.pitch * t;
        let yaw = wrap_yaw(c.yaw);
        let back = Vec3::new(
            -(yaw * t).sin() * pitch.cos(),
            pitch.sin(),
            (yaw * t).cos() * pitch.cos(),
        );
        let distance = 2100. * (follow / 2100.).powf(t);
        let half = size[1] as f32 / (2. * viewport.zoom_factor);
        let height = half * (follow * 0.47_f32.tan() / half).powf(t);
        let eye = focus + back * distance;
        let view = projection(size, height, distance, t)
            * glam::camera::rh::view::look_at_mat4(eye, focus, Vec3::Y);
        let mut actors = vec![];
        self.projection = Some((view, view.inverse(), size));
        self.pointer = None;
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
            let (bank, action, frame, fraction) = animation::sample(e, assets);
            let rotation = std::f32::consts::PI * (1. - e.element_data().direction() as f32 / 8.);
            let transform = Mat4::from_translation(p)
                * Mat4::from_rotation_y(rotation)
                * Mat4::from_scale(Vec3::splat(31.5));
            actors.push(scene::Actor {
                id: actor,
                bank,
                action,
                frame,
                fraction,
                transform,
            });
        }
        let mut rings = Vec::new();
        let mut marked = std::collections::HashSet::new();
        for &hero in game
            .hero_selection(seat)
            .iter()
            .chain(game.tactical_selection(seat))
        {
            if !game.pc_draws_selection_mark(hero) {
                continue;
            }
            if let Some(p) = pos(hero)
                && marked.insert(hero)
            {
                rings.push((p, false));
            }
            if let Some(human) = game.get_entity(hero).and_then(|e| e.human_data()) {
                for &enemy in &human.opponents {
                    if game.fog_entity_visible(enemy)
                        && actors.iter().any(|a| a.id == enemy)
                        && let Some(p) = pos(enemy)
                        && marked.insert(enemy)
                    {
                        rings.push((p, true));
                    }
                }
            }
        }
        match scene.draw(
            gpu, size, view, eye, focus, t, &actors, &rings, icons, marks, mark_frame,
        ) {
            Ok(texture) => {
                if self.mouse_look() {
                    actors.retain(|a| a.id != id);
                }
                self.people = actors;
                Some((texture, opacity))
            }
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
    fn raw_motion_and_free_pointer_do_not_double_turn() {
        let mut mode = Mode::default();
        mode.camera.yaw = 0.;
        let mut events = vec![GameEvent::MouseMove {
            x: 20,
            y: 12,
            xrel: 20,
            yrel: 12,
        }];
        mode.pointer_input(&mut events, Some((25., 0.)), (512, 384));
        assert!((mode.camera.yaw - 0.1).abs() < 0.0001);
        assert!(matches!(
            events.as_slice(),
            [GameEvent::MouseMove { x: 512, y: 384, .. }]
        ));
        mode.pointer_input(
            &mut vec![GameEvent::MouseDown(10, 20, 2, 1)],
            Some((50., 0.)),
            (512, 384),
        );
        assert!(mode.free_pointer);
        assert!((mode.camera.yaw - 0.1).abs() < 0.0001);
        mode.pointer_input(&mut vec![GameEvent::MouseUp(10, 20, 2)], None, (512, 384));
        assert!(!mode.free_pointer);
    }

    #[test]
    fn follow_takes_short_turn_across_north() {
        let mut c = Camera {
            yaw: -0.1,
            ..Default::default()
        };
        c.align_to(0, 0.1);
        assert!(c.yaw > -0.1 && c.yaw < 0.);
    }

    #[test]
    fn ray_passes_through_projected_target_during_transition() {
        let size = [1024, 768];
        let target = Vec3::new(230., 36., 175.);
        for t in [0., 0.5, 1.] {
            let view = projection(size, 90., 180., t)
                * glam::camera::rh::view::look_at_mat4(
                    Vec3::new(100., 100., 300.),
                    Vec3::new(200., 40., 200.),
                    Vec3::Y,
                );
            let mode = Mode {
                projection: Some((view, view.inverse(), size)),
                ..Default::default()
            };
            let (screen, _) = mode
                .project(robin_engine::coordinates::WorldPoint3D {
                    x: target.x,
                    y: target.z * SIN,
                    z: target.y * COS,
                })
                .unwrap();
            let (origin, dir) = mode.ray(screen).unwrap();
            assert!((target - origin).cross(dir).length() < 0.01);
        }
    }

    #[test]
    fn sword_gesture_preserves_pointer_path_until_release() {
        let mut mode = Mode::default();
        mode.combat_input(true, false);
        let mut path = vec![
            GameEvent::MouseDown(100, 300, 1, 1),
            GameEvent::MouseMove {
                x: 400,
                y: 220,
                xrel: 300,
                yrel: -80,
            },
        ];
        let yaw = mode.camera.yaw;
        mode.pointer_input(&mut path, Some((300., -80.)), (512, 384));
        assert_eq!(mode.camera.yaw, yaw);
        assert!(matches!(
            path.as_slice(),
            [
                GameEvent::MouseDown(100, 300, 1, 1),
                GameEvent::MouseMove { x: 400, y: 220, .. }
            ]
        ));
        mode.combat_input(false, true);
        assert!(mode.combat_pointer);
        mode.combat_input(false, false);
        assert!(!mode.combat_pointer);
    }

    #[test]
    fn gate_wall_limits_both_shoulder_and_eye() {
        let camera = Camera {
            yaw: 0.,
            pitch: 0.,
            ..Default::default()
        };
        let (offset, length) = camera.placement(Vec3::ZERO, |_, dir, max| {
            if dir.x > 0.99 {
                8.
            } else if dir.z > 0.99 {
                17.
            } else {
                max
            }
        });
        assert_eq!(offset, Vec3::ZERO);
        assert_eq!(length, 12.);
        let (offset, length) = camera.placement(
            Vec3::ZERO,
            |_, dir, max| if dir.x > 0.99 { 8. } else { max },
        );
        assert_eq!(offset.x, 3.);
        assert_eq!(length, camera.distance);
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

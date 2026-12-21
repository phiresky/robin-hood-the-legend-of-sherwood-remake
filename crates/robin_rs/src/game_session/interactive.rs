//! Focused owners for the native mission driver's process resources.
//!
//! These values deliberately do not implement serde. They own GPU, window,
//! input-device, resource-cache, and widget objects whose lifetime is one
//! interactive process session; deterministic persistence remains in the
//! engine snapshot owned by [`super::runtime::MissionWorld`].

use super::debriefing::LostSherwoodGateState;
use super::modal_state::ActiveModal;
use super::render::RenderContext;
use super::runtime::MissionRuntime;
use super::setup::{
    LoadedInteractiveResources, MissionSprites, load_mission_sprites, setup_input_and_camera,
};
use super::sherwood_flow::SherwoodCampaignFlow;
use super::terminal_debriefing::TerminalDebriefingState;
use super::tick::tick_audio;
use super::ui_task_state::ActiveUiTask;
use crate::audio_backend::PlatformAudioBackend;
use crate::console_overlay::ConsoleOverlay;
use crate::corner_hud::{CornerButtonSprites, CornerHudLayout, CornerTooltipTracker};
use crate::game::Game;
use crate::host::Host;
use crate::hud_text::HudFonts;
use crate::ingame_menu::{IngameMenuResources, PauseMenu};
use crate::input::ThreadedInput;
use crate::input_translator::InputTranslator;
use crate::menu::CampaignMapState;
use crate::renderer::Renderer;
use crate::sherwood_hud::{
    SherwoodButtonEnable, SherwoodButtonSprites, SherwoodHudLayout, SherwoodTooltipTracker,
};
use crate::stature_hud::{StatureHudLayout, StatureSprites, StatureTooltipTracker};
use crate::ui_panel::{BlazonTooltipTracker, PcActionTooltipTracker, RequirementsTooltipTracker};
use crate::zoom_hud::{ZoomButtonSprites, ZoomHudLayout, ZoomTooltipTracker};
use robin_assets::res_descr::LevelDescriptors;
use robin_assets::resource_manager::ResourceManager;
use robin_engine::coordinates::ScreenBBox;
use robin_engine::engine::{
    Engine, PresentationEngine, PresentationView, SpatialPresentationSnapshot,
};
use robin_engine::graphic_config::TextureScaleMode;
use robin_engine::profiles::MissionLocation;
use robin_engine::sound_cache::SampleLoader;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// Raw input state and the mission-specific action translator.
pub(super) struct MissionInput {
    // Outer None selects the flat viewport. An empty 3D ray must stay empty.
    pub(super) camera_hit: Option<Option<robin_engine::coordinates::MapPoint>>,
    pub(super) threaded: ThreadedInput,
    pub(super) translator: InputTranslator,
    pub(super) replay_drag: Option<robin_engine::coordinates::ScreenPoint>,
}

impl MissionInput {
    pub(super) fn new(threaded: ThreadedInput, translator: InputTranslator) -> Self {
        Self {
            camera_hit: None,
            threaded,
            translator,
            replay_drag: None,
        }
    }

    /// Resize viewport geometry without interrupting held keys or session bindings.
    pub(super) fn resize(&mut self, width: u32, height: u32) {
        let width = width as f32;
        let height = height as f32;
        self.threaded
            .set_clipping(ScreenBBox::from_coords(0.0, 0.0, width, height));
        self.translator.screen_width = width;
        self.translator.screen_height = height;
        self.translator.install_hud_dead_zones();
    }

    pub(super) fn reset_after_modal(&mut self, host: &mut Host) {
        self.replay_drag = None;
        host.frontend
            .reset_interaction(crate::host::InteractionReset::ModalClosed);
        self.threaded.reset_input_state();
        self.translator.reset_state();
        self.threaded.queue_mouse_motion_resync();
    }

    pub(super) fn reset_after_engine_request(&mut self, host: &mut Host) {
        self.replay_drag = None;
        host.frontend
            .reset_interaction(crate::host::InteractionReset::EngineRequested);
        self.threaded.reset_input_state();
        self.translator.reset_state();
    }
}

/// Native audio device plus mission-lifetime sample source and RNG.
pub(super) struct MissionAudio {
    replay_music_paused: bool,
    pub(super) backend: Option<PlatformAudioBackend>,
    pub(super) sample_loader: Box<SampleLoader>,
    pub(super) sound_rng: fastrand::Rng,
}

impl MissionAudio {
    pub(super) fn new(
        backend: Option<PlatformAudioBackend>,
        sample_loader: Box<SampleLoader>,
        sound_rng: fastrand::Rng,
    ) -> Self {
        Self {
            backend,
            sample_loader,
            sound_rng,
            replay_music_paused: false,
        }
    }

    pub(super) fn pause_replay_music(&mut self, paused: bool) {
        use crate::sound::AudioBackend;
        if let Some(backend) = self.backend.as_mut() {
            if paused {
                // Also pause tracks replaced by this frame's music transition.
                backend.pause_music();
            } else if self.replay_music_paused {
                backend.resume_music();
            }
        }
        self.replay_music_paused = paused;
    }

    pub(super) fn tick(
        &mut self,
        engine: &robin_engine::engine::Engine,
        audio: &mut crate::host::HostAudio,
        viewport: &crate::host::ViewportState,
        assets: &robin_engine::engine::LevelAssets,
        playing_back: bool,
    ) -> Option<robin_engine::engine::SoundBoundary> {
        if let Some(backend) = self.backend.as_mut() {
            return tick_audio(
                engine,
                audio,
                viewport,
                backend,
                &*self.sample_loader,
                &mut self.sound_rng,
                assets,
                playing_back,
            );
        }
        None
    }
}

/// Resource archives and decoded UI data shared by presentation and modals.
pub(super) struct MissionResources {
    pub(super) text: ResourceManager,
    pub(super) cursor: ResourceManager,
    pub(super) level_descriptors: Option<LevelDescriptors>,
    pub(super) hud_fonts: Option<HudFonts>,
    pub(super) short_briefing_strings: HashMap<u32, String>,
    pub(super) menu: Option<IngameMenuResources>,
}

/// Stateful menus and overlays which survive across interactive frames.
pub(super) struct MissionUi {
    pub(super) pause_menu: Option<PauseMenu>,
    pub(super) active_ui_task: Option<ActiveUiTask>,
    pub(super) pending_load_errors: std::collections::VecDeque<String>,
    pub(super) active_modal: Option<ActiveModal>,
    pub(super) console_overlay: ConsoleOverlay,
    pub(super) campaign_map: CampaignMapState,
    pub(super) sherwood_campaign_flow: Option<SherwoodCampaignFlow>,
    pub(super) terminal_debriefing: Option<TerminalDebriefingState>,
    pub(super) pending_terminal_debriefing:
        Option<super::terminal_debriefing::PendingTerminalDebriefing>,
    pub(super) lost_sherwood_gate: LostSherwoodGateState,
    pub(super) restart_allowed: bool,
}

impl MissionUi {
    pub(super) fn new(restart_allowed: bool) -> Self {
        Self {
            pause_menu: None,
            active_ui_task: None,
            pending_load_errors: Default::default(),
            active_modal: None,
            console_overlay: ConsoleOverlay::new(),
            // The map model itself is populated lazily when the overlay is
            // first raised, so this empty state always reflects live campaign
            // data rather than mission-bootstrap data.
            campaign_map: CampaignMapState::new(),
            sherwood_campaign_flow: None,
            terminal_debriefing: None,
            pending_terminal_debriefing: None,
            lost_sherwood_gate: LostSherwoodGateState::new(),
            restart_allowed,
        }
    }

    /// Close the pause surface before another blocking modal takes ownership.
    /// Session callbacks remain outside this component and resume sound/time
    /// immediately after this returns `true`.
    pub(super) fn close_pause(
        &mut self,
        host: &mut Host,
        input: &mut MissionInput,
        presentation: &mut MissionPresentation,
    ) -> bool {
        if self.pause_menu.take().is_none() {
            return false;
        }
        presentation.renderer.clear_frozen_scene();
        input.reset_after_modal(host);
        true
    }

    pub(super) fn terminal_flow_active(&self) -> bool {
        self.terminal_debriefing.is_some() || self.pending_terminal_debriefing.is_some()
    }

    pub(super) fn terminal_pauses_timeline(&self, multiplayer: bool) -> bool {
        // Shared terminal commands use delayed network frames. Keep that clock
        // running while the hourglass is stopped, until their echoes arrive.
        self.terminal_flow_active() && !multiplayer
    }
}

/// HUD textures, layouts, enable state, and hover trackers.
pub(super) struct MissionHud {
    pub(super) sherwood_enable: SherwoodButtonEnable,
    pub(super) sherwood_sprites: SherwoodButtonSprites,
    pub(super) sherwood_layout: SherwoodHudLayout,
    pub(super) zoom_sprites: ZoomButtonSprites,
    pub(super) zoom_layout: ZoomHudLayout,
    pub(super) zoom_tooltip: ZoomTooltipTracker,
    pub(super) corner_sprites: CornerButtonSprites,
    pub(super) corner_layout: CornerHudLayout,
    pub(super) corner_tooltip: CornerTooltipTracker,
    pub(super) stature_sprites: StatureSprites,
    pub(super) stature_layout: StatureHudLayout,
    pub(super) requirements_tooltip: RequirementsTooltipTracker,
    pub(super) blazon_tooltip: BlazonTooltipTracker,
    pub(super) stature_tooltip: StatureTooltipTracker,
    pub(super) sherwood_tooltip: SherwoodTooltipTracker,
    pub(super) pc_action_tooltip: PcActionTooltipTracker,
    pub(super) last_cursor_id: i32,
}

impl MissionHud {
    pub(super) fn resize(&mut self, width: u32, height: u32) {
        self.sherwood_layout =
            SherwoodHudLayout::for_resolution(width, height, &self.sherwood_sprites);
        self.zoom_layout = ZoomHudLayout::for_screen_width(width, &self.zoom_sprites);
        self.corner_layout = CornerHudLayout::for_resolution(width, height, &self.corner_sprites);
        self.stature_layout =
            StatureHudLayout::for_resolution(width, height, &self.stature_sprites);
    }
}

/// GPU renderer and renderer-side mission caches.
pub(super) struct MissionPresentation {
    pub(super) renderer: Renderer,
    pub(super) sprites: MissionSprites,
    ambience_backgrounds: Vec<(
        robin_engine::engine::Ambiance,
        robin_engine::engine::level_loading::PreDecodedBackground,
    )>,
    ambience_minimaps: Vec<(
        robin_engine::engine::Ambiance,
        robin_engine::engine::level_loading::PreDecodedMinimap,
    )>,
}

/// A presentation clock shared by fixed and intermediate renders.
#[derive(Debug, Default, serde::Serialize, serde::Deserialize)]
struct PresentationClock {
    next_us: Option<u64>,
    period_us: u64,
}

impl PresentationClock {
    fn reserve(&mut self, now_us: u64, period_us: u64) -> u64 {
        assert!(period_us > 0);
        let next = if self.period_us == period_us {
            self.next_us.unwrap_or(now_us)
        } else {
            now_us
        };
        // Keep modest CPU jitter off the sample clock. After a real stall,
        // skip expired slots rather than submitting them in a catch-up burst.
        let skipped = now_us.saturating_sub(next).saturating_add(period_us / 2) / period_us;
        let sample = next.saturating_add(skipped.saturating_mul(period_us));
        self.next_us = Some(sample.saturating_add(period_us));
        self.period_us = period_us;
        sample
    }
}

/// One fixed-tick-late, host-only presentation state. The working engine is
/// always a clone of the current authoritative tick: animation/gameplay state
/// remains at 25 Hz while only spatial transforms are sampled between the two
/// adjacent snapshots. It is never serialized into saves or rollback state.
pub(super) struct NativeRefreshInterpolation {
    presentation_clock: PresentationClock,
    previous: Option<SpatialPresentationSnapshot>,
    current: Option<SpatialPresentationSnapshot>,
    working: Option<PresentationEngine>,
    previous_camera: Option<CameraPresentationPose>,
    current_camera: Option<CameraPresentationPose>,
    latest_frame: Option<u32>,
    segment_started_at_ms: u32,
    segment_active: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, serde::Serialize, serde::Deserialize)]
pub(super) struct CameraPresentationPose {
    view_position: robin_engine::coordinates::MapPoint,
    old_view_position: robin_engine::coordinates::MapPoint,
    zoom_factor: f32,
    old_zoom_factor: f32,
}

impl CameraPresentationPose {
    pub(super) fn capture(frontend: &crate::host::HostFrontend) -> Self {
        Self {
            view_position: frontend.viewport.view_position,
            old_view_position: frontend.viewport.old_view_position,
            zoom_factor: frontend.viewport.zoom_factor,
            old_zoom_factor: frontend.viewport.old_zoom_factor,
        }
    }

    pub(super) fn apply(self, frontend: &mut crate::host::HostFrontend) {
        frontend.viewport.view_position = self.view_position;
        frontend.viewport.old_view_position = self.old_view_position;
        frontend.viewport.zoom_factor = self.zoom_factor;
        frontend.viewport.old_zoom_factor = self.old_zoom_factor;
    }

    fn interpolate(previous: Self, current: Self, alpha: f32) -> Self {
        let finite = previous.view_position.x.is_finite()
            && previous.view_position.y.is_finite()
            && previous.zoom_factor.is_finite()
            && current.view_position.x.is_finite()
            && current.view_position.y.is_finite()
            && current.zoom_factor.is_finite()
            && previous.zoom_factor > 0.0
            && current.zoom_factor > 0.0;
        if !finite {
            tracing::warn!(
                ?previous,
                ?current,
                "invalid camera interpolation endpoint; snapping"
            );
            return current;
        }
        // Camera follows can inherit an entity teleport, while menu/script
        // camera jumps do not carry an engine-side transition marker at all.
        // Either kind must snap instead of sweeping across unrelated map
        // space. Ordinary edge scroll and touch inertia remain far below this
        // distance during one 40 ms fixed tick.
        const MAX_CONTINUOUS_MAP_DISTANCE_PER_TICK: f32 = 128.0;
        let camera_dx = current.view_position.x - previous.view_position.x;
        let camera_dy = current.view_position.y - previous.view_position.y;
        if camera_dx.abs().max(camera_dy.abs()) > MAX_CONTINUOUS_MAP_DISTANCE_PER_TICK {
            return current;
        }
        let lerp = |a: f32, b: f32| a + (b - a) * alpha;
        Self {
            view_position: robin_engine::coordinates::MapPoint::new(
                lerp(previous.view_position.x, current.view_position.x),
                lerp(previous.view_position.y, current.view_position.y),
            ),
            old_view_position: robin_engine::coordinates::MapPoint::new(
                lerp(previous.view_position.x, current.view_position.x),
                lerp(previous.view_position.y, current.view_position.y),
            ),
            zoom_factor: lerp(previous.zoom_factor, current.zoom_factor),
            old_zoom_factor: lerp(previous.zoom_factor, current.zoom_factor),
        }
    }
}

impl NativeRefreshInterpolation {
    fn new() -> Self {
        crate::presentation_timing::reset();
        Self {
            presentation_clock: PresentationClock::default(),
            previous: None,
            current: None,
            working: None,
            previous_camera: None,
            current_camera: None,
            latest_frame: None,
            segment_started_at_ms: 0,
            segment_active: false,
        }
    }

    pub(super) fn prepare_fixed_tick(
        &mut self,
        authoritative: &Engine,
        camera: CameraPresentationPose,
        started_at_ms: u32,
        enabled: bool,
    ) {
        if !enabled {
            self.clear();
            return;
        }

        let frame = authoritative.frame_counter();
        if self.latest_frame == Some(frame) {
            // Paused/locked simulation can retain one engine frame across
            // several host frames while touch, keyboard, or scripted camera
            // input still moves the host-only viewport. Start a camera-only
            // segment without replaying the already completed world segment.
            if self.current_camera != Some(camera) {
                self.previous = self.current.clone();
                self.previous_camera = self.current_camera.replace(camera);
                self.working = Some(PresentationEngine::new(authoritative));
                self.segment_started_at_ms = started_at_ms;
                self.segment_active = true;
            }
            return;
        }
        let current = authoritative.spatial_presentation_snapshot();
        let sequential = self
            .latest_frame
            .is_some_and(|previous| previous.wrapping_add(1) == frame);
        if sequential {
            self.previous = self.current.replace(current);
            self.previous_camera = self.current_camera.replace(camera);
            self.working = Some(PresentationEngine::new(authoritative));
            self.segment_started_at_ms = started_at_ms;
            self.segment_active = true;
        } else {
            self.previous = Some(current.clone());
            self.current = Some(current);
            self.previous_camera = Some(camera);
            self.current_camera = Some(camera);
            self.working = Some(PresentationEngine::new(authoritative));
            self.segment_started_at_ms = started_at_ms;
            self.segment_active = false;
        }
        self.latest_frame = Some(frame);
    }

    /// The native game runs on a dedicated thread. Wait before acquiring the
    /// surface so an immediately available image cannot cause a render burst.
    /// Unknown monitor rates and browser rAF retain the platform pacing path.
    pub(super) fn wait_for_presentation(&mut self) -> Option<u64> {
        let now_us = crate::window::process_uptime_us();
        let Some(period_us) = crate::window::presentation_period_us() else {
            self.presentation_clock = PresentationClock::default();
            return None;
        };
        if self.presentation_clock.period_us != period_us {
            tracing::debug!(period_us, "presentation clock follows monitor refresh");
        }
        let sample_us = self.presentation_clock.reserve(now_us, period_us);
        #[cfg(not(target_arch = "wasm32"))]
        if sample_us > now_us {
            std::thread::sleep(std::time::Duration::from_micros(sample_us - now_us));
        }
        Some(sample_us)
    }

    pub(super) fn sample(&mut self, sample_us: u64) -> Option<CameraPresentationPose> {
        let now_ms = (sample_us / 1_000) as u32;
        let elapsed_ms = now_ms.wrapping_sub(self.segment_started_at_ms) as i32 as f32
            + (sample_us % 1_000) as f32 / 1_000.0;
        let alpha = if self.segment_active {
            elapsed_ms / robin_engine::engine::FRAME_TIME_MS as f32
        } else {
            1.0
        }
        .clamp(0.0, 1.0);
        let previous = self.previous.as_ref()?;
        let current = self.current.as_ref()?;
        self.working
            .as_mut()?
            .apply_spatial_presentation(previous, current, alpha);
        Some(CameraPresentationPose::interpolate(
            self.previous_camera?,
            self.current_camera?,
            alpha,
        ))
    }

    pub(super) fn engine(&self) -> Option<PresentationView<'_>> {
        self.working.as_ref().map(PresentationEngine::view)
    }

    pub(super) fn clear(&mut self) {
        self.presentation_clock = PresentationClock::default();
        self.previous = None;
        self.current = None;
        self.working = None;
        self.previous_camera = None;
        self.current_camera = None;
        self.latest_frame = None;
        self.segment_active = false;
    }
}

/// Renderer settings resolved before the loading screen is created.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct MissionRendererConfig {
    pub(super) scale_mode: TextureScaleMode,
    pub(super) shader_preset: String,
    pub(super) native_refresh_presentation: bool,
    pub(super) texture_effect: robin_engine::graphic_config::TextureEffect,
    pub(super) upscale_parameters: robin_engine::graphic_config::UpscaleParameters,
    pub(super) texture_effect_parameters: robin_engine::graphic_config::TextureEffectParameters,
}

/// Renderer-only stage. This value can only be constructed after the loading
/// screen owner has been consumed, making the GPU ownership handoff explicit.
pub(super) struct InteractiveRendererAssembly {
    renderer: Renderer,
    ambience_backgrounds: Vec<(
        robin_engine::engine::Ambiance,
        robin_engine::engine::level_loading::PreDecodedBackground,
    )>,
    ambience_minimaps: Vec<(
        robin_engine::engine::Ambiance,
        robin_engine::engine::level_loading::PreDecodedMinimap,
    )>,
}

impl InteractiveRendererAssembly {
    pub(super) fn new_after_loading_screen(
        window: &mut crate::window::GameWindow,
        config: MissionRendererConfig,
        prepared_renderer: Option<Renderer>,
    ) -> Self {
        window.set_native_refresh_presentation(config.native_refresh_presentation);
        let render_w = window.width as u16;
        let render_h = window.height as u16;
        window.set_logical_size(u32::from(render_w), u32::from(render_h));
        let mut renderer = prepared_renderer
            .unwrap_or_else(|| Renderer::new(window, render_w, render_h, config.scale_mode));
        if (renderer.screen_width(), renderer.screen_height()) != (render_w, render_h) {
            renderer.resize(render_w, render_h);
        }
        let (surface_width, surface_height) = window.surface_size();
        renderer.configure_native_refresh_presentation(
            config.native_refresh_presentation,
            surface_width,
            surface_height,
        );
        renderer.apply_upscale_config(&robin_engine::graphic_config::GraphicConfig {
            scale_mode: config.scale_mode,
            shader_preset: config.shader_preset,
            texture_effect: config.texture_effect,
            upscale_parameters: config.upscale_parameters,
            texture_effect_parameters: config.texture_effect_parameters,
            ..robin_engine::graphic_config::GraphicConfig::default()
        });
        Self {
            renderer,
            ambience_backgrounds: Vec::new(),
            ambience_minimaps: Vec::new(),
        }
    }

    /// Upload the predecoded map resources before any HUD/input frontend is
    /// assembled. Engine dimensions were already established during level
    /// construction; this stage only transfers host presentation data.
    pub(super) fn upload_maps(
        &mut self,
        engine: &robin_engine::engine::Engine,
        host: &mut Host,
        background: Option<robin_engine::engine::level_loading::PreDecodedBackground>,
        minimap: Option<robin_engine::engine::level_loading::PreDecodedMinimap>,
        ambience_backgrounds: Vec<(
            robin_engine::engine::Ambiance,
            robin_engine::engine::level_loading::PreDecodedBackground,
        )>,
        ambience_minimaps: Vec<(
            robin_engine::engine::Ambiance,
            robin_engine::engine::level_loading::PreDecodedMinimap,
        )>,
    ) {
        let initial_ambiance = engine.weather().ambiance;
        #[cfg(not(target_arch = "wasm32"))]
        {
            self.renderer.third_person =
                crate::third_person::Mode::for_map(engine.mission_map_name());
        }
        if let Some(decoded) = background {
            crate::level_loading_host::apply_background_map(
                engine,
                host,
                &mut self.renderer,
                &decoded,
            );
            self.ambience_backgrounds.push((initial_ambiance, decoded));
        }
        if let Some(map) = minimap.map(|decoded| {
            let map = crate::level_loading_host::apply_minimap(host, &mut self.renderer, &decoded);
            self.ambience_minimaps.push((initial_ambiance, decoded));
            map
        }) {
            host.frontend.presentation.engine_display.setup_minimap_map(
                map.hit_mask,
                map.map_size,
                map.saved_position,
                f32::from(self.renderer.screen_width()),
                f32::from(self.renderer.screen_height()),
            );
        }
        self.ambience_backgrounds.extend(ambience_backgrounds);
        self.ambience_minimaps.extend(ambience_minimaps);

        let dynamic_visuals = host
            .application_context()
            .with_active_profile(|profile| profile.graphic_config.dynamic_ambience_visuals)
            .unwrap_or_else(|error| {
                panic!("interactive renderer setup requires an active profile: {error}")
            });
        if !dynamic_visuals && initial_ambiance != engine.initial_mission_ambiance() {
            let desired = engine.initial_mission_ambiance();
            if let Some((_, decoded)) = self
                .ambience_backgrounds
                .iter()
                .find(|(ambiance, _)| *ambiance == desired)
            {
                crate::level_loading_host::apply_background_map(
                    engine,
                    host,
                    &mut self.renderer,
                    decoded,
                );
            }
            if let Some((_, decoded)) = self
                .ambience_minimaps
                .iter()
                .find(|(ambiance, _)| *ambiance == desired)
            {
                let map =
                    crate::level_loading_host::apply_minimap(host, &mut self.renderer, decoded);
                host.frontend.presentation.engine_display.setup_minimap_map(
                    map.hit_mask,
                    map.map_size,
                    map.saved_position,
                    f32::from(self.renderer.screen_width()),
                    f32::from(self.renderer.screen_height()),
                );
            }
        }
    }

    /// Consume pre-loop process resources into the complete frontend assembly
    /// needed by the lost-Sherwood gate. HUD trackers are intentionally added
    /// only after that gate and campaign-entry setup have succeeded.
    ///
    /// `cursor` and `menu_res` are the two `DEFAULT.RES` views produced by
    /// [`MissionProcessResources::take_interface`] — ideally already eagerly
    /// decoded on a worker while the level loaded.
    pub(super) fn assemble_process_frontend(
        mut self,
        window: &mut crate::window::GameWindow,
        host: &mut Host,
        game: &Game,
        engine: &mut robin_engine::engine::Engine,
        assets: &robin_engine::engine::LevelAssets,
        interface: ProcessInterfaceResources,
        mission: ProcessFrontendMission<'_>,
    ) -> Result<InteractiveFrontendAssembly, super::MissionError> {
        use super::MissionError;
        let ProcessInterfaceResources {
            mut text,
            mut cursor,
            menu_res,
            audio_backend,
            decoded,
            short_briefing_strings,
        } = interface;
        let ProcessFrontendMission {
            args,
            mission_idx,
            location,
        } = mission;
        window.local_players.enabled &= args.multiplayer.expected_players.is_some()
            && !args.multiplayer.server
            && args.multiplayer.connect.is_none();
        window.gamepad_input.begin_mission();
        for (_, device) in &mut window.local_players.devices {
            device.begin_mission();
        }
        let sprites = load_mission_sprites(
            engine,
            host,
            assets,
            &mut self.renderer,
            &mut cursor,
            &mut text,
        );
        let mut timer = super::setup::PhaseTimer::new("process frontend");
        let sample_loader = crate::audio_backend::create_sample_loader_with_files(
            std::path::PathBuf::from(&game.global_options.sound_directory),
            host.preparation_files()
                .map_err(MissionError::application)?
                .clone(),
            host.frontend.resources.shipping.clone(),
        );
        let sound_rng = fastrand::Rng::new();
        let (threaded_input, input_translator) = setup_input_and_camera(
            engine,
            host,
            assets,
            args,
            window.width,
            window.height,
            mission_idx,
        );
        window.grab_mouse(true);
        timer.step("input + camera");

        let menu = IngameMenuResources::from_manager(
            &mut self.renderer,
            host.frontend.resources.shipping.as_deref(),
            menu_res,
            host.preparation_files()
                .map_err(MissionError::application)?
                .clone(),
        );
        if menu.is_none() {
            tracing::error!(
                "In-game menu resources unavailable — pause actions require a successful reload"
            );
        }
        timer.step("in-game menu resources");

        host.audio.resolves_live_sound = audio_backend.is_some();
        Ok(InteractiveFrontendAssembly {
            input: MissionInput::new(threaded_input, input_translator),
            audio: MissionAudio::new(audio_backend, sample_loader, sound_rng),
            resources: MissionResources {
                text,
                cursor,
                level_descriptors: decoded.level_descriptors,
                hud_fonts: decoded.hud_fonts,
                short_briefing_strings,
                menu,
            },
            ui: MissionUi::new(location != MissionLocation::Sherwood),
            renderer: self.renderer,
            sprites,
            ambience_backgrounds: self.ambience_backgrounds,
            ambience_minimaps: self.ambience_minimaps,
        })
    }
}

/// Process-owned interface resources joined from the pre-loop decode and
/// consumed by [`InteractiveRendererAssembly::assemble_process_frontend`].
pub(super) struct ProcessInterfaceResources {
    pub(super) text: ResourceManager,
    pub(super) cursor: ResourceManager,
    pub(super) menu_res: ResourceManager,
    pub(super) audio_backend: Option<crate::audio_backend::PlatformAudioBackend>,
    pub(super) decoded: LoadedInteractiveResources,
    pub(super) short_briefing_strings: HashMap<u32, String>,
}

/// Which mission the process frontend is assembled for.
#[derive(Clone, Copy)]
pub(super) struct ProcessFrontendMission<'a> {
    pub(super) args: &'a crate::main_entry::MissionRequest,
    pub(super) mission_idx: usize,
    pub(super) location: MissionLocation,
}

/// Frontend state complete enough to drive the blocking pre-loop campaign
/// gate, but not yet promoted to a running mission.
pub(super) struct InteractiveFrontendAssembly {
    input: MissionInput,
    audio: MissionAudio,
    pub(super) resources: MissionResources,
    ui: MissionUi,
    pub(super) renderer: Renderer,
    pub(super) sprites: MissionSprites,
    ambience_backgrounds: Vec<(
        robin_engine::engine::Ambiance,
        robin_engine::engine::level_loading::PreDecodedBackground,
    )>,
    ambience_minimaps: Vec<(
        robin_engine::engine::Ambiance,
        robin_engine::engine::level_loading::PreDecodedMinimap,
    )>,
}

impl InteractiveFrontendAssembly {
    /// Add mission HUD ownership only after the lost-campaign gate and
    /// restart/Sherwood entry setup have completed.
    pub(super) fn finish(self, width: u32, height: u32) -> InteractiveFrontend {
        let Self {
            input,
            audio,
            resources,
            ui,
            mut renderer,
            sprites,
            ambience_backgrounds,
            ambience_minimaps,
            ..
        } = self;
        let mut cursor = resources.cursor;

        let sherwood_sprites = SherwoodButtonSprites::load(&mut cursor, &mut renderer);
        let sherwood_layout = SherwoodHudLayout::for_resolution(width, height, &sherwood_sprites);
        let zoom_sprites = ZoomButtonSprites::load(&mut cursor, &mut renderer);
        let zoom_layout = ZoomHudLayout::for_screen_width(width, &zoom_sprites);
        let corner_sprites = CornerButtonSprites::load(&mut cursor, &mut renderer);
        let corner_layout = CornerHudLayout::for_resolution(
            renderer.screen_width() as u32,
            renderer.screen_height() as u32,
            &corner_sprites,
        );
        let stature_sprites = StatureSprites::load(&mut cursor, &mut renderer);
        let stature_layout = StatureHudLayout::for_resolution(
            renderer.screen_width() as u32,
            renderer.screen_height() as u32,
            &stature_sprites,
        );
        let resources = MissionResources {
            cursor,
            ..resources
        };

        InteractiveFrontend {
            input,
            audio,
            resources,
            ui,
            hud: MissionHud {
                sherwood_enable: SherwoodButtonEnable::pre_commit(),
                sherwood_sprites,
                sherwood_layout,
                zoom_sprites,
                zoom_layout,
                zoom_tooltip: ZoomTooltipTracker::new(),
                corner_sprites,
                corner_layout,
                corner_tooltip: CornerTooltipTracker::new(),
                stature_sprites,
                stature_layout,
                requirements_tooltip: RequirementsTooltipTracker::new(),
                blazon_tooltip: BlazonTooltipTracker::new(),
                stature_tooltip: StatureTooltipTracker::new(),
                sherwood_tooltip: SherwoodTooltipTracker::new(),
                pc_action_tooltip: PcActionTooltipTracker::new(),
                last_cursor_id: robin_engine::resource_ids::RHMOUSE_DEFAULT,
            },
            presentation: MissionPresentation {
                renderer,
                sprites,
                ambience_backgrounds,
                ambience_minimaps,
            },
            native_refresh_interpolation: NativeRefreshInterpolation::new(),
        }
    }
}

/// Copy-only inputs for one short-lived render view.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct RenderViewState {
    pub(super) shift_held: bool,
    pub(super) rewind_active: bool,
    pub(super) display_info_elapsed_secs: u32,
}

impl Drop for MissionPresentation {
    fn drop(&mut self) {
        if let Err(error) = self.sprites.portrait_cache.retire(&mut self.renderer) {
            tracing::error!("failed to retire portrait cache during mission teardown: {error}");
        }
    }
}

impl MissionPresentation {
    pub(super) fn apply_ambience_maps(
        &mut self,
        engine: &robin_engine::engine::Engine,
        host: &mut Host,
        ambiance: robin_engine::engine::Ambiance,
    ) {
        if let Some((_, decoded)) = self
            .ambience_backgrounds
            .iter()
            .find(|(candidate, _)| *candidate == ambiance)
        {
            crate::level_loading_host::apply_background_map(
                engine,
                host,
                &mut self.renderer,
                decoded,
            );
        } else {
            tracing::warn!(?ambiance, "runtime ambience has no predecoded background");
        }
        if let Some((_, decoded)) = self
            .ambience_minimaps
            .iter()
            .find(|(candidate, _)| *candidate == ambiance)
        {
            let map = crate::level_loading_host::apply_minimap(host, &mut self.renderer, decoded);
            host.frontend.presentation.engine_display.setup_minimap_map(
                map.hit_mask,
                map.map_size,
                map.saved_position,
                f32::from(self.renderer.screen_width()),
                f32::from(self.renderer.screen_height()),
            );
        }
    }

    /// Explicit frame-addressed update before thumbnail or screenshot/live
    /// composition. Native-refresh samples only construct a read-only context.
    pub(super) fn prepare_zoom(
        &mut self,
        engine: &robin_engine::engine::Engine,
        host: &crate::host::HostPresentation<'_>,
        hud: &mut MissionHud,
        input: &MissionInput,
    ) {
        super::render::prepare_zoom_presentation(
            &engine.presentation_view(),
            host,
            &mut self.renderer,
            &mut hud.zoom_tooltip,
            &hud.zoom_layout,
            &input.threaded,
        );
    }

    pub(super) fn render_context<'a>(
        &'a mut self,
        resources: &'a MissionResources,
        hud: &'a MissionHud,
        input: &'a MissionInput,
        ui: &'a MissionUi,
        game: &'a Game,
        state: RenderViewState,
    ) -> RenderContext<'a> {
        RenderContext {
            renderer: &mut self.renderer,
            cursor_renderer: &self.sprites.cursor_renderer,
            selection_mark_renderer: &self.sprites.selection_mark_renderer,
            titbit_renderer: &mut self.sprites.titbit_renderer,
            console_overlay: &ui.console_overlay,
            hud_tooltips: super::render::HudTooltipPresentation::prepare(
                &hud.corner_tooltip,
                &hud.requirements_tooltip,
                &hud.blazon_tooltip,
                &hud.stature_tooltip,
                &hud.sherwood_tooltip,
                &hud.pc_action_tooltip,
            ),
            mouse_trail_renderer: self.sprites.mouse_trail_renderer.as_ref(),
            portrait_cache: &self.sprites.portrait_cache,
            menu_resources: resources.menu.as_ref(),
            hud_fonts: resources.hud_fonts.as_ref(),
            short_briefing_strings: &resources.short_briefing_strings,
            sherwood_layout: &hud.sherwood_layout,
            sherwood_sprites: &hud.sherwood_sprites,
            zoom_layout: &hud.zoom_layout,
            zoom_sprites: &hud.zoom_sprites,
            corner_layout: &hud.corner_layout,
            corner_sprites: &hud.corner_sprites,
            stature_layout: &hud.stature_layout,
            stature_sprites: &hud.stature_sprites,
            threaded_input: &input.threaded,
            game,
            pause_menu: ui.pause_menu.as_ref(),
            sherwood_enable: hud.sherwood_enable,
            shift_held: state.shift_held,
            rewind_active: state.rewind_active,
            display_info_elapsed_secs: state.display_info_elapsed_secs,
            draw_hud: true,
        }
    }

    pub(super) fn rebind_shadow_key(
        &mut self,
        resources: &mut MissionResources,
        host: &mut Host,
        shadow_color: u16,
        ambiance: robin_engine::engine::Ambiance,
    ) {
        host.frontend
            .resources
            .rebind_frame_holder_ambiance(ambiance, shadow_color);
        self.sprites.selection_mark_renderer.load(
            &mut resources.cursor,
            &self.renderer,
            shadow_color,
        );
        self.sprites
            .titbit_renderer
            .load(&mut resources.cursor, &self.renderer, shadow_color);
    }
}

/// Top-level owner for the native-only half of an interactive mission.
///
/// Frame ordering is implemented on [`InteractiveMission`] in `flow`; this
/// component owns only mission-lifetime frontend state and never stores the
/// borrowed window, callbacks, profile manager, or CLI services.
pub(super) struct InteractiveFrontend {
    pub(super) input: MissionInput,
    pub(super) audio: MissionAudio,
    pub(super) resources: MissionResources,
    pub(super) ui: MissionUi,
    pub(super) hud: MissionHud,
    pub(super) presentation: MissionPresentation,
    pub(super) native_refresh_interpolation: NativeRefreshInterpolation,
}

impl Drop for InteractiveFrontend {
    fn drop(&mut self) {
        self.hud
            .corner_sprites
            .retire(&mut self.presentation.renderer);
        self.hud
            .zoom_sprites
            .retire(&mut self.presentation.renderer);
        self.hud
            .stature_sprites
            .retire(&mut self.presentation.renderer);
        self.hud
            .sherwood_sprites
            .retire(&mut self.presentation.renderer);
        if let Some(menu) = self.resources.menu.as_mut()
            && let Err(error) = menu.retire(&mut self.presentation.renderer)
        {
            tracing::error!("failed to retire menu resources during mission teardown: {error}");
        }
    }
}

/// Complete process owner returned by interactive mission bootstrap.
///
/// It deliberately does not implement serde because its frontend owns GPU,
/// input-device, audio, and resource-cache handles.
pub(super) struct InteractiveMission {
    pub(super) runtime: MissionRuntime,
    pub(super) frontend: InteractiveFrontend,
    /// Exit payload belongs to this mission and moves into its consuming outcome.
    pub(super) campaign_transition: Option<crate::main_entry::PendingLevelLoad>,
}

#[cfg(test)]
mod tests {
    use super::MissionInput;

    #[test]
    fn presentation_clock_spaces_bursts_and_skips_stalled_slots() {
        let mut clock = super::PresentationClock::default();
        let period = 16_667;
        assert_eq!(clock.reserve(100_000, period), 100_000);
        assert_eq!(clock.reserve(104_000, period), 116_667);
        assert_eq!(clock.reserve(107_000, period), 133_334);
        assert_eq!(clock.reserve(150_500, period), 150_001);
        // A long stall discards expired slots instead of replaying a burst.
        assert_eq!(clock.reserve(220_000, period), 216_669);
        assert_eq!(clock.reserve(221_000, period), 233_336);
        // Moving to another monitor starts a new cadence.
        assert_eq!(clock.reserve(240_000, 6_944), 240_000);
        assert_eq!(clock.reserve(241_000, 6_944), 246_944);
    }

    use super::{CameraPresentationPose, MissionUi, RenderViewState};
    use crate::input::ThreadedInput;
    use crate::input_translator::{GameAction, GameKey, InputTranslator, TranslationFlags};
    use crate::key_config::KeyConfig;
    use std::collections::BTreeSet;
    use winit::keyboard::KeyCode;

    fn mission_input() -> MissionInput {
        let mut translator = InputTranslator::new(1024.0, 768.0, &KeyConfig::default_preset());
        translator.install_hud_dead_zones();
        MissionInput::new(ThreadedInput::new(), translator)
    }

    #[test]
    fn camera_samples_remain_uniform_when_cpu_submission_is_bursty() {
        let mut clock = super::PresentationClock::default();
        let previous = CameraPresentationPose {
            view_position: robin_engine::coordinates::MapPoint::new(0.0, 0.0),
            old_view_position: robin_engine::coordinates::MapPoint::new(0.0, 0.0),
            zoom_factor: 1.0,
            old_zoom_factor: 1.0,
        };
        let current = CameraPresentationPose {
            view_position: robin_engine::coordinates::MapPoint::new(24.0, 0.0),
            ..previous
        };
        // The same fixed-tick motion, rendered after uneven CPU work. Every
        // refresh must advance 10 pixels at 600 pixels/second.
        let positions: Vec<_> = [100_000, 104_000, 107_000]
            .into_iter()
            .map(|now| {
                let sample = clock.reserve(now, 16_667);
                CameraPresentationPose::interpolate(
                    previous,
                    current,
                    (sample - 100_000) as f32 / 40_000.0,
                )
                .view_position
                .x
            })
            .collect();
        for pair in positions.windows(2) {
            assert!((pair[1] - pair[0] - 10.0).abs() < 0.001, "{positions:?}");
        }
    }

    #[test]
    fn resize_preserves_held_key_edges_and_releases() {
        let mut input = mission_input();
        let held = BTreeSet::from([KeyCode::ShiftLeft, KeyCode::NumpadAdd]);
        assert!(
            input
                .translator
                .translate_keyboard(&held, TranslationFlags::ALL)
                .contains(&GameAction::KeyShift)
        );
        input.resize(1280, 960);
        assert!(!input.translator.was_key_pressed(KeyCode::ShiftLeft, &held));
        assert!(
            input
                .translator
                .translate_keyboard(&held, TranslationFlags::ALL)
                .is_empty()
        );
        assert!(
            input
                .translator
                .was_key_released(KeyCode::ShiftLeft, &BTreeSet::new())
        );
        let released = input
            .translator
            .translate_keyboard(&BTreeSet::new(), TranslationFlags::ALL);
        assert!(released.contains(&GameAction::KeyReleaseShift));
        assert!(released.contains(&GameAction::ZoomIn));
        assert!(
            input
                .translator
                .translate_keyboard(&BTreeSet::new(), TranslationFlags::ALL)
                .is_empty()
        );
    }

    #[test]
    fn resize_preserves_deity_bindings_and_user_lock() {
        let mut input = mission_input();
        input.translator.deity_call();
        input.translator.set_user_locked(true);
        input.resize(1280, 960);
        assert_eq!(
            input.translator.get_binding(GameKey::SlowMotion),
            Some(KeyCode::ScrollLock)
        );
        assert_eq!(
            input.translator.get_binding(GameKey::Teleport),
            Some(KeyCode::Home)
        );
        assert_eq!(
            input.translator.get_binding(GameKey::RequestInfo),
            Some(KeyCode::End)
        );
        assert_eq!(
            input.translator.get_binding(GameKey::RecordMovie),
            Some(KeyCode::NumpadEnter)
        );
        assert!(input.translator.translate_mouse(0.0, 400.0, 1).is_empty());
        assert!(
            input
                .translator
                .translate_keyboard(&BTreeSet::from([KeyCode::ArrowLeft]), TranslationFlags::ALL)
                .is_empty()
        );
    }

    #[test]
    fn resize_moves_hud_dead_zones_to_new_edges() {
        let mut input = mission_input();
        input.resize(1280, 960);
        for (x, y) in [
            (0.0, 930.0),
            (30.0, 959.0),
            (1250.0, 959.0),
            (1279.0, 930.0),
        ] {
            assert!(
                input.translator.translate_mouse(x, y, 0).is_empty(),
                "HUD edge at {x}, {y}"
            );
        }
        // The old bottom-left strip must no longer suppress the new viewport's left edge.
        assert!(
            input
                .translator
                .translate_mouse(0.0, 738.0, 0)
                .contains(&GameAction::ScrollLeft)
        );
        assert!(
            input
                .translator
                .translate_mouse(1279.0, 400.0, 0)
                .contains(&GameAction::ScrollRight)
        );
        assert!(
            input
                .translator
                .translate_mouse(640.0, 959.0, 0)
                .contains(&GameAction::ScrollDown)
        );
    }

    #[test]
    fn options_can_resize_and_reload_bindings_without_resetting_session_state() {
        let mut input = mission_input();
        input.translator.deity_call();
        input.translator.set_user_locked(true);
        input.resize(1280, 960);
        input
            .translator
            .load_bindings_from_keyconfig(&KeyConfig::alternate_preset());
        assert_eq!(input.translator.screen_width, 1280.0);
        assert_eq!(
            input.translator.get_binding(GameKey::ShowDoors),
            Some(KeyCode::ShiftRight)
        );
        assert_eq!(
            input.translator.get_binding(GameKey::DisplayMap),
            Some(KeyCode::NumpadMultiply)
        );
        assert_eq!(
            input.translator.get_binding(GameKey::SlowMotion),
            Some(KeyCode::ScrollLock)
        );
        assert_eq!(
            input.translator.get_binding(GameKey::DisplayMenu),
            Some(KeyCode::Escape)
        );
        assert!(input.translator.translate_mouse(0.0, 400.0, 1).is_empty());
    }

    #[test]
    fn mission_ui_starts_with_all_blocking_surfaces_closed() {
        let ui = MissionUi::new(true);

        assert!(ui.pause_menu.is_none());
        assert!(ui.active_modal.is_none());
        assert!(ui.restart_allowed);
    }

    #[test]
    fn mission_ui_preserves_sherwood_restart_policy() {
        let ui = MissionUi::new(false);

        assert!(!ui.restart_allowed);
    }

    #[test]
    fn render_view_state_round_trips_for_diagnostics() {
        let expected = RenderViewState {
            shift_held: true,
            rewind_active: false,
            display_info_elapsed_secs: 42,
        };

        let json = serde_json::to_string(&expected).expect("render view state should serialize");
        let actual: RenderViewState =
            serde_json::from_str(&json).expect("render view state should deserialize");

        assert_eq!(actual, expected);
    }

    #[test]
    fn camera_presentation_interpolates_position_and_zoom() {
        let previous = CameraPresentationPose {
            view_position: robin_engine::coordinates::MapPoint::new(100.0, 200.0),
            old_view_position: robin_engine::coordinates::MapPoint::new(90.0, 190.0),
            zoom_factor: 0.5,
            old_zoom_factor: 1.0,
        };
        let current = CameraPresentationPose {
            view_position: robin_engine::coordinates::MapPoint::new(140.0, 120.0),
            old_view_position: robin_engine::coordinates::MapPoint::new(100.0, 200.0),
            zoom_factor: 1.5,
            old_zoom_factor: 0.5,
        };

        let sample = CameraPresentationPose::interpolate(previous, current, 0.25);

        assert_eq!(
            sample.view_position,
            robin_engine::coordinates::MapPoint::new(110.0, 180.0)
        );
        assert_eq!(sample.zoom_factor, 0.75);
    }

    #[test]
    fn camera_presentation_snaps_discontinuous_jumps() {
        let previous = CameraPresentationPose {
            view_position: robin_engine::coordinates::MapPoint::new(100.0, 200.0),
            old_view_position: robin_engine::coordinates::MapPoint::new(100.0, 200.0),
            zoom_factor: 1.0,
            old_zoom_factor: 1.0,
        };
        let current = CameraPresentationPose {
            view_position: robin_engine::coordinates::MapPoint::new(500.0, 200.0),
            old_view_position: robin_engine::coordinates::MapPoint::new(100.0, 200.0),
            zoom_factor: 2.0,
            old_zoom_factor: 1.0,
        };

        assert_eq!(
            CameraPresentationPose::interpolate(previous, current, 0.25),
            current
        );
    }
}

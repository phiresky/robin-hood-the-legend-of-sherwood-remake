//! Render-frame and screenshot/printscreen drain helpers.
//! Houses `RenderContext` (the bundle of GPU + tooltip resources passed
//! into `render_frame`) and the rewind-icon HUD glyph.

use super::MissionError;
use super::selected_pc_profile_indices;
use crate::corner_hud::{self, CornerButtonEnable, CornerHoverState, CornerTooltipTracker};
use crate::game::Game;
use crate::game_render::{
    FramePresentationInputs, render_bg_animations_gpu, render_combat_status_bars,
    render_debug_animation_lines, render_debug_doors, render_debug_motion_graph,
    render_debug_surfaces_fill, render_debug_surfaces_outline, render_debug_whatsup_overlay,
    render_door_overlays, render_entities_gpu, render_fog_of_war, render_ground_marks,
    render_item_effect_preview, render_listen_ping, render_minimap, render_mission_countdown,
    render_noise_display, render_ransom_amulet_overlay, render_selection_outlines_gpu,
    render_shadow_polygon_sphere_debug, render_trajectory_preview, render_view_cone_overlay,
};
use crate::host::PrintScreenRequest;
use crate::host::{Host, HostDraw, HostPresentation};
use crate::ingame_menu::{IngameMenuResources, PauseMenu};
use crate::level_loading_host::draw_background;
use crate::presentation::{PresentationFrameId, ZoomPresentationUpdate};
use crate::renderer::Renderer;
use crate::save_file::{THUMB_HEIGHT, THUMB_WIDTH, Thumbnail};
use crate::sherwood_hud::{self, SherwoodButtonEnable, SherwoodTooltipTracker};
use crate::sound::MusicMode;
use crate::stature_hud::{self, StatureEnable, StatureHoverState, StatureTooltipTracker};
use crate::ui_panel::{PortraitHit, PortraitHitArea, PortraitTarget, hit_test_portrait_detailed};
use crate::widget::blazon_bar;
use crate::widget::requirements::{RequirementSlot, build_requirements_state};
use crate::zoom_hud::{self, ZoomButtonEnable, ZoomHoverState, ZoomTooltipTracker};
use robin_engine::ai::{DetachedPatrolPathStatus, PathId, PatrolPath};
use robin_engine::coordinates as engine_coordinates;
use robin_engine::element as engine_element;
use robin_engine::element::Posture;
use robin_engine::engine as engine_api;
use robin_engine::engine::input::MOUSE_OPACITY_DEFAULT;
use robin_engine::engine::{Engine, PresentationView};
use robin_engine::profiles as engine_profiles;
use robin_engine::resource_ids as engine_resource_ids;
use robin_engine::sprite as engine_sprite;
use robin_engine::tactical_control::{CombatStance, TacticalDuty, TacticalFormation};
use std::collections::HashSet;

#[cfg(not(target_arch = "wasm32"))]
mod projected_sprites;

/// The draw pass receives tooltip decisions, never mutable hover clocks.
/// Building another snapshot (including for an initial save thumbnail) is
/// read-only; only the explicit live update below advances those clocks.
#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct HudTooltipPresentation {
    corner: Option<corner_hud::CornerButton>,
    requirements: Option<usize>,
    blazon: Option<usize>,
    stature: Option<stature_hud::StatureButton>,
    sherwood: Option<sherwood_hud::SherwoodButton>,
    pc_action: Option<(u8, u8)>,
}

impl HudTooltipPresentation {
    pub(super) fn prepare(
        corner: &CornerTooltipTracker,
        requirements: &crate::ui_panel::RequirementsTooltipTracker,
        blazon: &crate::ui_panel::BlazonTooltipTracker,
        stature: &StatureTooltipTracker,
        sherwood: &SherwoodTooltipTracker,
        pc_action: &crate::ui_panel::PcActionTooltipTracker,
    ) -> Self {
        Self {
            corner: corner.ready_button(),
            requirements: requirements.ready_slot(),
            blazon: blazon.ready_slot(),
            stature: stature.ready_button(),
            sherwood: sherwood.ready_button(),
            pc_action: pc_action.ready_button(),
        }
    }
}

#[derive(Debug, Default, Clone, Copy, serde::Serialize, serde::Deserialize)]
struct HudTooltipUpdate {
    is_sherwood: bool,
    corner: Option<corner_hud::CornerButton>,
    requirements: Option<Option<usize>>,
    blazon: Option<Option<usize>>,
    stature: Option<stature_hud::StatureButton>,
    sherwood: Option<sherwood_hud::SherwoodButton>,
    pc_action: Option<(u8, u8)>,
}

impl HudTooltipUpdate {
    fn advance(
        self,
        corner: &mut CornerTooltipTracker,
        requirements: &mut crate::ui_panel::RequirementsTooltipTracker,
        blazon: &mut crate::ui_panel::BlazonTooltipTracker,
        stature: &mut StatureTooltipTracker,
        sherwood: &mut SherwoodTooltipTracker,
        pc_action: &mut crate::ui_panel::PcActionTooltipTracker,
    ) {
        // Preserve the existing strip reset/re-arm sequence. TODO: establish
        // original-game parity before changing the resulting hover delay.
        requirements.update(None);
        blazon.update(None);
        if let Some(hovered) = self.requirements {
            requirements.update(hovered);
        }
        if let Some(hovered) = self.blazon {
            blazon.update(hovered);
        }
        sherwood.update(self.sherwood);
        if !self.is_sherwood {
            stature.update(self.stature);
            corner.update(self.corner);
        }
        pc_action.update(self.pc_action);
    }
}

/// Mission frontend state the fixed-tick HUD preparation reads or ages.
pub(super) struct FixedTickHudFrontend<'a> {
    pub(super) presentation: &'a super::interactive::MissionPresentation,
    pub(super) hud: &'a mut super::interactive::MissionHud,
    pub(super) input: &'a super::interactive::MissionInput,
    pub(super) ui: &'a mut super::interactive::MissionUi,
    pub(super) has_hud_fonts: bool,
}

/// Frontend resources the per-frame cursor update reads or animates.
pub(super) struct CursorFrontend<'a> {
    pub(super) renderer: &'a crate::renderer::Renderer,
    pub(super) cursor_res: &'a mut robin_assets::resource_manager::ResourceManager,
    pub(super) cursor_renderer: &'a mut crate::cursor::CursorRenderer,
    pub(super) threaded_input: &'a crate::input::ThreadedInput,
    pub(super) portrait_cache: &'a crate::ui_panel::PortraitCache,
    /// Last uploaded cursor resource id, so unchanged cursors are not re-uploaded.
    pub(super) last_cursor_id: &'a mut i32,
}

/// Zoom-HUD inputs sampled once at the prepare boundary for the overlay pass.
#[derive(Clone, Copy)]
struct ZoomOverlayInputs {
    presentation: crate::presentation::ZoomPresentation,
    mouse: engine_coordinates::ScreenPoint,
}

/// Advance host-owned HUD state once at the live 25 Hz boundary, before any
/// capture or display-refresh draw borrows it. This boundary intentionally is
/// not keyed by the engine frame: paused frames must still age hover timers
/// and animate the console. Save thumbnails do not call it.
pub(super) fn prepare_fixed_tick_hud(
    engine: &PresentationView<'_>,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    game: &Game,
    frontend: FixedTickHudFrontend<'_>,
) {
    let FixedTickHudFrontend {
        presentation,
        hud,
        input,
        ui,
        has_hud_fonts,
    } = frontend;
    let mp = input.threaded.position();
    let sw = presentation.renderer.screen_width();
    let sh = presentation.renderer.screen_height();
    let local_seat = host.local_seat;
    if sw != 0 && sh != 0 {
        crate::ui_panel::prepare_auto_queue_animations(host.frontend, engine, local_seat, sw);
    }
    crate::combat_gesture_overlay::prepare_feedback(
        host.frontend,
        crate::window::process_uptime_ms(),
    );
    let campaign = engine.campaign();
    let portrait_cache = &presentation.sprites.portrait_cache;
    let mut tooltip_update = HudTooltipUpdate {
        is_sherwood: game.is_sherwood,
        ..Default::default()
    };

    if !host.frontend.input.feedback.draw_hidden
        && host
            .frontend
            .selected_view_element()
            .is_some_and(|id| engine.get_entity(id).is_none() || !engine.fog_entity_visible(id))
    {
        host.frontend.set_selected_view_element(None);
    }

    if let Some(bb) = blazon_bar::build_blazon_bar_state(
        campaign,
        &assets.profile_manager,
        engine.is_men_to_blazon_conversion_mode(),
        engine.active_blinking_blazons(),
    ) {
        tooltip_update.blazon = Some(crate::ui_panel::hit_test_blazon_bar(
            sw,
            &bb,
            mp.x as i32,
            mp.y as i32,
        ));
    }
    if game.is_sherwood
        && let Some(next_idx) = campaign.next_mission_idx
    {
        let mission_team = campaign.mission_team_profile_indices();
        let selected = selected_pc_profile_indices(engine, local_seat);
        if let Some(req) = build_requirements_state(
            campaign,
            &assets.profile_manager,
            next_idx,
            &mission_team,
            &selected,
        ) {
            let hovered = crate::ui_panel::hit_test_requirements_bar(sw, &req, mp);
            tooltip_update.requirements = Some(hovered);
            if let Some(RequirementSlot::RequiredAction { action, .. }) =
                hovered.and_then(|slot| req.slots.get(slot))
            {
                engine.collect_pcs_with_action(
                    assets,
                    *action,
                    &mut host.frontend.input.feedback.marked_pc_ids,
                );
            }
        }
    }
    if game.is_sherwood {
        tooltip_update.sherwood =
            hud.sherwood_layout
                .hit_test_geometric(mp.x as i32, mp.y as i32, hud.sherwood_enable);
    } else {
        tooltip_update.stature = hud
            .stature_layout
            .hit_test_geometric(mp.x as i32, mp.y as i32);
        tooltip_update.corner = hud
            .corner_layout
            .hit_test_geometric(mp.x as i32, mp.y as i32);
    }
    let hit = hit_test_portrait_detailed(engine, local_seat, portrait_cache, sw, sh, mp.x, mp.y);
    tooltip_update.pc_action = hit.and_then(portrait_action_hover);
    tooltip_update.advance(
        &mut hud.corner_tooltip,
        &mut hud.requirements_tooltip,
        &mut hud.blazon_tooltip,
        &mut hud.stature_tooltip,
        &mut hud.sherwood_tooltip,
        &mut hud.pc_action_tooltip,
    );
    if let Some(hit) = hit
        && hit.is_burned
        && hit.area == PortraitHitArea::Guard
        && let Some(engine_element::Entity::Pc(pc)) = engine.get_entity(hit.pc_id)
        && let Some(guard_id) = pc.pc.guard
    {
        host.frontend.input.feedback.marked_pc_ids.push(guard_id);
    }
    crate::game_render::prepare_multi_selection_box(host, engine);
    if has_hud_fonts {
        // Logging is independent of draws/captures, like the rest of this
        // once-per-tick presentation work.
        engine.display_ai_log_for_selected(host.frontend.selected_view_element());
    }
    if host.frontend.local_player_count > 1 {
        let players: Vec<_> = engine
            .active_peer_selections()
            .filter_map(|(seat, selected, _)| {
                selected
                    .first()
                    .copied()
                    .and_then(|id| engine.get_entity(id))
                    .map(|entity| {
                        let point = entity.element_data().position_map();
                        (seat.0, [point.x, point.y])
                    })
                    .or_else(|| {
                        host.frontend
                            .split_screen
                            .views
                            .iter()
                            .find(|view| view.members.contains(&seat.0))
                            .map(|view| (seat.0, view.center))
                    })
            })
            .collect();
        let view = &host.frontend.viewport;
        host.frontend.split_screen.update(
            &players,
            view.screen_size.x,
            view.screen_size.y,
            view.zoom_factor,
        );
        if let Some(view) = host
            .frontend
            .split_screen
            .views
            .iter()
            .find(|view| view.members.contains(&host.local_seat.0))
        {
            host.frontend.viewport = view.viewport(&host.frontend.viewport);
        }
    }
    ui.console_overlay
        .consume_pending_output(host.frontend.diagnostics_mut().take_console_output());
    ui.console_overlay.tick_animation();
}

fn portrait_action_hover(hit: PortraitHit) -> Option<(u8, u8)> {
    match hit.area {
        PortraitHitArea::ActionButton(btn) | PortraitHitArea::AlliedAction(btn) => {
            Some((hit.slot, btn))
        }
        PortraitHitArea::Pin if !matches!(hit.target, PortraitTarget::Pc(_)) => Some((hit.slot, 3)),
        _ => None,
    }
}

#[derive(Debug, Clone, PartialEq)]
struct PatrolRouteOverlay<'a> {
    points: std::borrow::Cow<'a, [engine_coordinates::MapPoint]>,
    active_waypoint: usize,
}

fn unseen_authored_patrol_route(
    path: Option<&PatrolPath>,
    detached: &DetachedPatrolPathStatus,
    has_patrol_path: bool,
    hiking_paths: &[robin_engine::level_data::RawHikingPath],
    shown_paths: &mut HashSet<PathId>,
) -> Option<PatrolRouteOverlay<'static>> {
    if !has_patrol_path {
        return None;
    }

    let (path_id, current_waypoint) = match path {
        Some(path) => (
            path.hiking_path_index,
            usize::from(path.current_waypoint_index),
        ),
        None => (
            detached.hiking_path_index?,
            usize::from(detached.current_waypoint_index),
        ),
    };
    let raw_path = hiking_paths.get(usize::from(path_id)).unwrap_or_else(|| {
        panic!("selected soldier patrol references missing hiking path {path_id}")
    });
    if raw_path.waypoints.is_empty() {
        return None;
    }
    assert!(
        current_waypoint < raw_path.waypoints.len(),
        "selected soldier patrol path {path_id} has waypoint {current_waypoint}, but only {} waypoints",
        raw_path.waypoints.len()
    );

    // Validate each soldier's cursor before deduplication, but only project a
    // shared authored path once. The first selected soldier supplies its marker.
    if !shown_paths.insert(path_id) {
        return None;
    }
    Some(PatrolRouteOverlay {
        points: raw_path
            .waypoints
            .iter()
            .map(|waypoint| {
                engine_coordinates::MapPoint::new(f32::from(waypoint.x), f32::from(waypoint.y))
            })
            .collect::<Vec<_>>()
            .into(),
        active_waypoint: current_waypoint,
    })
}

fn selected_allied_patrol_routes<'a>(
    engine: &'a PresentationView<'_>,
    assets: &'a engine_api::LevelAssets,
    seat: robin_engine::player_command::PlayerId,
) -> impl Iterator<Item = PatrolRouteOverlay<'a>> + 'a {
    let mut shown_authored_paths = HashSet::new();
    engine
        .tactical_selection(seat)
        .iter()
        .filter_map(move |&soldier_id| {
            if let Some(order) = engine.tactical_order(soldier_id)
                && let TacticalDuty::Patrol { points, next } = &order.duty
            {
                return Some(PatrolRouteOverlay {
                    points: std::borrow::Cow::Borrowed(points),
                    active_waypoint: usize::from(*next),
                });
            }

            let entity = engine
                .get_entity(soldier_id)
                .unwrap_or_else(|| panic!("selected allied soldier {soldier_id:?} disappeared"));
            let ai = entity.ai_controller().unwrap_or_else(|| {
                panic!("selected allied soldier {soldier_id:?} has no AI controller")
            });
            unseen_authored_patrol_route(
                ai.patrol_path.as_ref(),
                &ai.detached_patrol_path_status,
                ai.has_patrol_path,
                &assets.navigation.hiking_paths,
                &mut shown_authored_paths,
            )
        })
}

fn render_selected_allied_patrol_routes(
    host: &HostDraw<'_>,
    engine: &PresentationView<'_>,
    assets: &engine_api::LevelAssets,
    seat: robin_engine::player_command::PlayerId,
    renderer: &mut crate::renderer::Renderer,
) {
    const ROUTE_COLOR: u32 = 0x42_CE_72;
    const WAYPOINT_COLOR: u32 = 0x8A_EA_9E;
    const ACTIVE_COLOR: u32 = 0xFF_D2_55;
    const DOT_SPACING: f32 = 9.0;

    let mut routes = selected_allied_patrol_routes(engine, assets, seat).peekable();
    if routes.peek().is_none() {
        return;
    }

    // Advancing the phase makes the dots flow along the route without adding
    // presentation state to the deterministic simulation.
    let mut phase = (engine.frame_counter() % 18) as f32 * 0.5;
    let route_color = host.draw_manager().pack_color(ROUTE_COLOR);
    let waypoint_color = host.draw_manager().pack_color(WAYPOINT_COLOR);
    let active_color = host.draw_manager().pack_color(ACTIVE_COLOR);
    let pulse_radius = 6 + ((engine.frame_counter() / 4) % 3) as u16;

    for route in routes {
        for segment in route.points.windows(2) {
            host.draw_manager().draw_dotted_line(
                renderer,
                segment[0],
                segment[1],
                &mut phase,
                DOT_SPACING,
                1.25,
                route_color,
            );
        }
        for (index, &point) in route.points.iter().enumerate() {
            if index == route.active_waypoint {
                host.draw_manager()
                    .draw_ellipse(renderer, point, pulse_radius, active_color);
            } else {
                host.draw_manager()
                    .draw_ellipse(renderer, point, 4, waypoint_color);
            }
        }
    }
}

fn allied_portrait_tooltip(
    engine: &PresentationView<'_>,
    seat: robin_engine::player_command::PlayerId,
    hit: PortraitHit,
) -> String {
    let members = match hit.target {
        PortraitTarget::AlliedSelection => engine.tactical_selection(seat),
        PortraitTarget::AlliedGroup(group_id) => engine
            .tactical_pinned_groups(seat)
            .iter()
            .find(|group| group.id == group_id)
            .unwrap_or_else(|| panic!("tooltip references missing allied group {group_id}"))
            .members
            .as_slice(),
        PortraitTarget::Pc(_) => panic!("allied tooltip requested for PC portrait"),
    };
    let order = members
        .first()
        .and_then(|soldier| engine.tactical_order(*soldier));
    match hit.area {
        PortraitHitArea::AlliedAction(0) => {
            let stance = order.map_or(CombatStance::Defensive, |order| order.stance);
            let name = match stance {
                CombatStance::Hold => "Hold position",
                CombatStance::Defensive => "Defensive",
                CombatStance::Aggressive => "Aggressive",
            };
            format!("Stance: {name} - click to change")
        }
        PortraitHitArea::AlliedAction(1) => {
            let active =
                order.is_some_and(|order| matches!(order.duty, TacticalDuty::Patrol { .. }));
            if active {
                "Patrol: active - click, then choose a new route point".to_owned()
            } else {
                "Patrol: click, then choose a route point".to_owned()
            }
        }
        PortraitHitArea::AlliedAction(2) => {
            let formation = order.map_or(TacticalFormation::Line, |order| order.formation);
            let name = match formation {
                TacticalFormation::Line => "Line (officer center, melee front, ranged rear)",
                TacticalFormation::Box => "Box (officer center, ranged protected inside)",
                TacticalFormation::Staggered => "Staggered rows (officer leads)",
                TacticalFormation::Flank => "Flank (officer center, two wings)",
            };
            format!("Formation: {name} - click to change")
        }
        PortraitHitArea::Pin => match hit.target {
            PortraitTarget::AlliedSelection => {
                "Pin this soldier group to the portrait bar".to_owned()
            }
            PortraitTarget::AlliedGroup(_) => {
                "Unpin this soldier group from the portrait bar".to_owned()
            }
            PortraitTarget::Pc(_) => panic!("allied pin tooltip requested for PC portrait"),
        },
        _ => panic!("allied tooltip requested for non-control portrait area"),
    }
}

/// Update the zoom-HUD presentation area once for the current simulation
/// frame. The renderer retains the frame-addressed immutable snapshot so all
/// render passes in this loop iteration consume identical data.
///
/// Original-game behavior:
/// - Tooltip focus/timer state advances before display.
/// - The Zoom+ and Zoom- widgets receive their localized tooltips.
pub(super) fn prepare_zoom_presentation(
    engine: &PresentationView<'_>,
    host: &HostPresentation<'_>,
    renderer: &mut Renderer,
    tooltip: &mut ZoomTooltipTracker,
    layout: &zoom_hud::ZoomHudLayout,
    threaded_input: &crate::input::ThreadedInput,
) {
    let frame_id = PresentationFrameId::new(engine.frame_counter());
    let enable = ZoomButtonEnable::from_engine(engine);
    let mouse = threaded_input.position();
    let hovered = layout.hit_test_geometric(mouse.x as i32, mouse.y as i32);
    let input = ZoomPresentationUpdate::new(enable, hovered, host.frontend.input.left_mouse_down());
    renderer.update_zoom_presentation(frame_id, input, tooltip);
}

/// Render a throwaway frame per pending `/screenshot` request and reply
/// with the captured PNG. No-op when nothing is pending.
///
/// Each screenshot renders against a **clone** of `dev` with its own
/// debug-flag overrides — the live `dev` is never mutated. Tooltip trackers
/// and console presentation are immutable draw inputs, so captures require
/// no transient state rollback. Both paths borrow an immutable frontend;
/// full-map captures pass an independent camera to a reusable offscreen target,
/// retaining the live target's pixels, pending commands and modal backdrop.
pub(super) fn drain_screenshots(
    http: &mut crate::http_server::SessionIngress,
    sim_frame: u32,
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    ctx: &mut RenderContext<'_>,
) {
    let pending = http.take_pending_screenshots(sim_frame);
    drain_screenshot_requests(http, pending, engine, display, host, assets, dev, ctx);
}

/// Submit an already-partitioned set of screenshot requests. Cooperative UI
/// tasks use this for full-map, scene-only, and debug-override captures before
/// fulfilling ordinary screenshots from the presented UI framebuffer.
pub(super) fn drain_screenshot_requests(
    http: &mut crate::http_server::SessionIngress,
    pending: Vec<crate::http_server::PendingScreenshot>,
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    ctx: &mut RenderContext<'_>,
) {
    if pending.is_empty() {
        return;
    }
    for ss in pending {
        match begin_screenshot_rgba(engine, display, host, assets, dev, ss.request(), ctx) {
            Ok(capture) => http.submit_screenshot(ss, capture),
            Err(err) => ss.respond_err(crate::http_server::RpcError::internal(err.to_string())),
        }
    }
}

/// Submit ordinary viewport screenshots from the already-presented topmost
/// pause-side UI. Specialized requests remain queued for `drain_screenshots`.
pub(super) fn drain_presented_ui_screenshots(
    http: &mut crate::http_server::SessionIngress,
    sim_frame: u32,
    renderer: &Renderer,
) {
    let pending = http.take_pending_ui_screenshots(sim_frame);
    if pending.is_empty() {
        return;
    }
    for screenshot in pending {
        http.submit_screenshot(screenshot, renderer.begin_capture_presented_frame_rgba());
    }
}

/// Render either the current viewport or the complete level according to the
/// same request used by the HTTP screenshot endpoint.
fn begin_screenshot_rgba(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    request: &crate::http_server::ScreenshotRequest,
    ctx: &mut RenderContext<'_>,
) -> Result<crate::renderer::PendingCapture, MissionError> {
    let scratch_dev = crate::http_server::screenshot::screenshot_dev_state(dev, &request.flags);

    if request.full_map {
        begin_wide_map_rgba(
            engine,
            display,
            host,
            assets,
            &scratch_dev,
            !request.hide_ui,
            ctx,
        )
    } else {
        render_frame_with_hud(
            engine,
            display,
            &host.draw(),
            assets,
            &scratch_dev,
            !request.hide_ui,
            ctx,
        );
        Ok(ctx.renderer.begin_capture_frame_rgba())
    }
}

pub(crate) type PendingThumbnail =
    std::pin::Pin<Box<dyn std::future::Future<Output = Option<Thumbnail>>>>;

/// Render a dedicated throwaway frame for a save-slot thumbnail and
/// return it downsampled to the configured thumbnail dimensions.
///
/// This mirrors the HTTP screenshot path: render intentionally and submit
/// readback, clearing commands immediately so the live frame starts clean.
/// The returned future owns completion independently of the renderer.
pub(super) fn begin_save_thumbnail(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    ctx: &mut RenderContext<'_>,
) -> PendingThumbnail {
    let mut timer = super::setup::PhaseTimer::new("save thumbnail");
    render_frame(engine, display, &host.draw(), assets, dev, ctx);

    timer.step("compose");
    let capture = ctx.renderer.begin_capture_frame_rgba();
    timer.step("submit");

    Box::pin(async move {
        let captured = capture.await;
        timer.step("readback completion");
        let thumb = match captured {
            Ok((w, h, rgba)) => {
                Thumbnail::from_rgba_downscaled(w, h, &rgba, THUMB_WIDTH, THUMB_HEIGHT)
                    .map_err(|err| tracing::warn!("Save thumbnail capture failed: {err:#}"))
                    .ok()
            }
            Err(error) => {
                tracing::warn!(%error, "Save thumbnail capture failed");
                None
            }
        };
        timer.step("downscale");
        thumb
    })
}

/// Capture the composited frame and write it to disk as a PNG.
///
/// Walks `screen000..screen999` and writes to the first free slot.
/// We use PNG instead of the original TGA format so screenshots share the
/// same encoder path as HTTP screenshots.
pub(super) fn drain_print_screen_request(
    renderer: &mut crate::renderer::Renderer,
    request: PrintScreenRequest,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = ()>>> {
    let capture = renderer.begin_capture_frame_rgba();
    Box::pin(async move {
        let (w, h, rgba) = match capture.await {
            Ok(frame) => frame,
            Err(error) => {
                tracing::warn!(%error, "PrintScreen capture failed");
                return;
            }
        };
        match request {
            PrintScreenRequest::Plain => write_print_screen_png(w, h, rgba),
            PrintScreenRequest::Median3x3 => {
                write_print_screen_png(w, h, median_filter_rgba_3x3(w, h, &rgba))
            }
            PrintScreenRequest::WideSnapshot => {
                tracing::warn!(
                    "PrintScreen Ctrl wide snapshot reached viewport drain; saving current viewport"
                );
                write_print_screen_png(w, h, rgba);
            }
        }
    })
}

pub(super) fn print_screen_request_from_modifiers(
    ctrl_held: bool,
    shift_held: bool,
) -> PrintScreenRequest {
    if ctrl_held {
        PrintScreenRequest::WideSnapshot
    } else if shift_held {
        PrintScreenRequest::Median3x3
    } else {
        PrintScreenRequest::Plain
    }
}

fn write_print_screen_png(w: u32, h: u32, rgba: Vec<u8>) {
    let dir = crate::save_file::default_save_directory();
    if let Err(err) = std::fs::create_dir_all(&dir) {
        tracing::warn!("PrintScreen: failed to create {}: {err:#}", dir.display());
        return;
    }
    let path = (0..1000)
        .map(|idx| dir.join(format!("screen{idx:03}.png")))
        .find(|p| !p.exists());
    let Some(path) = path else {
        tracing::warn!("PrintScreen: all screen000..screen999 slots are taken");
        return;
    };
    match write_rgba_png(&path, w, h, &rgba) {
        Ok(()) => tracing::info!("PrintScreen → {}", path.display()),
        Err(err) => tracing::warn!("PrintScreen: {err}"),
    }
}

fn write_rgba_png(path: &std::path::Path, w: u32, h: u32, rgba: &[u8]) -> Result<(), MissionError> {
    if rgba_byte_len(w, h) != Some(rgba.len()) {
        return Err(MissionError::render(format!(
            "invalid RGBA buffer for {}x{} PNG: got {} bytes",
            w,
            h,
            rgba.len()
        )));
    }
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        std::fs::create_dir_all(parent).map_err(|err| {
            MissionError::render(format!("failed to create {}: {err:#}", parent.display()))
        })?;
    }
    let file = std::fs::File::create(path).map_err(|err| {
        MissionError::render(format!("failed to create {}: {err:#}", path.display()))
    })?;
    encode_rgba_png(std::io::BufWriter::new(file), w, h, rgba).map_err(|err| {
        MissionError::render(format!("failed to encode {}: {err:#}", path.display()))
    })
}

fn encode_rgba_png(
    writer: impl std::io::Write,
    width: u32,
    height: u32,
    rgba: &[u8],
) -> Result<(), png::EncodingError> {
    let mut encoder = png::Encoder::new(writer, width, height);
    encoder.set_color(png::ColorType::Rgba);
    encoder.set_depth(png::BitDepth::Eight);
    let mut png_writer = encoder.write_header()?;
    png_writer.write_image_data(rgba)?;
    // Drop cannot report errors writing IEND or flushing the buffered file.
    png_writer.finish()
}

pub(super) fn drain_wide_print_screen(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    ctx: &mut RenderContext<'_>,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = bool>>> {
    let capture = begin_wide_map_rgba(engine, display, host, assets, dev, ctx.draw_hud, ctx);
    Box::pin(async move {
        let captured = match capture {
            Ok(capture) => capture.await.map_err(MissionError::from),
            Err(error) => Err(error),
        };
        match captured {
            Ok((w, h, rgba)) => {
                write_print_screen_png(w, h, rgba);
                true
            }
            Err(err) => {
                tracing::warn!("PrintScreen Ctrl wide snapshot: {err}");
                false
            }
        }
    })
}

/// Render a screenshot request and write its full-resolution pixels to `path`.
///
/// The temporary render target includes the bottom panel so the normal
/// frame renderer observes its usual geometry; the returned PNG is cropped
/// to the level bounds and therefore contains the map scene only.
pub(super) fn capture_screenshot_to_path(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    ctx: &mut RenderContext<'_>,
    request: &crate::http_server::ScreenshotRequest,
    path: &std::path::Path,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<(), MissionError>>>> {
    let capture = begin_screenshot_rgba(engine, display, host, assets, dev, request, ctx);
    let path = path.to_owned();
    Box::pin(async move {
        let (w, h, rgba) = capture?.await?;
        write_rgba_png(&path, w, h, &rgba)
    })
}

fn begin_wide_map_rgba(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &mut HostPresentation<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    draw_hud: bool,
    ctx: &mut RenderContext<'_>,
) -> Result<crate::renderer::PendingCapture, MissionError> {
    let (viewport, level_w, level_h) = wide_map_viewport(&host.frontend.viewport)?;
    let render_h = viewport.screen_size.y as u32;
    let gpu_limit = ctx.renderer.gpu.device.limits().max_texture_dimension_2d;
    if level_w > gpu_limit || render_h > gpu_limit {
        return Err(MissionError::render(format!(
            "capture {level_w}x{render_h} exceeds GPU texture limit {gpu_limit}"
        )));
    }
    let draw = host.draw();
    let capture_view = draw.with_viewport(&viewport);
    let mut target = ctx.renderer.capture_target(level_w as u16, render_h as u16);
    let mut capture_ctx = RenderContext {
        renderer: &mut target,
        cursor_renderer: ctx.cursor_renderer,
        selection_mark_renderer: ctx.selection_mark_renderer,
        titbit_renderer: ctx.titbit_renderer,
        console_overlay: ctx.console_overlay,
        hud_tooltips: ctx.hud_tooltips,
        mouse_trail_renderer: ctx.mouse_trail_renderer,
        portrait_cache: ctx.portrait_cache,
        menu_resources: ctx.menu_resources,
        hud_fonts: ctx.hud_fonts,
        short_briefing_strings: ctx.short_briefing_strings,
        sherwood_layout: ctx.sherwood_layout,
        sherwood_sprites: ctx.sherwood_sprites,
        zoom_layout: ctx.zoom_layout,
        zoom_sprites: ctx.zoom_sprites,
        corner_layout: ctx.corner_layout,
        corner_sprites: ctx.corner_sprites,
        stature_layout: ctx.stature_layout,
        stature_sprites: ctx.stature_sprites,
        threaded_input: ctx.threaded_input,
        game: ctx.game,
        pause_menu: ctx.pause_menu,
        sherwood_enable: ctx.sherwood_enable,
        shift_held: ctx.shift_held,
        rewind_active: ctx.rewind_active,
        display_info_elapsed_secs: ctx.display_info_elapsed_secs,
        draw_hud,
    };
    render_frame(
        engine,
        display,
        &capture_view,
        assets,
        dev,
        &mut capture_ctx,
    );
    let captured = target.begin_capture_frame_rgba();
    Ok(Box::pin(async move {
        crop_wide_capture(captured.await?, level_w, level_h)
    }))
}

/// Size of a nonempty packed RGBA frame, checked before indexing or allocation.
fn rgba_byte_len(width: u32, height: u32) -> Option<usize> {
    if width == 0 || height == 0 {
        return None;
    }
    usize::try_from(width)
        .ok()?
        .checked_mul(usize::try_from(height).ok()?)?
        .checked_mul(4)
}

/// Drop bottom HUD rows without copying the captured map pixels.
fn crop_wide_capture(
    (width, height, mut rgba): crate::renderer::CapturedFrame,
    level_width: u32,
    level_height: u32,
) -> Result<crate::renderer::CapturedFrame, crate::renderer::CaptureError> {
    use crate::renderer::CaptureError;
    if width != level_width
        || height < level_height
        || rgba_byte_len(width, height) != Some(rgba.len())
    {
        return Err(CaptureError::InvalidLayout);
    }
    let crop_bytes = rgba_byte_len(level_width, level_height).ok_or(CaptureError::InvalidLayout)?;
    rgba.truncate(crop_bytes);
    Ok((level_width, level_height, rgba))
}

fn wide_map_viewport(
    live: &crate::host::ViewportState,
) -> Result<(crate::host::ViewportState, u32, u32), MissionError> {
    let level_w = live.level_size.x.ceil() as u32;
    let level_h = live.level_size.y.ceil() as u32;
    if level_w == 0 || level_h == 0 {
        return Err(MissionError::render("level size is empty"));
    }
    let render_h = level_h.saturating_add(engine_api::PANNEL_HEIGHT as u32);
    if level_w > u16::MAX as u32 || render_h > u16::MAX as u32 {
        return Err(MissionError::render(format!(
            "level {level_w}x{level_h} exceeds renderer limits"
        )));
    }
    let mut viewport = live.clone();
    viewport.view_position = engine_coordinates::MapPoint::ZERO;
    viewport.old_view_position = viewport.view_position;
    viewport.zoom_factor = 1.0;
    viewport.old_zoom_factor = 1.0;
    viewport.set_screen_size(level_w as f32, render_h as f32);
    Ok((viewport, level_w, level_h))
}

fn median_filter_rgba_3x3(w: u32, h: u32, rgba: &[u8]) -> Vec<u8> {
    let width = w as usize;
    let height = h as usize;
    if rgba_byte_len(w, h) != Some(rgba.len()) {
        tracing::warn!(
            "PrintScreen median filter: invalid frame {}x{} with {} bytes",
            w,
            h,
            rgba.len()
        );
        return rgba.to_vec();
    }

    let mut out = rgba.to_vec();
    let mut samples = [0u8; 9];
    for y in 0..height {
        for x in 0..width {
            for channel in 0..3 {
                let mut n = 0;
                for dy in -1isize..=1 {
                    let sy = (y as isize + dy).clamp(0, height as isize - 1) as usize;
                    for dx in -1isize..=1 {
                        let sx = (x as isize + dx).clamp(0, width as isize - 1) as usize;
                        samples[n] = rgba[(sy * width + sx) * 4 + channel];
                        n += 1;
                    }
                }
                samples.sort_unstable();
                out[(y * width + x) * 4 + channel] = samples[4];
            }
            out[(y * width + x) * 4 + 3] = rgba[(y * width + x) * 4 + 3];
        }
    }
    out
}

/// Sample diagnostics at the live presentation boundary, never during captures.
pub(super) fn prepare_display_info(host: &mut HostPresentation<'_>, now: u32) {
    host.frontend
        .diagnostics_mut()
        .record_frame(now, host.sound.num_pending_sounds());
}

fn render_display_info_overlay(
    host: &HostDraw<'_>,
    renderer: &mut crate::renderer::Renderer,
    fonts: &crate::hud_text::HudFonts,
    elapsed_secs: u32,
) {
    debug_assert!(
        renderer.is_gpu_phase(),
        "render_display_info_overlay runs after flush_base_layer"
    );
    let avg_ms = host.frontend.diagnostics().average_frame_ms();
    let fps = 1000 / avg_ms;

    let sw = renderer.screen_width() as i32;
    let sh = renderer.screen_height() as i32;
    let font = &fonts.tooltip_font;
    let shadow = fonts.shadow_font.as_ref();
    let text = |renderer: &mut crate::renderer::Renderer, line: &str, x: i32, y: i32| {
        crate::hud_text::render_text_background(font, shadow, line, x, y, |f, t, fx, fy| {
            crate::ingame_menu::layout::render_text_screen_font(renderer, f, t, fx, fy);
        });
    };

    let opts = host.options;
    let version = format!(
        "v{}.{}.{:03} ({})",
        opts.major_version, opts.minor_version, opts.build_number, opts.release_name
    );
    text(renderer, &version, (sw - 150).max(0), (sh - 32).max(0));

    let minutes = elapsed_secs / 60;
    let seconds = elapsed_secs % 60;
    text(
        renderer,
        &format!("{minutes:02}:{seconds:02}"),
        (sw - 200).max(0),
        8,
    );
    text(
        renderer,
        &format!("Time {avg_ms:03} -> FPS {fps:02}"),
        (sw - 200).max(0),
        16,
    );

    let left = (sw - 160).max(0);
    let top = (sh - 200).max(42);
    text(renderer, "Music mode", left, top - 12);
    renderer.draw_rect_outline_screen(left, top, left + 129, top + 33, 0xffff);

    let quiet = host.sound.quiet_mode_weight().min(256);
    let alert = host.sound.alert_mode_weight().min(256);
    let fight = host.sound.fight_mode_weight().min(256);
    fill_display_bar(renderer, left + 1, top + 3, quiet, 0x97cc);
    fill_display_bar(renderer, left + 1, top + 13, alert, 0xfe40);
    fill_display_bar(renderer, left + 1, top + 23, fight, 0xfa80);

    let mode_color = if host.sound.is_new_music_starting() {
        0x03ef
    } else {
        match host.sound.music_mode() {
            MusicMode::Quiet => 0x07ef,
            MusicMode::Alert => 0xfbe0,
            MusicMode::Fight => 0xf80f,
        }
    };
    text(
        renderer,
        &format!("{}%", host.sound.stream_relative_position()),
        left + 96,
        top - 12,
    );
    fill_rect(renderer, left + 84, top - 8, 12, 4, mode_color);

    fill_rect(renderer, left - 24, top + 48, 180, 12, 0x2408);
    text(
        renderer,
        &format!(
            "PS: {:4} MAX: {:4}",
            host.sound.num_pending_sounds(),
            host.frontend.diagnostics().max_pending_sounds()
        ),
        left - 24,
        top + 48,
    );

    let stats = host.sound.sound_cache().get_cache_stats();
    fill_rect(renderer, left - 24, top + 88, 190, 42, 0x7bd4);
    for (idx, label) in ["FX", "SR", "SP", "GL"].iter().enumerate() {
        let stat = &stats[idx];
        text(
            renderer,
            &format!(
                "H {:06} M {:06} S: {:05} Kb {label}",
                stat.hits,
                stat.misses,
                stat.data_size >> 10
            ),
            left - 24,
            top + 88 + idx as i32 * 10,
        );
    }
}

fn fill_display_bar(
    renderer: &mut crate::renderer::Renderer,
    x: i32,
    y: i32,
    weight: u32,
    color: u16,
) {
    let width = ((weight * 128) / 256) as i32;
    if width > 0 {
        fill_rect(renderer, x, y, width, 8, color);
    }
}

fn fill_rect(renderer: &mut crate::renderer::Renderer, x: i32, y: i32, w: i32, h: i32, color: u16) {
    if w <= 0 || h <= 0 {
        return;
    }
    let rect = engine_sprite::BBox::from_coords(x as f32, y as f32, (x + w) as f32, (y + h) as f32);
    renderer.fill_screen(Some(&rect), color);
}

/// Per-frame mouse/cursor update hoisted out of `render_frame` so that
/// pass can observe an immutable `&PresentationView<'_>`.
///
/// `host_mouse::update_mouse` updates host-side per-frame state
/// (`focused_entity_id`, `selected_sector_idx`, cursor shadow/opacity,
/// etc.). The cursor texture upload lives here too since it reads the
/// same `new_cursor` id. Sim mutations such as
/// `PlayerCommand::PerformOrientation` must run earlier in the frame,
/// before rollback/replay command logging commits the tick.
pub(super) fn update_mouse_and_cursor(
    engine: &Engine,
    host: &mut Host,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    external_actions: &mut Vec<engine_api::ExternalAction>,
    cursor: CursorFrontend<'_>,
    shift_held: bool,
) {
    let CursorFrontend {
        renderer,
        cursor_res,
        cursor_renderer,
        threaded_input,
        portrait_cache,
        last_cursor_id,
    } = cursor;
    let mouse_screen = threaded_input.position();
    let portrait_hit = hit_test_portrait_detailed(
        &engine.presentation_view(),
        host.transport.local_seat(),
        portrait_cache,
        renderer.screen_width(),
        renderer.screen_height(),
        mouse_screen.x,
        mouse_screen.y,
    );
    // RHGame keeps widget-owned mouse handling outside the original Engine::UpdateMouse.
    // The minimap (including its folded button and active drag) must not ask
    // the occluded world cell which movement/action cursor to display.
    let over_minimap = host
        .frontend
        .presentation
        .engine_display
        .minimap()
        .is_over_widget(mouse_screen)
        || host.frontend.pointer_capture().minimap_drag_active();
    let cursor_map = || {
        #[cfg(not(target_arch = "wasm32"))]
        if renderer.third_person.active() {
            return renderer.third_person.pick(mouse_screen, engine, assets);
        }
        host.frontend.viewport.screen_to_map(mouse_screen)
    };
    let mut new_cursor = if portrait_hit.is_some() || over_minimap {
        engine_resource_ids::RHMOUSE_DEFAULT
    } else if let Some(mouse_map) = cursor_map() {
        crate::host_mouse::update_mouse(
            engine,
            host,
            assets,
            dev,
            external_actions,
            mouse_map,
            crate::game_input::ClickModifiers::hover(shift_held),
        )
    } else {
        engine_resource_ids::RHMOUSE_DEFAULT
    };

    // The Yes/No cursor for armed portrait actions is keyed off the
    // portrait's own attached PC, not the world cell occluded by the
    // portrait bar.  When the pointer is over a portrait while a
    // Heal/Shield/BigShield action is armed, override the cursor
    // computed by `update_mouse` (which queries `find_focusable_*`
    // against the world `mouse_map`) so the cursor reflects whether
    // the portrait's PC is a valid target.
    let local_seat = host.transport.local_seat();
    let armed = if shift_held {
        engine.planned_action_for_seat(local_seat)
    } else {
        engine.selected_action_for_seat(local_seat)
    };
    if matches!(
        armed,
        engine_profiles::Action::Heal
            | engine_profiles::Action::Shield
            | engine_profiles::Action::BigShield
    ) && !over_minimap
        && let Some(hit) = portrait_hit
        && !hit.is_burned
    {
        let pc_id = hit.pc_id;
        let override_cursor = match armed {
            engine_profiles::Action::Heal => {
                if crate::game_input::is_valid_heal_portrait_target(engine, pc_id) {
                    Some(engine_resource_ids::RHMOUSE_HEAL_YES)
                } else {
                    Some(engine_resource_ids::RHMOUSE_HEAL_NO)
                }
            }
            engine_profiles::Action::Shield | engine_profiles::Action::BigShield => {
                let actor = engine.hero_selection(local_seat).first().copied();
                let choosing_protectee = actor.is_some_and(|actor| {
                    crate::game_input::is_choosing_shield_protectee(
                        engine, local_seat, actor, shift_held,
                    )
                });
                if !choosing_protectee {
                    None
                } else {
                    let (yes, no) = if armed == engine_profiles::Action::BigShield {
                        (
                            engine_resource_ids::RHMOUSE_BIG_SHIELD_YES,
                            engine_resource_ids::RHMOUSE_BIG_SHIELD_NO,
                        )
                    } else {
                        (
                            engine_resource_ids::RHMOUSE_SHIELD_YES,
                            engine_resource_ids::RHMOUSE_SHIELD_NO,
                        )
                    };
                    Some(
                        if crate::game_input::is_valid_shield_portrait_protectee(
                            engine, local_seat, pc_id,
                        ) {
                            yes
                        } else {
                            no
                        },
                    )
                }
            }
            _ => None,
        };
        if let Some(c) = override_cursor {
            new_cursor = c;
        }
    }

    if new_cursor != *last_cursor_id {
        cursor_renderer.load_cursor(new_cursor, cursor_res, renderer);
        *last_cursor_id = new_cursor;
    }
}

/// Bundle of render-only state threaded through [`render_frame`] —
/// mutable GPU/render resources, immutable per-frame UI trackers,
/// immutable resource tables, and a handful of outer-loop inputs
/// (game, pause menu, shift_held).  Short-lived (`'a`) borrows from
/// the [`run_mission`] stack frame.
///
/// The struct exists so the screenshot path can call `render_frame`
/// with a one-liner:
/// `render_frame(&engine, &display, &host.draw(), &assets, &scratch_dev, &mut ctx)`
/// instead of threading ~25 arguments through the HTTP plumbing.
pub struct RenderContext<'a> {
    // Mutable GPU / render resources.
    pub renderer: &'a mut crate::renderer::Renderer,
    pub titbit_renderer: &'a mut crate::titbit_renderer::TitbitRenderer,
    pub console_overlay: &'a crate::console_overlay::ConsoleOverlay,

    // Immutable snapshots after explicit HUD/zoom preparation. No tooltip
    // tracker can be advanced by a draw or capture through this capability.
    pub hud_tooltips: HudTooltipPresentation,

    // Immutable resources.
    pub cursor_renderer: &'a crate::cursor::CursorRenderer,
    pub selection_mark_renderer: &'a crate::markers::SelectionMarkRenderer,
    pub mouse_trail_renderer: Option<&'a crate::mouse_trail::MouseTrailRenderer>,
    pub portrait_cache: &'a crate::ui_panel::PortraitCache,
    pub menu_resources: Option<&'a IngameMenuResources>,
    pub hud_fonts: Option<&'a crate::hud_text::HudFonts>,
    pub short_briefing_strings: &'a std::collections::HashMap<u32, String>,
    pub sherwood_layout: &'a sherwood_hud::SherwoodHudLayout,
    pub sherwood_sprites: &'a sherwood_hud::SherwoodButtonSprites,
    pub zoom_layout: &'a zoom_hud::ZoomHudLayout,
    pub zoom_sprites: &'a zoom_hud::ZoomButtonSprites,
    pub corner_layout: &'a corner_hud::CornerHudLayout,
    pub corner_sprites: &'a corner_hud::CornerButtonSprites,
    pub stature_layout: &'a stature_hud::StatureHudLayout,
    pub stature_sprites: &'a stature_hud::StatureSprites,
    pub threaded_input: &'a crate::input::ThreadedInput,
    pub game: &'a Game,
    pub pause_menu: Option<&'a PauseMenu>,

    // Copy values threaded through from the outer loop.
    pub sherwood_enable: SherwoodButtonEnable,
    pub shift_held: bool,
    pub rewind_active: bool,
    pub display_info_elapsed_secs: u32,

    /// Draw screen-space gameplay UI after the map scene. Mission-map exports
    /// disable this while retaining the normal renderer/viewport dimensions.
    pub draw_hud: bool,
}

impl RenderContext<'_> {
    pub(super) fn present(&mut self) -> bool {
        self.renderer.try_present()
    }
}

/// Render one frame: draws the background, then walks every GPU overlay
/// (selection circles, ground marks, view cone, doors, entities, status
/// bars, HUD, minimap, Sherwood/zoom buttons, tooltips, pause overlay,
/// console, cursor, rewind icon, fade-to-black).
///
/// **PresentationView is read-only.** The `dev` argument is also read-only —
/// pass a clone with overrides applied (e.g. `&scratch_dev`) if you
/// want the frame to render with alternate debug flags without
/// touching the live sim state.
///
/// The caller is responsible for:
/// - running `pre_render_engine_setup` before this function (drain
///   deferred bg blits, sort display order);
/// - preparing the zoom presentation through the screenshot/thumbnail/wide
///   update boundary before drawing;
/// - calling `renderer.present()` after this function returns;
/// - skipping the whole trio in fast-forward (`host.frontend.presentation.skip_render`).
pub(super) fn render_frame(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &HostDraw<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    ctx: &mut RenderContext<'_>,
) {
    render_frame_with_hud(engine, display, host, assets, dev, ctx.draw_hud, ctx);
}

fn render_frame_with_hud(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &HostDraw<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    draw_hud: bool,
    ctx: &mut RenderContext<'_>,
) {
    // Rendering only reads the zoom presentation prepared at the update
    // boundary. A missing or stale snapshot is an ordering error, never a
    // reason to invent default button state.
    let zoom_frame_id = PresentationFrameId::new(engine.frame_counter());
    let presentation = FramePresentationInputs::prepare(host, engine);
    let zoom_mouse = ctx.threaded_input.position();
    let zoom_presentation = *ctx
        .renderer
        .zoom_presentation(zoom_frame_id)
        .unwrap_or_else(|err| panic!("render_frame requires prepared zoom presentation: {err}"));

    let layout = &host.frontend.split_screen;
    let presentation_players: Vec<_> = if host.frontend.local_player_count > 1 {
        engine
            .active_peer_selections()
            .filter_map(|(seat, selected, _)| {
                selected
                    .first()
                    .copied()
                    .and_then(|id| engine.get_entity(id))
                    .map(|entity| {
                        let point = entity.element_data().position_map();
                        (seat.0, [point.x, point.y])
                    })
            })
            .collect()
    } else {
        Vec::new()
    };
    let presentation_views = if host.frontend.local_player_count > 1 {
        layout.presentation_views(
            &presentation_players,
            host.viewport().screen_size.x,
            host.viewport().screen_size.y,
            host.viewport().zoom_factor,
        )
    } else {
        Vec::new()
    };
    let views = if presentation_views.is_empty() {
        &layout.views
    } else {
        &presentation_views
    };
    // View membership can split before the camera transforms do: the layout
    // keeps nearby players on a shared camera until they exceed the framing
    // margin. Only show the divider once the rendered cameras truly diverge.
    let cameras_desynchronized = if views.len() > 1 {
        let first = views[0].viewport(host.viewport()).view_position;
        views.iter().skip(1).any(|view| {
            let position = view.viewport(host.viewport()).view_position;
            (position.x - first.x).abs() > 0.01 || (position.y - first.y).abs() > 0.01
        })
    } else {
        false
    };
    if host.frontend.local_player_count > 1
        && views.len() > 1
        && host.viewport().screen_size == host.frontend.viewport.screen_size
    {
        for (index, view) in views.iter().enumerate() {
            let viewport = view.viewport(host.viewport());
            let mut player_host = host.with_viewport(&viewport);
            player_host.local_seat = robin_engine::player_command::PlayerId(view.members[0]);
            let player_presentation = FramePresentationInputs::prepare(&player_host, engine);
            ctx.renderer.begin_split_view();
            render_world_pass(engine, &player_host, assets, dev, &player_presentation, ctx);
            if viewport.level_size.x > 0.0 && viewport.level_size.y > 0.0 {
                let width = viewport.screen_size.x as i32;
                let height = viewport.screen_size.y as i32;
                let left = (-viewport.view_position.x * viewport.zoom_factor)
                    .clamp(0.0, width as f32) as i32;
                let top = (-viewport.view_position.y * viewport.zoom_factor)
                    .clamp(0.0, height as f32) as i32;
                let right = ((viewport.level_size.x - viewport.view_position.x)
                    * viewport.zoom_factor)
                    .clamp(0.0, width as f32) as i32;
                let bottom = ((viewport.level_size.y - viewport.view_position.y)
                    * viewport.zoom_factor)
                    .clamp(0.0, height as f32) as i32;
                for (x, y, w, h) in [
                    (0, 0, left, height),
                    (right, 0, width - right, height),
                    (0, 0, width, top),
                    (0, bottom, width, height - bottom),
                ] {
                    if w > 0 && h > 0 {
                        ctx.renderer.render_gpu_rect(x, y, w, h, [0, 0, 0, 255]);
                    }
                }
            }
            ctx.renderer.finish_split_view(index, &view.polygon);
        }
        if cameras_desynchronized {
            for view in views {
                for edge in 0..view.polygon.len() {
                    let a = view.polygon[edge];
                    let b = view.polygon[(edge + 1) % view.polygon.len()];
                    let dx = b[0] - a[0];
                    let dy = b[1] - a[1];
                    let length = (dx * dx + dy * dy).sqrt().max(1.0);
                    let nx = -dy / length;
                    let ny = dx / length;
                    // Feather the seam across seventeen pixels. Polygon edges
                    // are shared by adjacent views, so the mirrored passes
                    // build a broad, dark, symmetric divider without a hard
                    // outline.
                    for (offset, alpha) in [
                        (-8.0, 24),
                        (-7.0, 32),
                        (-6.0, 48),
                        (-5.0, 72),
                        (-4.0, 104),
                        (-3.0, 140),
                        (-2.0, 180),
                        (-1.0, 208),
                        (0.0, 255),
                        (1.0, 208),
                        (2.0, 180),
                        (3.0, 140),
                        (4.0, 104),
                        (5.0, 72),
                        (6.0, 48),
                        (7.0, 32),
                        (8.0, 24),
                    ] {
                        ctx.renderer.render_gpu_line_rgba(
                            (a[0] + nx * offset) as i32,
                            (a[1] + ny * offset) as i32,
                            (b[0] + nx * offset) as i32,
                            (b[1] + ny * offset) as i32,
                            [0, 0, 0, ((alpha as f32) * layout.divider_alpha) as u8],
                        );
                    }
                }
            }
        }
    } else {
        render_world_pass(engine, host, assets, dev, &presentation, ctx);
    }
    // Scene captures stop after world-space effects, before gameplay feedback and HUD.
    if draw_hud {
        render_overlay_pass(
            engine,
            display,
            host,
            assets,
            dev,
            &presentation,
            ZoomOverlayInputs {
                presentation: zoom_presentation,
                mouse: zoom_mouse,
            },
            ctx,
        );
    }
}

fn render_world_pass(
    engine: &PresentationView<'_>,
    host: &HostDraw<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    presentation: &FramePresentationInputs,
    ctx: &mut RenderContext<'_>,
) {
    let renderer = &mut *ctx.renderer;
    let selection_mark_renderer = ctx.selection_mark_renderer;
    let titbit_renderer = &mut *ctx.titbit_renderer;
    let hud_fonts = ctx.hud_fonts;
    let threaded_input = ctx.threaded_input;
    let pause_menu = ctx.pause_menu;
    let local_seat = host.local_seat;
    // Pre-update captures may still hold a stale selection. Filter their
    // presentation without committing live selected-view state.
    let selected_view_element = host.frontend.selected_view_element().filter(|&id| {
        host.frontend.input.feedback.draw_hidden
            || (engine.get_entity(id).is_some() && engine.fog_entity_visible(id))
    });
    // Queue the GPU background texture for the current camera view.
    // Host-mutating pre-render bookkeeping (background blits, display sorting)
    // is hoisted to the main loop so `render_frame` itself observes an
    // immutable `&PresentationView<'_>` / `&DevState` — this lets
    // the `/screenshot` HTTP endpoint render with dev-flag overrides
    // without disturbing the live sim state.
    // Drop any modal snapshot once gameplay owns the frame again.  While the
    // non-blocking pause menu is open we keep the original gameplay snapshot
    // alive across frames; otherwise the dim pass would either no-op or start
    // tinting the previous pause frame.
    if pause_menu.is_none() {
        renderer.clear_frozen_scene();
    }

    #[cfg(not(target_arch = "wasm32"))]
    let transition = {
        let size = [
            u32::from(renderer.screen_width()),
            u32::from(renderer.screen_height()),
        ];
        let terrain = renderer
            .third_person
            .needs_terrain()
            .then(|| renderer.terrain_view())
            .flatten();
        let frame = renderer.third_person.render(
            &renderer.gpu,
            terrain,
            engine,
            assets,
            local_seat,
            size,
            host.viewport(),
            selection_mark_renderer,
            host.frontend.presentation.selection_mark.animation_frame(),
        );
        if let Some((view, opacity)) = &frame
            && *opacity >= 1.
        {
            renderer.flush_base_layer();
            renderer.enqueue_external_texture(
                view,
                crate::gfx_types::Rect::new(0, 0, size[0], size[1]),
                [0., 0., 1., 1.],
                [1.; 4],
                crate::gfx_types::BlendMode::None,
            );
            projected_sprites::draw(
                engine,
                host,
                assets,
                presentation,
                renderer,
                titbit_renderer,
                *opacity,
            );
            render_combat_status_bars(host, engine, renderer, true);
            return;
        }
        frame
    };
    renderer.sync_map_appearance(engine.patches());
    draw_background(host.viewport(), renderer);
    crate::blit_to_map::render_background_decals(host.frontend, host.viewport(), renderer);

    // ═══════════════════════════════════════════════════════════
    //  FLUSH: enter GPU overlay phase.  Everything after this point
    //  renders as GPU textures / overlays on top.
    // ═══════════════════════════════════════════════════════════
    renderer.flush_base_layer();

    // Original-game parity: elevation-zero
    // background animations before ShowDetectionPolygon. Elevated patch FX
    // stay in the normal sorted entity pass.
    render_bg_animations_gpu(engine, host, presentation, renderer);

    // Darken the map inside the selected view element's vision cone (if
    // any). The original game draws this immediately after background animations and
    // before door overlays, selection marks, ground marks, and elements.
    render_view_cone_overlay(
        host,
        presentation,
        engine,
        assets,
        selected_view_element,
        dev,
        renderer,
    );
    render_shadow_polygon_sphere_debug(host, engine, selected_view_element, dev, renderer);

    // Draw rotating selection circles BELOW the characters' feet for
    // every selected hero and directly controlled ally. The original game draws selection marks after
    // ShowDetectionPolygon and before ground marks/entities.  Skipped when
    // the PC is inside a building or in POSTURE_FLYING.
    for &pc_id in engine
        .hero_selection(local_seat)
        .iter()
        .chain(engine.tactical_selection(local_seat))
    {
        if !engine.pc_draws_selection_mark(pc_id) {
            continue;
        }
        let entity = match engine.get_entity(pc_id) {
            Some(e) => e,
            None => continue,
        };
        let elem = entity.element_data();
        let pos = &elem.position_map();
        let mut map_pt = *pos;
        // Offset +(0, -50) when the PC is on shoulders.
        if elem.posture() == Posture::OnShoulders {
            map_pt.y -= 50.0;
        }
        let Some(screen_pt) = host.viewport().map_to_screen(map_pt) else {
            continue;
        };
        // Swordfighting iff the PC has any opponents.
        let in_combat = entity.human_data().is_some_and(|h| !h.opponents.is_empty());
        selection_mark_renderer.draw(
            renderer,
            host.frontend.presentation.selection_mark.animation_frame(),
            in_combat,
            screen_pt.x as i32,
            screen_pt.y as i32,
        );
    }

    // Draw the destination markers (ground marks).  Drawn AFTER the
    // selection marks but BEFORE entity rendering, so ground marks
    // render on top of selection circles but behind characters.
    render_ground_marks(host, engine, renderer);

    // ── GPU phase: entity sprites (cached as ARGB textures) ──
    // Display-order sort is hoisted to the main loop so it runs
    // before this immutable-render pass — see
    // `pre_render_engine_setup`.  Titbit cursor is reset at the start
    // of the entity pass so the per-human-entity interleave inside
    // `render_entities_gpu` starts at titbit 0 and walks
    // monotonically forward across the entity list.
    // ── GPU phase: surface fill (under sprites) ──
    // Translucent yellow tint for the selected character's `MotionArea`,
    // drawn before sprites so characters / non-static obstacle sprites
    // sit on top.  Outlines + path are drawn after sprites.
    render_debug_surfaces_fill(host, engine, assets, dev, renderer);

    titbit_renderer.begin_frame();
    render_entities_gpu(
        host,
        presentation,
        engine,
        assets,
        dev,
        renderer,
        titbit_renderer,
    );

    // ── GPU phase: selection / hover outlines ──
    // Draws coloured outline masks for selected PCs and the hovered
    // entity (focused by the cursor).
    render_selection_outlines_gpu(host, presentation, engine, renderer);
    // One-frame Mark() consumption happens after the last display-refresh
    // sample, so every presentation of this fixed tick sees the same marks.

    // ── GPU phase: combat status bars ─────────────────────────
    // Red life + blue stamina bars below swordfighting PCs, their
    // opponents, and any NPC flagged by bow/stone hover or
    // double-status-bar marking.
    render_combat_status_bars(host, engine, renderer, false);

    // ── GPU phase: trajectory preview ──
    // Draws dots along projectile arcs every 7 world units.
    render_trajectory_preview(host, renderer);
    render_item_effect_preview(host, renderer, hud_fonts);

    // ── GPU phase: Listen ability radar ping ──
    // Draws an expanding white circle at the PC's feet during the
    // final TIME_LISTEN (5) frames of the Listen countdown.
    render_listen_ping(host, engine, renderer);

    // ── GPU phase: debug animation lines ──
    // Draws polylines for all FX entities when the cheat flag is on.
    render_debug_animation_lines(host, engine, dev, renderer);

    // ── GPU phase: debug door gizmos ──
    // Dispatched when the door-display debug flag is set; draws each
    // gate's endpoint markers + connecting line.
    render_debug_doors(host, engine, dev, renderer);

    // ── GPU phase: pathfinder motion-graph overlay ──
    // Dispatched when the motion-graph debug flag is set (toggle:
    // console cheat "euler"). Draws graph edges + node corner stubs
    // at PC[0]'s pathfinder/half-diagonal index.
    render_debug_motion_graph(host, engine, assets, dev, renderer);

    // ── GPU phase: surface debug outlines + path (above sprites) ──
    // Companion to `render_debug_surfaces_fill` — outlines every
    // `MotionArea`, draws active obstacle outlines, the bright outline
    // on the selected character's surface, and the committed path
    // polyline.  All on top of sprites; only the highlight tint is
    // drawn beneath them.
    render_debug_surfaces_outline(host, engine, assets, dev, renderer);

    // ── GPU phase: per-NPC "whatsup" debug overlay ──
    // Gated on `GlobalOptions::whatsup` so it is off by default.
    render_debug_whatsup_overlay(host, engine, renderer);

    // ── GPU phase: noise-display debug overlay ──
    // Dispatched when the noise-display debug flag is set via the
    // console `NOISE` cheat.  Draws the SECTOR_SOUND polygon
    // outlines, per-PC footstep rings + material labels,
    // broadcast-noise rings animated in from `dev.displayed_noises`,
    // and the selected NPC's cover-noise deafness envelope.
    render_noise_display(
        host,
        engine,
        assets,
        dev,
        hud_fonts,
        selected_view_element,
        renderer,
    );

    // ── GPU phase: flush remaining (in-front) titbits ──
    // Interleaved titbits that sit behind each entity are already
    // drawn from inside `render_entities_gpu`.  This flushes every
    // titbit whose display_order is still ahead of the last entity
    // drawn (stars/counters/etc. that belong in front of every
    // actor).
    titbit_renderer.render_up_to(host, engine, assets, renderer, f32::INFINITY);

    render_fog_of_war(host, engine, renderer);

    // ── GPU phase: door / jump zone alpha overlays ──
    // Tint the completed scene so foreground sprites and fog cannot hide
    // interactive door highlights.
    // Includes the shift-held `DisplayAllDoorsAndJumpZones` path and
    // the patch-FX overlay.
    let physical_shift_held = threaded_input.keyboard_state().keys.iter().any(|key| {
        matches!(
            key,
            winit::keyboard::KeyCode::ShiftLeft | winit::keyboard::KeyCode::ShiftRight
        )
    });
    render_door_overlays(host, engine, assets, renderer, physical_shift_held);
    #[cfg(not(target_arch = "wasm32"))]
    if let Some((view, opacity)) = transition {
        let dst = crate::gfx_types::Rect::new(
            0,
            0,
            renderer.screen_width().into(),
            renderer.screen_height().into(),
        );
        renderer.enqueue_external_texture(
            &view,
            dst,
            [0., 0., 1., 1.],
            [1., 1., 1., opacity],
            crate::gfx_types::BlendMode::Blend,
        );
        projected_sprites::draw(
            engine,
            host,
            assets,
            presentation,
            renderer,
            titbit_renderer,
            opacity,
        );
    }
}

/// Shared read-only HUD inputs of one [`render_overlay_pass`], copied out of
/// its [`RenderContext`] so the per-widget draw helpers below can borrow them
/// while the pass keeps the mutable renderer.
///
/// Not serde: a frame-scoped bundle of borrowed draw resources.
#[derive(Clone, Copy)]
struct OverlayHudInputs<'a> {
    cursor_renderer: &'a crate::cursor::CursorRenderer,
    hud_tooltips: HudTooltipPresentation,
    portrait_cache: &'a crate::ui_panel::PortraitCache,
    menu_resources: Option<&'a IngameMenuResources>,
    hud_fonts: Option<&'a crate::hud_text::HudFonts>,
    threaded_input: &'a crate::input::ThreadedInput,
    sherwood_layout: &'a sherwood_hud::SherwoodHudLayout,
    sherwood_enable: SherwoodButtonEnable,
    sherwood_sprites: &'a sherwood_hud::SherwoodButtonSprites,
    zoom_layout: &'a zoom_hud::ZoomHudLayout,
    zoom_sprites: &'a zoom_hud::ZoomButtonSprites,
    corner_layout: &'a corner_hud::CornerHudLayout,
    corner_sprites: &'a corner_hud::CornerButtonSprites,
    stature_layout: &'a stature_hud::StatureHudLayout,
    stature_sprites: &'a stature_hud::StatureSprites,
    game: &'a Game,
    display_info_elapsed_secs: u32,
    local_seat: robin_engine::player_command::PlayerId,
}

fn render_overlay_pass(
    engine: &PresentationView<'_>,
    display: &engine_api::HostDisplayState,
    host: &HostDraw<'_>,
    assets: &engine_api::LevelAssets,
    dev: &engine_api::DevState,
    presentation: &FramePresentationInputs,
    zoom: ZoomOverlayInputs,
    ctx: &mut RenderContext<'_>,
) {
    let renderer = &mut *ctx.renderer;
    let cursor_renderer = ctx.cursor_renderer;
    let titbit_renderer = &mut *ctx.titbit_renderer;
    let console_overlay = ctx.console_overlay;
    let mouse_trail_renderer = ctx.mouse_trail_renderer;
    let portrait_cache = ctx.portrait_cache;
    let menu_resources = ctx.menu_resources;
    let hud_fonts = ctx.hud_fonts;
    let short_briefing_strings = ctx.short_briefing_strings;
    let threaded_input = ctx.threaded_input;
    let pause_menu = ctx.pause_menu;
    let game = ctx.game;
    let shift_held = ctx.shift_held;
    let rewind_active = ctx.rewind_active;
    let local_seat = host.local_seat;
    let hud = OverlayHudInputs {
        cursor_renderer,
        hud_tooltips: ctx.hud_tooltips,
        portrait_cache,
        menu_resources,
        hud_fonts,
        threaded_input,
        sherwood_layout: ctx.sherwood_layout,
        sherwood_enable: ctx.sherwood_enable,
        sherwood_sprites: ctx.sherwood_sprites,
        zoom_layout: ctx.zoom_layout,
        zoom_sprites: ctx.zoom_sprites,
        corner_layout: ctx.corner_layout,
        corner_sprites: ctx.corner_sprites,
        stature_layout: ctx.stature_layout,
        stature_sprites: ctx.stature_sprites,
        game,
        display_info_elapsed_secs: ctx.display_info_elapsed_secs,
        local_seat,
    };
    // ── GPU phase: multi-selection rubber band box ──
    crate::game_render::draw_multi_selection_box(host, engine, renderer);

    // ── GPU phase: swordfight mouse-trail ──
    // While dragging during a swordfight, draw the recorded polyline
    // as a fading orange streak and decay its alpha.  Gated on
    // `is_dragging`, not `left_mouse_down`, so the portrait re-arm
    // edge case lines up with the dragging-state semantics.
    if let Some(trail) = mouse_trail_renderer
        && host.frontend.input.is_dragging()
        && crate::game_input::is_selected_unit_swordfighting(engine, local_seat)
        && !host.frontend.mouse_way().is_empty()
    {
        trail.render(host.frontend.mouse_way(), renderer);
    }

    // ── GPU phase: per-PC macro dotted chains (world space) ──
    // Walks each PC's recorded macro slots and draws a dotted
    // polyline from the PC through its titbit waypoints.  Advances
    // the persistent dotted-line phase stored on `PcMacroState`.
    // Allied patrol routes share this foreground, floating-chain layer.
    render_selected_allied_patrol_routes(host, engine, assets, local_seat, renderer);
    crate::ui_panel::render_macro_dotted_chains(host.draw_manager(), engine, renderer);

    // The items above are mission-space feedback and belong to the effected
    // gameplay image. Everything after this boundary is screen-space UI and
    // is composited sharply after scaling/presentation effects.
    renderer.begin_ui_layer();

    crate::combat_gesture_overlay::render(
        host.frontend,
        host.local_seat,
        engine,
        renderer,
        hud_fonts,
    );

    // ── GPU phase: UI panel, minimap ──
    let panel_mouse = threaded_input.position();
    crate::ui_panel::HudDrawCtx {
        frontend: host.frontend,
        engine,
        local_seat,
        profiles: &assets.profile_manager,
        renderer,
        portraits: portrait_cache,
        mouse_x: panel_mouse.x,
        mouse_y: panel_mouse.y,
    }
    .draw_panel(Some(titbit_renderer), shift_held);
    if host.frontend.planning().enabled() {
        crate::touch_plan_hud::render(
            renderer,
            hud_fonts,
            host.frontend.planning().touch_latched(),
        );
    }

    // ── GPU phase: blazon-bar / requirements icon strips ──
    // Top-of-screen icon strips rebuilt each frame from campaign
    // state.
    //
    hud.draw_top_icon_strips(engine, assets, renderer);

    // Minimap is only created in non-Sherwood missions.  In Sherwood
    // the top-right scroll slot is replaced by the campaign-map /
    // go-to-exit widgets, so skip the corner-button blit entirely.
    if !game.is_sherwood {
        render_minimap(host, display, engine, assets, renderer);
    }

    // ── Sherwood HUD buttons ──
    // The DisplayCampaignMap / GoToExit / StartMission / QuitMission
    // widgets on the Sherwood lower panel.  Uses `SherwoodHudLayout`
    // for resolution-dependent positioning and the `sherwood_enable`
    // mask to gate widget state.
    if game.is_sherwood || engine.mission_won() {
        hud.draw_sherwood_hud_buttons(host, engine, renderer);
    }

    // Zoom HUD buttons (ZoomUp / ZoomDown) on the lower panel. All button
    // and tooltip decisions were prepared in the update phase above; this
    // complete area now only consumes immutable presentation data.
    hud.draw_zoom_hud_buttons(zoom, renderer);

    // Corner HUD buttons (Clock / Sight / QuickStart) — added to the
    // panel in non-Sherwood missions only.  Hidden entirely during
    // Sherwood, where the Sherwood HUD owns this real-estate.
    if !game.is_sherwood {
        hud.draw_corner_and_stature_huds(host, engine, renderer);
    }

    // ── GPU phase: hovered-player info popup ──
    {
        let mouse_pos = threaded_input.position();
        crate::ui_panel::draw_pc_info_overlay(
            host.frontend,
            engine,
            &assets.profile_manager,
            renderer,
            portrait_cache,
            mouse_pos,
        );
    }

    // ── Portrait action-button hover tooltip ──
    // Hero actions use localized game strings; allied controls describe
    // both the action and its current state/target. Only the selected
    // portrait shows action buttons, so
    // `hit_test_portrait_detailed` already gates on that.
    hud.draw_portrait_action_tooltip(host, engine, assets, renderer);

    // ── GPU phase: HUD text ──
    if let Some(fonts) = hud_fonts {
        hud.draw_hud_text_layers(host, engine, assets, dev, presentation, fonts, renderer);
    }

    // ── GPU phase: pause overlay ──
    if let (Some(menu), Some(resources)) = (pause_menu, menu_resources) {
        // Multiplayer keeps advancing while this local menu is open. Refresh
        // the modal source every frame so the cyan pause treatment follows
        // the live simulation instead of holding the frame from menu entry.
        renderer.clear_frozen_scene();
        renderer.freeze_scene_for_modal();
        let briefings = Some(engine.short_briefings());
        // Look up each short briefing's localized string from the
        // briefing-text table that we pre-resolved into
        // `short_briefing_strings` after Level.res was attached.
        let text_lookup = |id: u32| -> Option<String> { short_briefing_strings.get(&id).cloned() };
        menu.render(renderer, resources, briefings, &text_lookup);
    }

    // ── GPU phase: console overlay ──
    // Drawn after the pause menu so the cheat console is reachable
    // even mid-pause — the console captures input independent of
    // the pause overlay.
    // Pump host-side deferred console output into the overlay's history
    // so those lines surface in the scrollback even though they
    // originate outside the dispatcher.
    let console_font = menu_resources.and_then(|r| r.label_font_any());
    console_overlay.render(renderer, console_font);
    if let Some(font) = console_font {
        let players: Vec<_> = engine.active_peer_selections().collect();
        if players.len() > 1 {
            let now = crate::window::process_uptime_ms();
            for (index, (seat, _, name)) in players.iter().enumerate() {
                let latency = if host.frontend.local_disconnected.contains(&seat.0) {
                    "controller disconnected".to_owned()
                } else if host.frontend.local_player_count > 0 || *seat == host.local_seat {
                    "local".to_owned()
                } else {
                    host.frontend
                        .peer_rtt
                        .get(&seat.0)
                        .filter(|(_, sampled)| now.wrapping_sub(*sampled) < 6000)
                        .map(|(ms, _)| format!("{ms} ms RTT"))
                        .unwrap_or_else(|| "measuring…".into())
                };
                let label = format!(
                    "{} — {latency}",
                    if name.is_empty() {
                        format!("Player {}", seat.0 + 1)
                    } else {
                        name.to_string()
                    }
                );
                let x = (renderer.screen_width() as i32 - font.text_width(&label) - 12).max(0);
                crate::ingame_menu::layout::render_text_screen_font(
                    renderer,
                    font,
                    &label,
                    x,
                    12 + index as i32 * (font.height() as i32 + 3),
                );
            }
        }
    }

    if host.frontend.local_player_count > 0 {
        const COLORS: [[u8; 3]; 5] = [
            [100, 210, 255],
            [255, 180, 80],
            [130, 240, 130],
            [240, 130, 235],
            [255, 235, 100],
        ];
        for (&seat, &point) in &host.frontend.local_cursors {
            let x = point[0] as i32;
            let y = point[1] as i32;
            let color = COLORS[usize::from(seat) % COLORS.len()];
            renderer.render_gpu_line(x - 7, y, x + 7, y, color);
            renderer.render_gpu_line(x, y - 7, x, y + 7, color);
            if let Some(font) = console_font {
                crate::ingame_menu::layout::render_text_screen_font(
                    renderer,
                    font,
                    &format!("P{}", seat + 1),
                    x + 9,
                    y + 3,
                );
            }
        }
    }

    // Mouse cursor selection + `PerformOrientation` dispatch is hoisted
    // into `update_mouse_and_cursor` (main loop, pre-render) so this
    // pass keeps `&PresentationView<'_>` immutable.  The cursor texture has already
    // been loaded by that point; `last_cursor_id` is the live id.

    // ── GPU phase: cursor on top of everything ──
    // The cursor blits first and advances its animation afterwards,
    // so the displayed frame this tick is the one chosen by the
    // previous tick's animation step.
    let (cursor_opacity, cursor_shadow_color) = if pause_menu.is_some() {
        (MOUSE_OPACITY_DEFAULT, 0)
    } else {
        (
            host.frontend.input.feedback.mouse_opacity,
            host.frontend.input.feedback.mouse_shadow_color,
        )
    };
    // The renderer owns pulse timing independently of simulation and replay time.
    let cursor_effect = cursor_renderer.quick_action_recording_effect(
        host.frontend.preferences().quick_action_cursor_pulse(),
        engine.is_recording_macro(),
    );
    cursor_renderer.render_with_effect(
        renderer,
        threaded_input.position().x,
        threaded_input.position().y,
        cursor_opacity,
        cursor_shadow_color,
        cursor_effect,
    );

    // Cursor animation advances once after all display-refresh samples of
    // this fixed tick, keeping every sampled composition visually coherent.

    // ── GPU phase: rewind indicator ──
    // Transparent "◀◀" glyph in the top-right corner while
    // BACKSPACE is held, to make it obvious that the engine
    // isn't just glitching.
    if rewind_active {
        let sw = renderer.screen_width() as i32;
        draw_rewind_icon(renderer, sw - 100, 30, 40);
    }

    // ── Pixel-level fade (script opcode `FADE_TO_BLACK`) ──
    // Draw a full-screen black rect with alpha ramping up then
    // back down. The GPU alpha-blend
    // matches the channel × scale math closely enough for the
    // ellipsis effect used by cutscenes. Advancement happens only
    // after the live `present()`; this function is also used for
    // throwaway screenshot and thumbnail renders.
    if let Some(fade) = host.frontend.presentation.fade_to_black {
        let alpha = fade.current_alpha();
        if alpha > 0 {
            let sw = renderer.screen_width() as i32;
            let sh = renderer.screen_height() as i32;
            renderer.render_gpu_rect(0, 0, sw, sh, [0, 0, 0, alpha]);
        }
    }

    // `renderer.present()` is called by the caller (`run_mission`) after
    // this function returns, so a `/screenshot` HTTP request can read
    // pixels from the composed offscreen target before `present()`
    // clears it.
}

impl OverlayHudInputs<'_> {
    /// Blazon-bar / requirements icon strips of [`render_overlay_pass`].
    fn draw_top_icon_strips(
        &self,
        engine: &PresentationView<'_>,
        assets: &engine_api::LevelAssets,
        renderer: &mut crate::renderer::Renderer,
    ) {
        let Self {
            cursor_renderer,
            hud_tooltips,
            portrait_cache,
            menu_resources,
            hud_fonts,
            threaded_input,
            game,
            local_seat,
            ..
        } = *self;
        let campaign = engine.campaign();
        let men_to_blazon = engine.is_men_to_blazon_conversion_mode();
        let blinking = engine.active_blinking_blazons();
        if let Some(bb) = blazon_bar::build_blazon_bar_state(
            campaign,
            &assets.profile_manager,
            men_to_blazon,
            blinking,
        ) {
            crate::ui_panel::draw_blazon_bar(renderer, portrait_cache, &bb);

            // Per-slot hover tooltip with the standard hover timer.
            let mp = threaded_input.position();
            if let Some(slot_idx) = hud_tooltips.blazon
                && let Some(kind) = crate::ui_panel::blazon_bar_slot_kinds(&bb)
                    .get(slot_idx)
                    .copied()
                && let (Some(resources), Some(fonts)) = (menu_resources, hud_fonts)
            {
                let mt_id = crate::ui_panel::blazon_slot_tooltip_mt_id(kind);
                let text = resources.menu_text.get(mt_id);
                let (cw, ch) = cursor_renderer.current_frame_size();
                crate::ui_panel::draw_screen_tooltip(
                    renderer,
                    &fonts.tooltip_font,
                    fonts.shadow_font.as_ref(),
                    &text,
                    mp.x as i32,
                    mp.y as i32,
                    (cw as i32, ch as i32),
                );
            }
        }
        let mission_team = campaign.mission_team_profile_indices();
        let selected = selected_pc_profile_indices(engine, local_seat);
        // Original game behavior creates the
        // requirements widget only in Sherwood. Outside Sherwood the
        // top information bar may contain blazons, but never mission-team
        // character/action requirements.
        if game.is_sherwood
            && let Some(next_idx) = campaign.next_mission_idx
            && let Some(req) = build_requirements_state(
                campaign,
                &assets.profile_manager,
                next_idx,
                &mission_team,
                &selected,
            )
        {
            crate::ui_panel::draw_requirements_bar(
                renderer,
                portrait_cache,
                &assets.profile_manager,
                &req,
            );

            // Hover-tooltip per slot type.  The hover pipeline keys
            // the delay on which widget owns the mouse; we reproduce
            // that with a slot-index tracker and paint once it
            // crosses the idle threshold.
            let mp = threaded_input.position();
            if let Some(slot_idx) = hud_tooltips.requirements
                && let Some(slot) = req.slots.get(slot_idx)
                && let (Some(resources), Some(fonts)) = (menu_resources, hud_fonts)
            {
                let mt_id = crate::ui_panel::requirements_slot_tooltip_mt_id(slot);
                let text = resources.menu_text.get(mt_id);
                let (cw, ch) = cursor_renderer.current_frame_size();
                crate::ui_panel::draw_screen_tooltip(
                    renderer,
                    &fonts.tooltip_font,
                    fonts.shadow_font.as_ref(),
                    &text,
                    mp.x as i32,
                    mp.y as i32,
                    (cw as i32, ch as i32),
                );
            }
        }
    }

    /// Sherwood lower-panel buttons and their hover tooltip.
    fn draw_sherwood_hud_buttons(
        &self,
        host: &HostDraw<'_>,
        engine: &PresentationView<'_>,
        renderer: &mut crate::renderer::Renderer,
    ) {
        let Self {
            cursor_renderer,
            hud_tooltips,
            menu_resources,
            hud_fonts,
            threaded_input,
            sherwood_layout,
            sherwood_enable,
            sherwood_sprites,
            game,
            ..
        } = *self;
        let sherwood_enable = if game.is_sherwood {
            sherwood_enable
        } else {
            sherwood_hud::SherwoodButtonEnable::won_mission(
                engine.mission_won() && game.is_start_mission_effectively_enabled(),
            )
        };
        let mp = threaded_input.position();
        let hovered_btn =
            sherwood_layout.hit_test_geometric(mp.x as i32, mp.y as i32, sherwood_enable);
        let hover = sherwood_hud::SherwoodHoverState {
            hovered: hovered_btn,
            mouse_pressed: host.frontend.input.left_mouse_down(),
        };
        sherwood_hud::draw_with_sprites(
            renderer,
            sherwood_layout,
            sherwood_enable,
            hover,
            sherwood_sprites,
            engine.frame_counter(),
        );

        // Per-button hover tooltip (Start/Quit mission).  The actual
        // text swaps with mode (Sherwood vs in-mission, regular vs
        // men-to-blazon) — `sherwood_button_tooltip_mt_id` owns that
        // 3-way switch.
        if let (Some(resources), Some(fonts)) = (menu_resources, hud_fonts) {
            let (cw, ch) = cursor_renderer.current_frame_size();
            let is_sherwood = game.is_sherwood;
            let men_to_blazon = game.is_men_to_blazon_conversion();
            sherwood_hud::draw_tooltip(
                renderer,
                hud_tooltips.sherwood,
                |btn| {
                    sherwood_hud::sherwood_button_tooltip_mt_id(btn, is_sherwood, men_to_blazon)
                        .map(|mt_id| resources.menu_text.get(mt_id))
                },
                sherwood_hud::TooltipPlacement {
                    font: &fonts.tooltip_font,
                    shadow: fonts.shadow_font.as_ref(),
                    mouse: (mp.x as i32, mp.y as i32),
                    cursor_size: (cw as i32, ch as i32),
                },
            );
        }
    }

    /// Zoom HUD buttons and their prepared tooltip.
    fn draw_zoom_hud_buttons(
        &self,
        zoom: ZoomOverlayInputs,
        renderer: &mut crate::renderer::Renderer,
    ) {
        let Self {
            cursor_renderer,
            menu_resources,
            hud_fonts,
            zoom_layout,
            zoom_sprites,
            ..
        } = *self;
        let ZoomOverlayInputs {
            presentation: zoom_presentation,
            mouse: zoom_mouse,
        } = zoom;
        let hover = ZoomHoverState {
            hovered: zoom_presentation.hovered.map(Into::into),
            mouse_pressed: zoom_presentation.mouse_pressed,
        };
        zoom_hud::draw_with_sprites(
            renderer,
            zoom_layout,
            zoom_presentation.button_enable(),
            hover,
            zoom_sprites,
        );

        if let (Some(tooltip), Some(resources), Some(fonts)) =
            (zoom_presentation.ready_tooltip, menu_resources, hud_fonts)
        {
            let btn = tooltip.into();
            let text = resources
                .menu_text
                .get(zoom_hud::zoom_button_tooltip_mt_id(btn));
            if !text.is_empty() {
                let (cw, ch) = cursor_renderer.current_frame_size();
                crate::ui_panel::draw_screen_tooltip(
                    renderer,
                    &fonts.tooltip_font,
                    fonts.shadow_font.as_ref(),
                    &text,
                    zoom_mouse.x as i32,
                    zoom_mouse.y as i32,
                    (cw as i32, ch as i32),
                );
            }
        }
    }

    /// Non-Sherwood corner buttons, stature arrows and their tooltips.
    fn draw_corner_and_stature_huds(
        &self,
        host: &HostDraw<'_>,
        engine: &PresentationView<'_>,
        renderer: &mut crate::renderer::Renderer,
    ) {
        let Self {
            cursor_renderer,
            hud_tooltips,
            menu_resources,
            hud_fonts,
            threaded_input,
            corner_layout,
            corner_sprites,
            stature_layout,
            stature_sprites,
            game,
            ..
        } = *self;
        let corner_enable = CornerButtonEnable::from_engine(engine);
        let mp = threaded_input.position();
        let hovered_btn = corner_layout.hit_test_geometric(mp.x as i32, mp.y as i32);
        let hover = CornerHoverState {
            hovered: hovered_btn,
            mouse_pressed: host.frontend.input.left_mouse_down(),
        };
        corner_hud::draw_with_sprites(
            renderer,
            corner_layout,
            corner_enable,
            hover,
            corner_sprites,
        );

        // Stature (up/down arrow) widgets on the lower panel.  Driven
        // live off `PresentationView::retrieve_stature(None)` — we poll the
        // sim directly each frame.
        //
        // The focus-latch overlay (`with_focus_latch`) keeps the
        // initiating arrow visually pressed while the sim's stature
        // transition is running, and dims the opposite arrow.  The
        // latch is set when the player issues StandUp/CrouchDown
        // (keyboard or widget click) — see
        // `input_dispatch_stature_commands` below — and auto-clears
        // when the aggregate stature shifts.
        let stature = engine.retrieve_stature_for_seat(host.local_seat, None);
        let stature_enable =
            StatureEnable::from_stature(stature).with_focus_latch(&game.stature_focus);
        let stature_hovered = stature_layout.hit_test(mp.x as i32, mp.y as i32, stature_enable);
        let stature_hover = StatureHoverState {
            hovered: stature_hovered,
            mouse_pressed: host.frontend.input.left_mouse_down(),
        };
        stature_hud::draw_with_sprites(
            renderer,
            stature_layout,
            stature_enable,
            stature_hover,
            stature_sprites,
        );

        // Hover tooltip for the arrow widgets ("Crouch"/"Stand up").
        // Uses the geometric hit-test so the tooltip still appears
        // when the arrow is disabled (hover is tied to the widget
        // rect, not its enable state).
        if let (Some(resources), Some(fonts)) = (menu_resources, hud_fonts) {
            let (cw, ch) = cursor_renderer.current_frame_size();
            stature_hud::draw_tooltip(
                renderer,
                hud_tooltips.stature,
                |btn| {
                    let mt_id = stature_hud::stature_button_tooltip_mt_id(btn);
                    resources.menu_text.get(mt_id)
                },
                stature_hud::TooltipPlacement {
                    font: &fonts.tooltip_font,
                    shadow: fonts.shadow_font.as_ref(),
                    mouse: (mp.x as i32, mp.y as i32),
                    cursor_size: (cw as i32, ch as i32),
                },
            );
        }

        if let (Some(resources), Some(fonts)) = (menu_resources, hud_fonts)
            && let Some(btn) = hud_tooltips.corner
        {
            let mt_id = corner_hud::corner_button_tooltip_mt_id(btn);
            let text = resources.menu_text.get(mt_id);
            if !text.is_empty() {
                let (cw, ch) = cursor_renderer.current_frame_size();
                crate::ui_panel::draw_screen_tooltip(
                    renderer,
                    &fonts.tooltip_font,
                    fonts.shadow_font.as_ref(),
                    &text,
                    mp.x as i32,
                    mp.y as i32,
                    (cw as i32, ch as i32),
                );
            }
        }
    }

    /// Portrait action-button hover tooltip.
    fn draw_portrait_action_tooltip(
        &self,
        host: &HostDraw<'_>,
        engine: &PresentationView<'_>,
        assets: &engine_api::LevelAssets,
        renderer: &mut crate::renderer::Renderer,
    ) {
        let Self {
            cursor_renderer,
            hud_tooltips,
            portrait_cache,
            menu_resources,
            hud_fonts,
            threaded_input,
            local_seat,
            ..
        } = *self;
        let mp = threaded_input.position();
        let sw = renderer.screen_width();
        let sh = renderer.screen_height();
        let hovered_hit =
            hit_test_portrait_detailed(engine, local_seat, portrait_cache, sw, sh, mp.x, mp.y);
        if hud_tooltips.pc_action.is_some()
            && let (Some(hit), Some(fonts)) = (hovered_hit, hud_fonts)
        {
            let text = match hit.area {
                PortraitHitArea::AlliedAction(_) | PortraitHitArea::Pin => {
                    allied_portrait_tooltip(engine, local_seat, hit)
                }
                PortraitHitArea::ActionButton(btn) => {
                    let pc_id = match hit.target {
                        PortraitTarget::Pc(pc_id) => Some(pc_id),
                        _ => None,
                    };
                    let action = pc_id
                        .and_then(|pc_id| engine.get_entity(pc_id))
                        .and_then(engine_element::Entity::pc_data)
                        .and_then(|pc| assets.profile_manager.get_character(pc.profile_index))
                        .and_then(|profile| profile.actions.get(btn as usize))
                        .copied();
                    action
                        .map(|action| {
                            let mut text = crate::ui_panel::action_button_tooltip_mt_id(action)
                                .and_then(|mt_id| {
                                    menu_resources.map(|resources| resources.menu_text.get(mt_id))
                                })
                                .unwrap_or_default();
                            if let Some((_key, extension)) =
                                crate::ui_panel::item_action_tooltip_extension(
                                    action,
                                    engine.item_gameplay(),
                                    host.frontend
                                        .preferences()
                                        .gameplay_config()
                                        .item_previews
                                        .effective_for_original_parity(
                                            engine.uses_original_rng_replay(),
                                        ),
                                )
                            {
                                if !text.is_empty() {
                                    text.push_str(" - ");
                                }
                                text.push_str(extension);
                            }
                            text
                        })
                        .unwrap_or_default()
                }
                _ => String::new(),
            };
            if !text.is_empty() {
                let (cw, ch) = cursor_renderer.current_frame_size();
                crate::ui_panel::draw_screen_tooltip(
                    renderer,
                    &fonts.tooltip_font,
                    fonts.shadow_font.as_ref(),
                    &text,
                    mp.x as i32,
                    mp.y as i32,
                    (cw as i32, ch as i32),
                );
            }
        }
    }

    /// HUD text, counters, trackers, dev overlays and the transient banner.
    fn draw_hud_text_layers(
        &self,
        host: &HostDraw<'_>,
        engine: &PresentationView<'_>,
        assets: &engine_api::LevelAssets,
        dev: &engine_api::DevState,
        presentation: &FramePresentationInputs,
        fonts: &crate::hud_text::HudFonts,
        renderer: &mut crate::renderer::Renderer,
    ) {
        let Self {
            portrait_cache,
            menu_resources,
            game,
            display_info_elapsed_secs,
            local_seat,
            ..
        } = *self;
        crate::hud_text::render_hud_text(
            host.frontend
                .resources
                .frame_holder()
                .sprite_streaming_status(),
            engine,
            local_seat,
            host.viewport(),
            assets,
            portrait_cache,
            renderer,
            fonts,
        );

        // ── GPU phase: ransom / amulet counters ──
        // Renders ransom and amulet values in the top-left corner
        // with a drop-shadow background font.
        render_ransom_amulet_overlay(engine, renderer, fonts, menu_resources);
        render_mission_countdown(presentation, engine, renderer, fonts);

        crate::achievement_hud::render_trackers(
            engine,
            local_seat,
            host.frontend.preferences().gameplay_config(),
            renderer,
            fonts,
        );

        // Dev-only EntityId overlay — draws each entity's ID under its
        // feet.  Driven by the `/screenshot?entity_ids` HTTP flag.
        if dev.debug.entity_ids {
            crate::hud_text::render_entity_id_overlay(engine, host.viewport(), renderer, fonts);
        }

        // Dev-only AI speech-log overlay — draws recent accepted
        // remarks as `(prefix) Remark` lines in a top-centred band.
        // Gated on `host.frontend.diagnostics().info_displayed()`.
        if host.frontend.diagnostics().info_displayed() {
            render_display_info_overlay(host, renderer, fonts, display_info_elapsed_secs);
            crate::hud_text::render_screen_remarks(engine, renderer, fonts);
        }

        // AI log dump for the selected NPC.  Logged via
        // `tracing::trace!` rather than rendered on-screen as titbits.

        // Transient centered-banner message driven by
        // Message display / `message_delay`. Renders while the
        // delay is non-zero; main loop decrements after render.
        if game.message_delay > 0 && !game.message_text.is_empty() {
            crate::hud_text::render_transient_message(renderer, fonts, &game.message_text);
        }
    }
}

/// Draw the rewind HUD indicator: two left-pointing triangles forming
/// a "◀◀" glyph, with a subtle dark backdrop rectangle behind them so
/// the icon reads against any scene.
///
/// `size` is the edge length of each triangle in pixels; the full
/// icon spans `2 × size` horizontally.
pub(super) fn draw_rewind_icon(
    renderer: &mut crate::renderer::Renderer,
    x: i32,
    y: i32,
    size: i32,
) {
    // Each chevron is narrower than it is tall — a slim triangle
    // reads as a playback-style "rewind" glyph more clearly than a
    // 1:1 equilateral.
    let width = (size as f32 * 0.65).round();
    let sz = size as f32;
    let total_width = (2.0 * width) as i32;
    // Semi-opaque dark backdrop for contrast.
    renderer.render_gpu_rect(x - 6, y - 4, total_width + 12, size + 8, [0, 0, 0, 140]);
    for triangle_idx in 0..2 {
        let tri_x = x as f32 + triangle_idx as f32 * width;
        let ty = y as f32;
        renderer.render_gpu_triangle(
            [
                (tri_x, ty + sz / 2.0),   // apex (left, mid)
                (tri_x + width, ty),      // base top-right
                (tri_x + width, ty + sz), // base bottom-right
            ],
            [255, 255, 255, 220],
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use robin_engine::level_data::{RawHikingPath, RawWaypoint, WaypointCommand};

    fn presentation_host() -> Host {
        use crate::host::ApplicationContext;
        use crate::key_config_store::KeyConfigStore;
        use robin_engine::player_profile::{DifficultyLevel, PlayerProfileManager};

        // Like the application-context fixtures, initialize real in-memory
        // profile authority without reading or persisting the directory.
        let directory = "/tmp/draw-capability-context";
        let mut profiles = PlayerProfileManager::new(directory.into());
        let active = profiles.create_profile("Draw capability".into(), DifficultyLevel::Medium);
        profiles.set_active(active);
        let context = ApplicationContext::complete(
            crate::player_profile_store::PlayerProfileStore::for_directory(directory),
            engine_api::GlobalOptions::default(),
            profiles,
            KeyConfigStore::new(directory.into()),
            None,
        )
        .unwrap();
        Host::new(context.try_into().unwrap(), 800.0, 600.0).unwrap()
    }

    #[derive(serde::Serialize, serde::Deserialize)]
    struct FailingPngSink {
        remaining: usize,
        fail_flush: bool,
    }

    impl std::io::Write for FailingPngSink {
        fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
            if self.remaining == 0 {
                return Err(std::io::Error::other("injected PNG write failure"));
            }
            let written = self.remaining.min(bytes.len());
            self.remaining -= written;
            Ok(written)
        }

        fn flush(&mut self) -> std::io::Result<()> {
            if self.fail_flush {
                Err(std::io::Error::other("injected PNG flush failure"))
            } else {
                Ok(())
            }
        }
    }

    #[test]
    fn png_encoding_finishes_and_roundtrips_rgba() {
        let pixels = [10, 20, 30, 40, 50, 60, 70, 80];
        let mut encoded = Vec::new();
        encode_rgba_png(&mut encoded, 2, 1, &pixels).unwrap();
        assert_eq!(
            &encoded[encoded.len() - 12..],
            b"\x00\x00\x00\x00IEND\xae\x42\x60\x82"
        );
        let mut reader = png::Decoder::new(std::io::Cursor::new(encoded))
            .read_info()
            .unwrap();
        let mut decoded = vec![0; reader.output_buffer_size().unwrap()];
        let info = reader.next_frame(&mut decoded).unwrap();
        assert_eq!((info.width, info.height), (2, 1));
        assert_eq!(&decoded[..info.buffer_size()], &pixels);
    }

    #[test]
    fn png_encoding_reports_final_chunk_and_buffered_write_failures() {
        let pixels = [10, 20, 30, 255];
        let mut encoded = Vec::new();
        encode_rgba_png(&mut encoded, 1, 1, &pixels).unwrap();
        // Let every chunk except IEND reach the sink.
        let sink = FailingPngSink {
            remaining: encoded.len() - 12,
            fail_flush: false,
        };
        assert!(encode_rgba_png(sink, 1, 1, &pixels).is_err());
        // All encoding fits in the buffer; only finish exposes the write error.
        let buffered = std::io::BufWriter::new(FailingPngSink {
            remaining: 0,
            fail_flush: false,
        });
        assert!(encode_rgba_png(buffered, 1, 1, &pixels).is_err());
        let sink = FailingPngSink {
            remaining: usize::MAX,
            fail_flush: true,
        };
        assert!(encode_rgba_png(sink, 1, 1, &pixels).is_err());
    }

    #[test]
    fn wide_capture_crop_reuses_the_readback_allocation() {
        for level_height in [1, 2, 3] {
            let pixels: Vec<u8> = (0..24).collect();
            let pointer = pixels.as_ptr();
            let capacity = pixels.capacity();
            let (width, height, cropped) =
                crop_wide_capture((2, 3, pixels), 2, level_height).unwrap();
            assert_eq!((width, height), (2, level_height));
            assert_eq!(cropped, (0..(level_height * 8) as u8).collect::<Vec<_>>());
            assert_eq!(cropped.as_ptr(), pointer);
            assert_eq!(cropped.capacity(), capacity);
        }
    }

    #[test]
    fn capture_layout_checks_reject_overflow_and_inconsistent_buffers() {
        assert_eq!(rgba_byte_len(2, 3), Some(24));
        for (width, height) in [(0, 3), (2, 0), (u32::MAX, u32::MAX)] {
            assert_eq!(rgba_byte_len(width, height), None);
        }
        for (width, height, len, level_width, level_height) in [
            (2, 3, 24, 1, 3),
            (2, 3, 24, 2, 4),
            (2, 3, 23, 2, 2),
            (2, 3, 25, 2, 2),
            (2, 3, 24, 2, 0),
            (0, 3, 0, 0, 2),
            (u32::MAX, u32::MAX, 0, u32::MAX, 1),
        ] {
            assert!(matches!(
                crop_wide_capture((width, height, vec![0; len]), level_width, level_height),
                Err(crate::renderer::CaptureError::InvalidLayout)
            ));
        }
    }

    #[test]
    fn capture_view_is_explicit_and_cannot_change_live_camera() {
        let mut host = presentation_host();
        host.frontend.viewport.level_size = engine_coordinates::MapSize::new(3136.0, 1984.0);
        host.frontend.viewport.view_position = engine_coordinates::MapPoint::new(400.0, 200.0);
        host.frontend.viewport.old_view_position = engine_coordinates::MapPoint::new(390.0, 190.0);
        host.frontend.viewport.zoom_factor = 0.5;
        host.frontend.viewport.old_zoom_factor = 0.75;
        super::super::tick::sync_render_camera(&mut host.frontend);
        let live_before = format!("{:?}", host.frontend.viewport);
        let manager_before =
            serde_json::to_value(&host.frontend.presentation.draw_manager).unwrap();
        let (capture, width, height) = wide_map_viewport(&host.frontend.viewport).unwrap();
        assert_eq!((width, height), (3136, 1984));
        let presentation = host.presentation();
        let live = presentation.draw();
        let draw = live.with_viewport(&capture);
        assert_eq!(
            draw.viewport().view_position,
            engine_coordinates::MapPoint::ZERO
        );
        assert_eq!(draw.viewport().zoom_factor, 1.0);
        assert_eq!(draw.draw_manager().zoom_factor(), 1.0);
        assert_eq!(
            draw.draw_manager()
                .map_to_screen(engine_coordinates::MapPoint::new(400.0, 200.0)),
            engine_coordinates::ScreenPoint::new(400.0, 200.0)
        );
        assert_eq!(live.viewport().zoom_factor, 0.5);
        assert_eq!(format!("{:?}", live.viewport()), live_before);
        assert_eq!(
            serde_json::to_value(live.draw_manager()).unwrap(),
            manager_before
        );
        // Invalid capture requests cannot touch any live camera/history state.
        let mut invalid = capture.clone();
        invalid.level_size.x = 0.0;
        assert!(wide_map_viewport(&invalid).is_err());
        invalid.level_size.x = u16::MAX as f32 + 1.0;
        assert!(wide_map_viewport(&invalid).is_err());
        assert_eq!(format!("{:?}", live.viewport()), live_before);
    }

    #[test]
    fn draw_capability_reads_do_not_sample_live_diagnostics() {
        let mut host = presentation_host();
        prepare_display_info(&mut host.presentation(), 100);
        let observations = host.frontend.diagnostics().clone();
        for _ in 0..100 {
            let presentation = host.presentation();
            let draw = presentation.draw();
            assert_eq!(draw.frontend.diagnostics(), &observations);
        }
        prepare_display_info(&mut host.presentation(), 116);
        let mut expected = observations;
        expected.record_frame(116, 0);
        assert_eq!(host.frontend.diagnostics(), &expected);
    }

    #[test]
    fn draw_capability_serialization_cannot_reconstruct_authority() {
        let mut host = presentation_host();
        let presentation = host.presentation();
        let encoded = serde_json::to_string(&presentation.draw()).unwrap();
        assert_eq!(encoded, "null");
        match serde_json::from_str::<HostDraw<'_>>(&encoded) {
            Ok(_) => panic!("diagnostics must not reconstruct live draw authority"),
            Err(error) => assert!(error.to_string().contains("must be borrowed")),
        }
    }

    #[test]
    fn queue_collapse_uses_fixed_ticks_not_capture_or_refresh_count() {
        let mut animation = crate::host::QueueStripAnimation::default();
        animation.prepare_fixed_tick(3);
        assert_eq!(animation.displayed_offset(3), 0);
        // A capture can preview the decrease without committing it.
        for _ in 0..100 {
            assert_eq!(animation.displayed_offset(2), 10);
        }
        assert_eq!(animation.previous_count, 3);
        assert_eq!(animation.fall_offset, 0);
        for expected in [10, 8, 6, 4, 2, 0, 0] {
            animation.prepare_fixed_tick(2);
            for _ in 0..100 {
                assert_eq!(animation.displayed_offset(2), expected);
            }
            assert_eq!(animation.fall_offset, expected);
        }
    }

    type TooltipTrackers = (
        CornerTooltipTracker,
        crate::ui_panel::RequirementsTooltipTracker,
        crate::ui_panel::BlazonTooltipTracker,
        StatureTooltipTracker,
        SherwoodTooltipTracker,
        crate::ui_panel::PcActionTooltipTracker,
    );

    fn advance_tooltips(update: HudTooltipUpdate, trackers: &mut TooltipTrackers) {
        update.advance(
            &mut trackers.0,
            &mut trackers.1,
            &mut trackers.2,
            &mut trackers.3,
            &mut trackers.4,
            &mut trackers.5,
        );
    }

    fn tooltip_snapshot(trackers: &TooltipTrackers) -> HudTooltipPresentation {
        HudTooltipPresentation::prepare(
            &trackers.0,
            &trackers.1,
            &trackers.2,
            &trackers.3,
            &trackers.4,
            &trackers.5,
        )
    }

    #[test]
    fn tooltip_snapshot_reads_never_advance_the_fixed_tick_clock() {
        let mut trackers = TooltipTrackers::default();
        let update = HudTooltipUpdate {
            pc_action: Some((0, 1)),
            corner: Some(corner_hud::CornerButton::Clock),
            ..Default::default()
        };
        // Initial thumbnails may read a snapshot without a live update.
        assert_eq!(tooltip_snapshot(&trackers).pc_action, None);
        for tick in 1..=crate::ui_panel::PC_ACTION_TOOLTIP_DELAY_TICKS {
            advance_tooltips(update, &mut trackers);
            let expected = tooltip_snapshot(&trackers);
            for _ in 0..100 {
                assert_eq!(tooltip_snapshot(&trackers), expected);
            }
            assert_eq!(
                expected.pc_action,
                (tick == crate::ui_panel::PC_ACTION_TOOLTIP_DELAY_TICKS).then_some((0, 1)),
            );
        }
    }

    #[test]
    fn captured_tooltip_snapshots_leave_next_tick_equal_to_uncaptured_control() {
        let mut control = TooltipTrackers::default();
        let mut captured = control.clone();
        for tick in 0..160 {
            let update = HudTooltipUpdate {
                pc_action: Some((0, u8::from(tick >= 90))),
                corner: Some(corner_hud::CornerButton::Clock),
                blazon: Some(Some(0)),
                requirements: Some(Some(1)),
                ..Default::default()
            };
            advance_tooltips(update, &mut control);
            advance_tooltips(update, &mut captured);
            let snapshot = tooltip_snapshot(&captured);
            let encoded = serde_json::to_string(&snapshot).unwrap();
            for _ in 0..4 {
                assert_eq!(
                    serde_json::from_str::<HudTooltipPresentation>(&encoded).unwrap(),
                    snapshot
                );
                assert_eq!(tooltip_snapshot(&captured), snapshot);
            }
            assert_eq!(tooltip_snapshot(&captured), tooltip_snapshot(&control));
        }
    }

    #[test]
    fn print_screen_modifier_request_priority_matches_reference() {
        assert_eq!(
            print_screen_request_from_modifiers(false, false),
            PrintScreenRequest::Plain
        );
        assert_eq!(
            print_screen_request_from_modifiers(false, true),
            PrintScreenRequest::Median3x3
        );
        assert_eq!(
            print_screen_request_from_modifiers(true, false),
            PrintScreenRequest::WideSnapshot
        );
        assert_eq!(
            print_screen_request_from_modifiers(true, true),
            PrintScreenRequest::WideSnapshot
        );
    }

    #[test]
    fn median_filter_preserves_alpha_and_uses_channel_median() {
        let rgba = vec![
            0, 0, 0, 1, 10, 10, 10, 2, 20, 20, 20, 3, 30, 30, 30, 4, 250, 250, 250, 5, 50, 50, 50,
            6, 60, 60, 60, 7, 70, 70, 70, 8, 80, 80, 80, 9,
        ];
        let out = median_filter_rgba_3x3(3, 3, &rgba);
        let center = (3 + 1) * 4;
        assert_eq!(&out[center..center + 4], &[50, 50, 50, 5]);
    }

    #[test]
    fn authored_patrol_overlay_uses_runtime_waypoint_cursor() {
        let paths = vec![RawHikingPath {
            waypoints: vec![
                RawWaypoint {
                    x: 10,
                    y: 20,
                    sector: 1,
                    level: 0,
                    command: WaypointCommand::None,
                },
                RawWaypoint {
                    x: 30,
                    y: 40,
                    sector: 1,
                    level: 0,
                    command: WaypointCommand::None,
                },
            ],
        }];
        let path_id = PathId::new(0).unwrap();
        let mut patrol = PatrolPath::new(path_id, &paths).unwrap();
        patrol.current_waypoint_index = 1;

        let mut shown = HashSet::new();
        let route = unseen_authored_patrol_route(
            Some(&patrol),
            &DetachedPatrolPathStatus::default(),
            true,
            &paths,
            &mut shown,
        )
        .unwrap();

        assert!(shown.contains(&path_id));
        assert!(
            unseen_authored_patrol_route(
                Some(&patrol),
                &DetachedPatrolPathStatus::default(),
                true,
                &paths,
                &mut shown
            )
            .is_none()
        );
        assert_eq!(shown.len(), 1);
        assert_eq!(route.active_waypoint, 1);
        assert!(matches!(route.points, std::borrow::Cow::Owned(_)));
        assert_eq!(
            route.points,
            vec![
                engine_coordinates::MapPoint::new(10.0, 20.0),
                engine_coordinates::MapPoint::new(30.0, 40.0),
            ]
        );
    }

    #[test]
    fn authored_patrol_overlay_supports_detached_mission_path_state() {
        let paths = vec![RawHikingPath {
            waypoints: vec![RawWaypoint {
                x: 50,
                y: 60,
                sector: 2,
                level: 1,
                command: WaypointCommand::None,
            }],
        }];
        let path_id = PathId::new(0).unwrap();
        let detached = DetachedPatrolPathStatus {
            hiking_path_index: Some(path_id),
            ..Default::default()
        };

        let route =
            unseen_authored_patrol_route(None, &detached, true, &paths, &mut HashSet::new())
                .unwrap();

        assert_eq!(
            route.points[0],
            engine_coordinates::MapPoint::new(50.0, 60.0)
        );
        assert_eq!(route.active_waypoint, 0);
    }
}

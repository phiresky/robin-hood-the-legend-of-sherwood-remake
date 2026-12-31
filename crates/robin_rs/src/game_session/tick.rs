//! Per-frame tick orchestration: audio tick, pre/post-render engine
//! hooks, command drain + replay/rewind step, and dismiss helpers
//! for pending modals.

use super::modal_state::ActiveModal;
use crate::audio_backend::PlatformAudioBackend;
use crate::game::Game;
use crate::host::Host;
use crate::host::{DeferredAudioRequest, HostSignal};
use crate::http_server::RpcError;
use crate::sound::AlertStatus;
use robin_engine::ai::AlertLevel;
use robin_engine::coordinates::MapBBox;
use robin_engine::engine as engine_api;
use robin_engine::engine_manager as engine_manager_api;
#[cfg(test)]
use robin_engine::player_command::PlayerInput;
use robin_engine::player_command::{PlayerCommand, PlayerId};
use robin_engine::sound_cache::SampleLoader;

/// Per-frame audio tick.
///
/// Combat/alert music transitions + sim-emitted sound drains.
/// Handles the music-mode response to alert-status changes plus the
/// resume-all / activate side-effect queues filled by
/// `perform_hourglass`.  The villain-alert recomputation that drives
/// `alert_status` runs inside `perform_hourglass` so it's part of the
/// rollback snapshot.
pub(super) fn tick_audio(
    engine: &engine_api::Engine,
    audio: &mut crate::host::HostAudio,
    viewport: &crate::host::ViewportState,
    backend: &mut PlatformAudioBackend,
    sample_loader: &SampleLoader,
    sound_rng: &mut fastrand::Rng,
    assets: &engine_api::LevelAssets,
    playing_back: bool,
) -> Option<engine_api::SoundBoundary> {
    let alert_status = match engine.ai_global().overall_alert_status {
        AlertLevel::Green => AlertStatus::Green,
        AlertLevel::Yellow => AlertStatus::Yellow,
        AlertLevel::Red => AlertStatus::Red,
    };
    let deferred = std::mem::take(&mut audio.deferred);
    let mut pending_play_delayed_sources = Vec::new();
    let mut resume_all_sources = false;
    let mut activate_sources = Vec::new();
    let mut refresh_ambience_sources = false;
    let mut stop_exclamations = Vec::new();
    let mut stop_exclamation_channels = Vec::new();
    for request in deferred {
        match request {
            DeferredAudioRequest::PlayDelayedSource(index) => {
                pending_play_delayed_sources.push(index);
            }
            DeferredAudioRequest::ResumeAllSources => resume_all_sources = true,
            DeferredAudioRequest::ActivateSource(index) => activate_sources.push(index),
            DeferredAudioRequest::RefreshAmbienceSources => refresh_ambience_sources = true,
            DeferredAudioRequest::StopExclamation(actor_id) => {
                stop_exclamations.push(actor_id);
            }
            DeferredAudioRequest::StopExclamationChannel(actor_id) => {
                stop_exclamation_channels.push(actor_id);
            }
        }
    }
    // Drain sim-emitted sound commands that need access to
    // `engine.sound_sim.sources` (stashed on host by `apply_side_effects`).
    audio
        .sound
        .set_listen_point(viewport.sound_listen_point(), viewport.zoom_factor);
    if resume_all_sources {
        audio.sound.resume_all_sound_sources(
            &engine.sound_sim().sources,
            viewport.sound_listen_point(),
            viewport.zoom_factor,
        );
    }
    if refresh_ambience_sources {
        audio
            .sound
            .sync_ambience_sources(&engine.sound_sim().sources, backend);
    }
    for idx in activate_sources {
        // Sim already flipped `src.active = true` inside
        // `perform_hourglass`; host only starts the audio channel.
        audio
            .sound
            .activate_sound_source(&engine.sound_sim().sources, idx);
    }
    for actor_id in stop_exclamation_channels {
        audio.sound.stop_exclamation_channel_only(actor_id, backend);
    }
    for actor_id in stop_exclamations {
        audio.sound.stop_exclamation(actor_id, backend);
    }
    let resolved_exclamations = audio.sound.hourglass(
        backend,
        sample_loader,
        &mut |n| sound_rng.u32(0..n),
        alert_status,
        &engine.sound_sim().sources,
        &mut pending_play_delayed_sources,
    );
    // The hourglass drains the queue; whatever it left behind
    // (nothing today, but defensive) goes back on host for next frame.
    audio.deferred.extend(
        pending_play_delayed_sources
            .into_iter()
            .map(DeferredAudioRequest::PlayDelayedSource),
    );
    resolve_audio_boundary(engine, assets, resolved_exclamations, playing_back)
}

fn resolve_audio_boundary(
    engine: &engine_api::Engine,
    assets: &engine_api::LevelAssets,
    resolved_exclamations: Vec<crate::sound::ResolvedHostExclamation>,
    playing_back: bool,
) -> Option<engine_api::SoundBoundary> {
    // Recorded boundaries own speech timing during playback. The local mixer
    // can finish loading after the recorded request has already been consumed.
    if playing_back {
        return None;
    }
    // Presentation queues are not rolled back. After reconstruction they can
    // omit newly pending speech or retain already-consumed speech. Resolve the
    // canonical FIFO using immutable timing metadata, never mixer queue order.
    let _ = resolved_exclamations;
    resolve_pending_speech(
        &engine.sound_sim().pending_exclamations,
        assets.audio.speech_timing_catalog(),
    )
}

/// A network correction invalidates a live mixer boundary sampled from the
/// abandoned state. Recorded replay boundaries retain their original authority.
pub(super) fn refresh_live_sound_boundary(
    boundary: &mut Option<engine_api::SoundBoundary>,
    engine: &engine_api::Engine,
    assets: &engine_api::LevelAssets,
    resolves_live_sound: bool,
) {
    if boundary
        .as_ref()
        .is_some_and(|fact| matches!(fact.policy, engine_api::SoundBoundaryPolicy::Live))
    {
        *boundary = resolves_live_sound.then(|| {
            resolve_pending_speech(
                &engine.sound_sim().pending_exclamations,
                assets.audio.speech_timing_catalog(),
            )
            .unwrap_or_else(|| engine_api::SoundBoundary::live(Vec::new()))
        });
    }
}

/// Rollback must run the same speech pass as a forward tick. A driver without
/// audio leaves the queue pending. Replay upgrades sample it explicitly.
pub(super) fn reconstruct_network_sound_boundary(
    engine: &engine_api::Engine,
    assets: &engine_api::LevelAssets,
    frame: &mut engine_api::SimulationFrameInput,
    resolves_live_sound: bool,
) {
    if resolves_live_sound {
        reconstruct_live_sound_boundary(engine, assets, frame);
    } else {
        refresh_live_sound_boundary(
            &mut frame.external_facts.sound_boundary,
            engine,
            assets,
            false,
        );
    }
}

/// Historical live boundaries must be resampled even if the old prediction had
/// no speech: corrected commands can introduce a new pending request.
pub(super) fn reconstruct_live_sound_boundary(
    engine: &engine_api::Engine,
    assets: &engine_api::LevelAssets,
    frame: &mut engine_api::SimulationFrameInput,
) {
    if frame
        .external_facts
        .sound_boundary
        .as_ref()
        .is_none_or(|boundary| matches!(boundary.policy, engine_api::SoundBoundaryPolicy::Live))
    {
        frame.external_facts.sound_boundary = resolve_pending_speech(
            &engine.sound_sim().pending_exclamations,
            assets.audio.speech_timing_catalog(),
        );
    }
}

fn resolve_pending_speech(
    pending: &[robin_engine::sound::PendingExclamation],
    catalog: &engine_api::SpeechTimingCatalog,
) -> Option<engine_api::SoundBoundary> {
    let resolutions: Vec<_> = pending
        .iter()
        .map(|pending| {
            let identifier = (pending.profile_id & 0xFFFF_0000) | u32::from(pending.exclamation_id);
            let duration_frames = robin_engine::audio_durations::speech_duration_frames(
                catalog,
                identifier,
                pending.variant,
            )
            .unwrap_or_else(|error| {
                // Custom missions can assign an actor a voice without this
                // remark. An unavailable sample finishes at this boundary.
                // Keep its FIFO entry so the actor receives the completion.
                tracing::warn!(
                    actor_id = pending.actor_id,
                    variant = pending.variant,
                    %error,
                    "Completing unavailable speech immediately"
                );
                0
            });
            robin_engine::sound::ResolvedExclamation {
                actor_id: pending.actor_id,
                identifier,
                exclamation_id: pending.exclamation_id,
                duration_frames,
            }
        })
        .collect();
    (!resolutions.is_empty()).then_some(engine_api::SoundBoundary::live(resolutions))
}

/// Apply pending host presentation updates before `render_frame`.
/// This setup does not require simulation mutation:
///
/// - Drain deferred patch-effect background decal updates.
///
/// The back-to-front draw order (`host.frontend.presentation.draw_order`) is refreshed at the
/// top of the main loop via `engine.compute_display_order()` — it's host-
/// cache derived state, not sim state, and lives outside the command
/// pipeline.
pub(super) fn pre_render_engine_setup(host: &mut Host) {
    sync_render_camera(&mut host.frontend);
    crate::blit_to_map::drain_pending_bg_blits(&mut host.frontend, &mut host.effects);
}

/// Refresh camera-derived draw parameters without consuming any fixed-tick
/// side-effect queues. Native-refresh interpolation calls this for each
/// sampled camera pose.
pub(super) fn sync_render_camera(frontend: &mut crate::host::HostFrontend) {
    let view = frontend.viewport.view_position;
    let screen = frontend.viewport.screen_size;
    let zoom = frontend.viewport.zoom_factor;
    if zoom > 0.0 {
        // The original game's refresh updates
        // the draw manager from the current camera before any world-space
        // overlay uses it.
        frontend
            .presentation
            .draw_manager
            .update_drawing_parameters(
                0,
                MapBBox::from_coords(
                    view.x,
                    view.y,
                    view.x + (screen.x - 1.0) / zoom,
                    view.y + (screen.y - engine_api::PANNEL_HEIGHT + 1.0) / zoom,
                ),
                zoom,
            );
    }
}

/// Local UI state that can refuse, or answer, a scripted step request.
pub(super) struct StepUiGates<'a> {
    pub(super) active_modal: &'a mut Option<ActiveModal>,
    pub(super) terminal_debriefing:
        Option<&'a mut super::terminal_debriefing::TerminalDebriefingState>,
    pub(super) terminal_save_manager: Option<&'a crate::savegame::SaveGameManager>,
    pub(super) mission_ui_block_reason: Option<&'a str>,
    pub(super) session_modals: Option<&'a mut super::session_policy::SessionModalScheduler>,
}

/// Mutable mission state a scripted forward step ticks. Unlike
/// `MissionMutation` the assets are borrowed without their `Arc` owner, so
/// detached fixtures can drive the same path.
pub(super) struct StepWorld<'a> {
    pub(super) manager: &'a mut engine_manager_api::EngineManager,
    pub(super) host: &'a mut Host,
    pub(super) assets: &'a engine_api::LevelAssets,
    pub(super) dev: &'a mut engine_api::DevState,
    pub(super) game: &'a mut Game,
}

/// Process every queued `/step-forward` / `/step-back` HTTP request,
/// replying to each with the post-step frame number.
///
/// Each forward step runs `n` full frame-equivalent ticks (the same
/// bookkeeping the main loop does on a normal unpaused frame: rollback
/// checker, rewind-buffer commit, and timeline-cursor advance). Each back step
/// rewinds `n` frames through the rewind buffer, swapping out the live
/// rollback state with the reconstructed state.
///
/// Pending gameplay modals are resolved under the request's typed modal
/// policy. Automation defaults to a conservative auto-dismiss outcome; strict
/// drivers can disable it and provide one-shot `(ModalKind, DialogResult)`
/// answers. An unanswered modal blocks without mutating its queue. Replies
/// include every accepted typed outcome.
///
/// Called once per frame from the main loop, after the session RPC drain
/// (which enqueues the requests) and after the normal tick block (so
/// any tick that just ran gets committed to the rewind buffer before
/// we append more frames to it).
pub(super) fn drain_steps(
    steps: Vec<crate::http_server::PendingStep>,
    mutation: super::runtime::MissionMutation<'_>,
    timeline: &mut super::runtime::TimelineRuntime,
    manual_pause: &mut bool,
    gates: StepUiGates<'_>,
    mut resolve_local_ui: impl FnMut(&crate::http_server::StepModalPolicy) -> Result<(), String>,
) {
    let StepUiGates {
        active_modal,
        mut terminal_debriefing,
        terminal_save_manager,
        mission_ui_block_reason,
        mut session_modals,
    } = gates;
    if steps.is_empty() {
        return;
    }
    let super::runtime::MissionMutation {
        manager,
        host,
        assets,
        dev,
        game,
    } = mutation;

    for step in steps {
        // Keep the response handle intact: every branch below consumes the
        // complete PendingStep when it replies.
        let kind = step.kind.clone();
        let mut modal_policy = match &kind {
            crate::http_server::StepKind::Forward { modal_policy, .. }
            | crate::http_server::StepKind::Back { modal_policy, .. }
            | crate::http_server::StepKind::GoToFrame { modal_policy, .. } => {
                Some(modal_policy.clone())
            }
            crate::http_server::StepKind::SetPaused { .. } => None,
        };
        if let Err(error) =
            validate_multiplayer_step_request(host, timeline.multiplayer().admission(), &kind)
        {
            step.respond_err(RpcError::unavailable_capability(error));
            continue;
        }
        if let Some(policy) = modal_policy.as_ref()
            && let Err(error) = resolve_local_ui(policy)
        {
            step.respond_err(RpcError::unavailable_capability(error));
            continue;
        }
        if modal_policy.is_some()
            && let Some(reason) = mission_ui_block_reason
        {
            step.respond_err(RpcError::unavailable_capability(format!(
                "blocked by {reason}; dismiss it in the game before stepping"
            )));
            continue;
        }
        if let (Some(policy), Some(terminal)) =
            (modal_policy.as_mut(), terminal_debriefing.as_deref_mut())
        {
            dismiss_terminal_modal_for_step(step, policy, terminal, host, terminal_save_manager);
            continue;
        }
        let strict_session_replay =
            session_modals.is_some() && timeline.replay().playback().is_some();
        let mut accepted_dismissals = if strict_session_replay {
            Vec::new()
        } else if let Some(policy) = modal_policy.as_mut() {
            match resolve_http_step_modals(host, Some(active_modal), policy) {
                Ok(dismissals) => dismissals,
                Err(error) => {
                    step.respond_err(error);
                    continue;
                }
            }
        } else {
            Vec::new()
        };
        timeline.record_manual_host_controls(
            &manager.engine,
            accepted_dismissals
                .iter()
                .map(|dismissal| PlayerCommand::ModalDismiss {
                    kind: dismissal.kind.clone(),
                    result: dismissal.result,
                })
                .collect(),
        );

        match kind {
            crate::http_server::StepKind::Forward { n, .. } => {
                let start = timeline.frame_number();
                let result = run_forward_ticks_with_session_modals(
                    StepWorld {
                        manager: &mut *manager,
                        host: &mut *host,
                        assets,
                        dev: &mut *dev,
                        game: &mut *game,
                    },
                    timeline,
                    n,
                    modal_policy
                        .as_mut()
                        .expect("forward steps always carry a modal policy"),
                    session_modals.as_deref_mut(),
                );
                match result {
                    Ok((advanced, dismissed_during)) => {
                        accepted_dismissals.extend(dismissed_during);
                        if let Err(error) =
                            begin_synchronized_step_resync(host, timeline, &manager.engine)
                        {
                            step.respond_err(RpcError::internal(error));
                            continue;
                        }
                        step.respond_ok(serde_json::json!({
                            "direction": "forward",
                            "from_frame": start,
                            "frame": timeline.frame_number(),
                            "advanced": advanced,
                            "modals_dismissed": accepted_dismissals.len(),
                            "modal_dismissals": accepted_dismissals,
                        }));
                    }
                    Err(error) => step.respond_err(error),
                }
            }
            crate::http_server::StepKind::Back { n, .. } => {
                let Some(target) = timeline.frame_number().checked_sub(n) else {
                    step.respond_err(RpcError::invalid_request(format!(
                        "n={} exceeds current frame {}",
                        n,
                        timeline.frame_number()
                    )));
                    continue;
                };
                match rewind_with_session_modals(
                    manager,
                    host,
                    assets,
                    timeline,
                    target,
                    session_modals.as_deref_mut(),
                ) {
                    Ok(from) => {
                        if let Err(error) =
                            begin_synchronized_step_resync(host, timeline, &manager.engine)
                        {
                            step.respond_err(RpcError::internal(error));
                            continue;
                        }
                        step.respond_ok(serde_json::json!({
                            "direction": "back",
                            "from_frame": from,
                            "frame": target,
                            "rewound": from - target,
                            "modals_dismissed": accepted_dismissals.len(),
                            "modal_dismissals": accepted_dismissals,
                        }))
                    }
                    Err(e) => step.respond_err(e),
                }
            }
            crate::http_server::StepKind::GoToFrame {
                target,
                checkpoint_only,
                ..
            } => {
                if timeline.replay().playback().is_some() {
                    seek_replay_step(
                        step,
                        target,
                        checkpoint_only,
                        StepWorld {
                            manager: &mut *manager,
                            host: &mut *host,
                            assets,
                            dev: &mut *dev,
                            game: &mut *game,
                        },
                        timeline,
                        &mut modal_policy,
                        session_modals.as_deref_mut(),
                        accepted_dismissals,
                    );
                    continue;
                }
                if checkpoint_only {
                    step.respond_err(RpcError::invalid_request(
                        "checkpoint-only seeking requires a replay",
                    ));
                    continue;
                }
                let from = timeline.frame_number();
                use std::cmp::Ordering;
                let mut result: Result<&'static str, RpcError> = match target.cmp(&from) {
                    Ordering::Equal => Ok("noop"),
                    Ordering::Greater => {
                        let delta = target - from;
                        match run_forward_ticks_with_session_modals(
                            StepWorld {
                                manager: &mut *manager,
                                host: &mut *host,
                                assets,
                                dev: &mut *dev,
                                game: &mut *game,
                            },
                            timeline,
                            delta,
                            modal_policy
                                .as_mut()
                                .expect("go-to-frame steps always carry a modal policy"),
                            session_modals.as_deref_mut(),
                        ) {
                            Ok((advanced, dismissed_during)) => {
                                accepted_dismissals.extend(dismissed_during);
                                if advanced < delta {
                                    Err(RpcError::unavailable_capability(format!(
                                        "advanced {advanced} of {delta} frames before stepping stopped"
                                    )))
                                } else {
                                    Ok("forward")
                                }
                            }
                            Err(error) => Err(error),
                        }
                    }
                    Ordering::Less => rewind_with_session_modals(
                        manager,
                        host,
                        assets,
                        timeline,
                        target,
                        session_modals.as_deref_mut(),
                    )
                    .map(|_| "back"),
                };
                match if strict_session_replay {
                    Ok(Vec::new())
                } else {
                    resolve_http_step_modals(
                        host,
                        Some(active_modal),
                        modal_policy
                            .as_mut()
                            .expect("go-to-frame steps always carry a modal policy"),
                    )
                } {
                    Ok(dismissed) => accepted_dismissals.extend(dismissed),
                    Err(error) if result.is_ok() => result = Err(error),
                    Err(_) => {}
                }
                match result {
                    Ok(kind) => {
                        if let Err(error) =
                            begin_synchronized_step_resync(host, timeline, &manager.engine)
                        {
                            step.respond_err(RpcError::internal(error));
                            continue;
                        }
                        step.respond_ok(serde_json::json!({
                            "direction": "go-to-frame",
                            "from_frame": from,
                            "frame": timeline.frame_number(),
                            "applied": kind,
                            "modals_dismissed": accepted_dismissals.len(),
                            "modal_dismissals": accepted_dismissals,
                        }))
                    }
                    Err(e) => step.respond_err(e),
                }
            }
            crate::http_server::StepKind::SetPaused { paused } => {
                *manual_pause = paused;
                step.respond_ok(serde_json::json!({
                    "paused": paused,
                    "frame": timeline.frame_number(),
                }));
            }
        }
    }
}

/// A go-to-frame step during replay playback: seek the replay ordinal
/// (restarting the replay first when moving back) and reply.
fn seek_replay_step(
    step: crate::http_server::PendingStep,
    target: u32,
    checkpoint_only: bool,
    world: StepWorld<'_>,
    timeline: &mut super::runtime::TimelineRuntime,
    modal_policy: &mut Option<crate::http_server::StepModalPolicy>,
    mut session_modals: Option<&mut super::session_policy::SessionModalScheduler>,
    mut accepted_dismissals: Vec<crate::http_server::HttpModalDismissal>,
) {
    let work_started = web_time::Instant::now();
    let StepWorld {
        manager,
        host,
        assets,
        dev,
        game,
    } = world;
    let player = timeline
        .replay()
        .playback()
        .expect("replay seek requires active replay playback");
    let from = player.current_frame();
    let total = player.total_frames();
    if target > total {
        step.respond_err(RpcError::invalid_request(format!(
            "replay position {target} exceeds {total} records"
        )));
        return;
    }
    let result = (|| -> Result<(), RpcError> {
        let restored = timeline
            .restore_replay_checkpoint(
                target,
                manager,
                host,
                game,
                assets,
                session_modals.as_deref_mut(),
            )
            .map_err(|error| RpcError::internal(error.to_string()))?;
        if target < from && !restored {
            timeline
                .rewind_replay_to_start(manager, host, game, assets)
                .map_err(|error| RpcError::internal(error.to_string()))?;
            if let Some(scheduler) = session_modals.as_deref_mut() {
                *scheduler = Default::default();
                scheduler.checkpoint(0, &host.effects);
            }
        }
        let current = timeline
            .replay()
            .playback()
            .expect("active replay")
            .current_frame();
        if checkpoint_only {
            crate::blit_to_map::restore_background_patches(
                &manager.engine,
                assets,
                &mut host.frontend,
                &mut host.effects,
            );
            return Ok(());
        }
        if target > current {
            let (_, dismissed) = run_forward_ticks_with_session_modals(
                StepWorld {
                    manager: &mut *manager,
                    host: &mut *host,
                    assets,
                    dev: &mut *dev,
                    game: &mut *game,
                },
                timeline,
                target - current,
                modal_policy.as_mut().expect("seek modal policy"),
                session_modals.as_deref_mut(),
            )?;
            accepted_dismissals.extend(dismissed);
        }
        if timeline
            .replay()
            .playback()
            .expect("active replay")
            .current_frame()
            != target
        {
            return Err(RpcError::internal(
                "replay seek did not reach requested position",
            ));
        }
        crate::blit_to_map::restore_background_patches(
            &manager.engine,
            assets,
            &mut host.frontend,
            &mut host.effects,
        );
        Ok(())
    })();
    match result {
        Ok(()) => step.respond_ok(serde_json::json!({
            "direction": "go-to-frame",
            "from_frame": from,
            "frame": timeline.replay().playback().expect("active replay").current_frame(),
            "timeline_frame": timeline.frame_number(),
            "work_ms": work_started.elapsed().as_secs_f64() * 1000.0,
            "modals_dismissed": accepted_dismissals.len(),
            "modal_dismissals": accepted_dismissals,
        })),
        Err(error) => step.respond_err(error),
    }
}

/// A step request arrived while the terminal debriefing owns the mission:
/// queue its typed dismissal (explicit or auto) and reply, never stepping.
fn dismiss_terminal_modal_for_step(
    step: crate::http_server::PendingStep,
    policy: &mut crate::http_server::StepModalPolicy,
    terminal: &mut super::terminal_debriefing::TerminalDebriefingState,
    host: &mut Host,
    terminal_save_manager: Option<&crate::savegame::SaveGameManager>,
) {
    let Some(modal_kind) = terminal.current_kind() else {
        step.respond_err(RpcError::unavailable_capability(
            "blocked by mission-end leaderboard; dismiss it in the game before stepping".to_owned(),
        ));
        return;
    };
    let explicit = policy
        .dismissals
        .iter()
        .position(|dismissal| dismissal.kind == modal_kind)
        .map(|index| policy.dismissals.remove(index).result);
    let result = match explicit.or_else(|| {
        policy
            .auto_dismiss
            .then(|| default_http_modal_result(&modal_kind))
    }) {
        Some(result) => result,
        None => {
            step.respond_err(RpcError::unavailable_capability(format!(
                "blocked by modal {}; retry with auto_dismiss=true or a matching typed dismissal",
                serde_json::to_string(&modal_kind).expect("ModalKind serializes")
            )));
            return;
        }
    };
    let terminal_dismissal = crate::http_server::HttpModalDismissal {
        kind: modal_kind.clone(),
        result,
    };
    if let Err(error) = validate_http_modal_result(&modal_kind, result)
        .map_err(RpcError::invalid_request)
        .and_then(|()| authorize_http_modal_dismissals(host, &[terminal_dismissal]))
        .and_then(|()| {
            terminal
                .queue_http_result(modal_kind.clone(), result, terminal_save_manager)
                .map_err(RpcError::unavailable_capability)
        })
    {
        step.respond_err(error);
        return;
    }
    step.respond_err(RpcError::unavailable_capability(format!(
        "dismissed terminal modal {}; retry the step after the outer frame applies it",
        serde_json::to_string(&modal_kind).expect("ModalKind serializes")
    )));
}

fn validate_multiplayer_step_request(
    host: &Host,
    admission: super::runtime::MultiplayerAdmission,
    kind: &crate::http_server::StepKind,
) -> Result<(), String> {
    if host.transport.net().is_none() {
        return Ok(());
    }
    let policy = match kind {
        crate::http_server::StepKind::SetPaused { .. } => {
            return Err(
                "manual pause is disabled in multiplayer; use explicit synchronized host timeline movement"
                    .to_string(),
            );
        }
        crate::http_server::StepKind::Forward { modal_policy, .. }
        | crate::http_server::StepKind::Back { modal_policy, .. }
        | crate::http_server::StepKind::GoToFrame { modal_policy, .. } => modal_policy,
    };
    if host.transport.local_seat() != PlayerId::HOST {
        return Err(
            "manual stepping is disabled for multiplayer clients; only explicit synchronized host automation is allowed"
                .to_string(),
        );
    }
    if !policy.synchronized_multiplayer {
        return Err(
            "manual stepping is disabled in multiplayer; retry on the host with synchronized_multiplayer=true"
                .to_string(),
        );
    }
    if host.transport.reconnecting() || admission != super::runtime::MultiplayerAdmission::Running {
        return Err(
            "multiplayer snapshot synchronization is still in progress; wait for the ready barrier"
                .to_string(),
        );
    }
    Ok(())
}

fn begin_synchronized_step_resync(
    host: &mut Host,
    timeline: &mut super::runtime::TimelineRuntime,
    engine: &engine_api::Engine,
) -> Result<(), String> {
    let Some(net) = host.transport.net() else {
        return Ok(());
    };
    if host.transport.local_seat() != PlayerId::HOST {
        return Err("only the multiplayer host can synchronize manual stepping".to_string());
    }
    let frame = timeline.frame_number();
    timeline.begin_synchronized_step_resync();
    net.set_initial_snapshot(frame, engine);
    net.reconnect_all_for_snapshot(format!(
        "host synchronized automation adopted timeline frame {frame}"
    ))?;
    net.send_ready_to_sim(frame)?;
    host.transport.await_authoritative_snapshot();
    Ok(())
}

/// Run up to `n` forward ticks, applying the next recorded commands
/// on each tick when a replay is active.  Returns the number of
/// frames advanced and the typed modals resolved mid-sequence.
///
/// Any modal that becomes pending during the run (dialog, popup-scroll,
/// debriefing, sherwood report, mission-state popup) is resolved by that same
/// request policy. The keyboard step path instead refuses to step while a
/// modal is pending; that's a deliberate interactive-vs-scripted divergence.
pub(super) fn run_forward_ticks(
    world: StepWorld<'_>,
    timeline: &mut super::runtime::TimelineRuntime,
    n: u32,
    modal_policy: &mut crate::http_server::StepModalPolicy,
) -> Result<(u32, Vec<crate::http_server::HttpModalDismissal>), String> {
    run_forward_ticks_with_session_modals(world, timeline, n, modal_policy, None)
        .map_err(|error| error.to_string())
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
enum ManualHistory {
    Append,
    Retained,
}

/// An admitted manual tick owns exactly one input source. Replay takes
/// precedence over retained input, but can still reuse an existing rewind
/// slot. Only the live variant can synthesize input or start a disk record.
#[derive(Debug, serde::Serialize, serde::Deserialize)]
enum ManualFrameSource {
    Live,
    Buffered(engine_api::SimulationFrameInput),
    Replay {
        input: engine_api::SimulationFrameInput,
        after: super::runtime::TimelineFrame,
        history: ManualHistory,
    },
}

impl ManualFrameSource {
    fn records_live_input(&self) -> bool {
        matches!(self, Self::Live)
    }

    fn history(&self) -> ManualHistory {
        match self {
            Self::Live => ManualHistory::Append,
            Self::Buffered(_) => ManualHistory::Retained,
            Self::Replay { history, .. } => *history,
        }
    }

    fn replay_after(&self) -> Option<super::runtime::TimelineFrame> {
        match self {
            Self::Replay { after, .. } => Some(*after),
            _ => None,
        }
    }

    fn into_input(
        self,
        live: impl FnOnce() -> engine_api::SimulationFrameInput,
    ) -> engine_api::SimulationFrameInput {
        match self {
            Self::Live => live(),
            Self::Buffered(input) | Self::Replay { input, .. } => input,
        }
    }
}

pub(super) fn run_forward_ticks_with_session_modals(
    world: StepWorld<'_>,
    timeline: &mut super::runtime::TimelineRuntime,
    n: u32,
    modal_policy: &mut crate::http_server::StepModalPolicy,
    mut session_modals: Option<&mut super::session_policy::SessionModalScheduler>,
) -> Result<(u32, Vec<crate::http_server::HttpModalDismissal>), RpcError> {
    let StepWorld {
        manager,
        host,
        assets,
        dev,
        game,
    } = world;
    let mut advanced = 0;
    let mut dismissed = Vec::new();
    for _ in 0..n {
        // Stepping into a save-marker / load-back frame must pin or swap
        // state exactly like the normal playback admission path.
        if timeline
            .replay()
            .playback()
            .is_some_and(|player| !player.is_finished())
        {
            let player = timeline.replay().playback().expect("active replay");
            let ordinal = player.current_frame();
            let loads_state = player.load_back_for_frame(ordinal).is_some();
            let current_timeline = timeline.current_frame();
            if let Some(scheduler) = session_modals.as_deref_mut() {
                timeline
                    .replay_mut()
                    .capture_seek_checkpoint(
                        current_timeline,
                        &manager.engine,
                        host,
                        game,
                        scheduler,
                    )
                    .map_err(|error| RpcError::internal(error.to_string()))?;
                scheduler.checkpoint(ordinal, &host.effects);
            }
            timeline
                .apply_playback_timeline_events(host, game, manager, assets)
                .map_err(|error| RpcError::internal(error.to_string()))?;
            if loads_state && let Some(scheduler) = session_modals.as_deref_mut() {
                scheduler.after_load_back();
            }
        }
        let frame = timeline.frame_number();
        let buffered_frame = if frame < timeline.history().buffer().next_record_frame() {
            let Some(recorded) = timeline.history().buffer().frame_for(frame).cloned() else {
                return Err(RpcError::unavailable_capability(format!(
                    "cannot step frame {frame}: rewind command history starts at frame {}",
                    timeline.history().buffer().oldest_cmd_frame()
                )));
            };
            Some(recorded)
        } else {
            None
        };

        let mut recorded_modals = super::session_policy::ReplayModalDismissals::default();
        let step_timeline = timeline.current_frame();
        let source = match timeline
            .replay_mut()
            .consume_frame_for_step(step_timeline)
            .map_err(|error| RpcError::internal(error.to_string()))?
        {
            super::runtime::ReplayStepAdmission::NoActiveReplay => match buffered_frame {
                Some(input) => ManualFrameSource::Buffered(input),
                None => ManualFrameSource::Live,
            },
            super::runtime::ReplayStepAdmission::Recorded(recorded) => {
                // A session adapter retains active batch ownership during
                // recorded forward steps. Graphical debugger scrubbing keeps
                // its explicit presentation-discontinuity policy without it.
                if session_modals.is_some() {
                    recorded_modals.begin_replay_frame();
                    for control in recorded.host_controls {
                        match control {
                            robin_engine::replay::ReplayHostControl::ModalDismiss {
                                modal,
                                result,
                            } => recorded_modals.push_back(PlayerCommand::ModalDismiss {
                                kind: modal,
                                result,
                            }),
                        }
                    }
                }
                if recorded.timeline_before != frame {
                    return Err(RpcError::internal(format!(
                        "replay ordinal admitted at timeline {}, current timeline is {}",
                        recorded.timeline_before, frame
                    )));
                }
                ManualFrameSource::Replay {
                    input: recorded.input,
                    after: super::runtime::TimelineFrame::from_wire(recorded.timeline_after),
                    history: if buffered_frame.is_some() {
                        ManualHistory::Retained
                    } else {
                        ManualHistory::Append
                    },
                }
            }
            super::runtime::ReplayStepAdmission::Finished {
                ordinal,
                total_frames,
            } => {
                return Err(RpcError::unavailable_capability(format!(
                    "cannot step replay at timeline frame {frame}: replay is finished at ordinal {ordinal} of {total_frames}"
                )));
            }
        };

        // HTTP stepping can advance multiple ticks inside one host frame,
        // so each admitted tick needs its own pre-tick checkpoints. Detect a
        // replay EOF before opening either transaction.
        let engine = &mut manager.engine;
        let mut transaction = timeline.open_manual_frame(engine, source.records_live_input());
        transaction.restrict_hourglass(
            game.should_run_hourglass(
                false,
                !game
                    .operation
                    .is(robin_engine::game_operation::GameCode::LevelInProgress),
                false,
            ),
        );
        if source.replay_after().is_some() && host.transport.net().is_none() {
            timeline.begin_replay_seek_history_frame(frame, engine);
        } else {
            timeline.begin_history_frame(frame, engine);
        }
        // Force-unpaused tick.  Same as the live-frame path at the
        // top of `run_mission`'s tick block, minus the paused /
        // rewind_active gating — stepping while paused is the whole
        // point of the endpoint.
        let application_context = host.application_context().clone();
        let record_live_input = source.records_live_input();
        let append_history = source.history() == ManualHistory::Append;
        let replay_timeline_after = source.replay_after();
        if !append_history && replay_timeline_after.is_none() {
            timeline.replay_buffered_paused_inputs(engine, assets, frame);
        }
        let simulation_frame = source.into_input(|| transaction.authoritative_input());
        transaction.adopt_authoritative_input(simulation_frame.clone());
        // Buffered scrubbing is not a new live record. The linear recorder
        // stays at its frontier until that retained future has been replayed.
        // TODO: recording a new branch while rewound requires an explicit
        // raw-checkpoint transition, not the save/load projection protocol.
        timeline
            .replay_mut()
            .begin_recording(&mut transaction, record_live_input);
        transaction.admit_inline_transaction();
        let history_input = append_history.then(|| simulation_frame.clone());
        let tick_exit_code = game
            .run_engine_tick(
                &mut host.frontend,
                &mut host.audio,
                &mut host.effects,
                &application_context,
                host.transport.local_seat(),
                assets,
                engine,
                dev,
                simulation_frame,
                false,
                false,
            )
            .map_err(|error| RpcError::internal(error.to_string()))?;

        if replay_timeline_after.is_some()
            && let Some(code) = tick_exit_code
        {
            super::session_policy::validate_replay_terminal(
                code,
                transaction.commands(),
                transaction.post_commands(),
            )
            .map_err(RpcError::internal)?;
            game.operation
                .set(robin_engine::game_operation::GameCode::LevelInProgress);
        }

        let after = replay_timeline_after.unwrap_or_else(|| timeline.current_frame().next());
        if append_history && after.number() > frame {
            timeline.history_mut().commit(
                history_input.expect("appending history retains the admitted input"),
                engine,
            );
        }
        advanced += after
            .number()
            .checked_sub(frame)
            .expect("admitted step must not move backwards within its transaction");
        if replay_timeline_after.is_some() {
            timeline.adopt_frame(after);
        } else {
            timeline.advance_frame();
        }
        transaction.commit_timeline_after(timeline.current_frame());
        if append_history && after.number() == frame {
            timeline.commit_paused_history(&transaction);
        }
        refresh_authoritative_multiplayer_state(host, timeline.frame_number(), engine);

        // If the tick queued any modal, drop it silently and keep
        // going.  Without this the caller's `step N` would stop at
        // the first dialog and the next step request would do the
        // same dance — making `step 1000` advance only as far as
        // the first scripted dialog.
        let modal_result = if replay_timeline_after.is_some() && session_modals.is_some() {
            let scheduler = session_modals
                .as_deref_mut()
                .expect("session adapter checked");
            let mut accepted = Vec::new();
            while let Some(PlayerCommand::ModalDismiss { kind, result }) = scheduler.advance(
                &mut host.effects,
                &mut recorded_modals,
                super::session_policy::ModalDecisionSource::Recorded,
            ) {
                accepted.push(crate::http_server::HttpModalDismissal { kind, result });
                if recorded_modals.is_empty() {
                    break;
                }
            }
            recorded_modals.assert_consumed();
            Ok(accepted)
        } else if modal_state_pending(host) {
            resolve_http_step_modals(host, None, modal_policy)
        } else {
            Ok(Vec::new())
        };
        if let Ok(accepted) = &modal_result {
            transaction
                .modal_dismissals
                .extend(
                    accepted
                        .iter()
                        .map(|dismissal| PlayerCommand::ModalDismiss {
                            kind: dismissal.kind.clone(),
                            result: dismissal.result,
                        }),
                );
        }
        // Even a strict modal policy which stops this request has already
        // executed the tick. Persist it before returning that error.
        timeline.finish_recording(&mut transaction);
        dismissed.extend(modal_result?);
        if let (Some(scheduler), Some(player)) =
            (session_modals.as_deref_mut(), timeline.replay().playback())
        {
            scheduler.checkpoint(player.current_frame(), &host.effects);
        }
    }
    Ok((advanced, dismissed))
}

/// Rewind to `target`, restoring rollback state from the rewind
/// buffer and syncing the replay cursor if one is active.
/// Returns the frame we rewound from on success.
fn rewind_with_session_modals(
    manager: &mut engine_manager_api::EngineManager,
    host: &mut Host,
    assets: &engine_api::LevelAssets,
    timeline: &mut super::runtime::TimelineRuntime,
    target: u32,
    session_modals: Option<&mut super::session_policy::SessionModalScheduler>,
) -> Result<u32, RpcError> {
    // Resolve without leaving the playback cursor changed, before mutating Engine or Host.
    let restore_ordinal = if let Some(scheduler) = session_modals.as_ref() {
        let ordinal = timeline
            .replay()
            .resolve_ordinal(super::runtime::TimelineFrame::from_wire(target))
            .map_err(|error| RpcError::unavailable_capability(error.to_string()))?
            .map(|ordinal| ordinal.number());
        if let Some(ordinal) = ordinal {
            scheduler
                .validate_restore(ordinal)
                .map_err(RpcError::unavailable_capability)?;
        }
        ordinal
    } else {
        None
    };
    let from = rewind_to_frame(manager, host, assets, timeline, target)?;
    if let (Some(ordinal), Some(scheduler)) = (restore_ordinal, session_modals) {
        assert_eq!(
            timeline
                .replay()
                .playback()
                .expect("seek replay")
                .current_frame(),
            ordinal
        );
        scheduler.restore(ordinal, &mut host.effects);
    }
    Ok(from)
}

fn rewind_to_frame(
    manager: &mut engine_manager_api::EngineManager,
    host: &mut Host,
    assets: &engine_api::LevelAssets,
    timeline: &mut super::runtime::TimelineRuntime,
    target: u32,
) -> Result<u32, RpcError> {
    let Some(oldest) = timeline.history().buffer().oldest_reachable_frame() else {
        return Err(RpcError::unavailable_capability("rewind buffer empty"));
    };
    if target < oldest {
        return Err(RpcError::unavailable_capability(format!(
            "target frame {target} is older than the oldest retained snapshot ({oldest})"
        )));
    }
    let from = timeline.frame_number();
    timeline.history_mut().begin_rewind_session();
    let restored = timeline.restore_retained_frame(
        manager,
        assets,
        super::runtime::TimelineFrame::from_wire(target),
    );
    timeline.history_mut().end_rewind_session();
    if !restored {
        return Err(RpcError::internal(
            "rewind_to failed (no matching snapshot)",
        ));
    }
    refresh_authoritative_multiplayer_state(host, timeline.frame_number(), &manager.engine);
    Ok(from)
}

/// Keep reconnect admission and input stamping aligned with debugger-driven
/// timeline movement. Manual HTTP steps bypass the normal outer-frame commit,
/// which otherwise refreshes both pieces of host-authoritative network state.
fn refresh_authoritative_multiplayer_state(host: &Host, frame: u32, engine: &engine_api::Engine) {
    if let Some(net) = host.transport.net()
        && host.transport.local_seat() == PlayerId::HOST
    {
        net.publish_frame(frame);
        net.set_initial_snapshot(frame, engine);
    }
}

/// True iff the engine has queued a modal dialog / debriefing / scroll
/// / sherwood report that hasn't been shown yet.  Used to gate the
/// interactive step-forward/back hotkeys (they refuse while a modal is
/// pending).  The HTTP stepping path uses `dismiss_pending_modals`
/// instead — scripted drivers want the sim to keep advancing.
pub(super) fn modal_state_pending(host: &Host) -> bool {
    host.effects.dialogue_count() != 0
        || host.effects.popup_text_count() != 0
        || host.effects.debriefing_count() != 0
        || host.effects.has_sherwood_report()
        || host.effects.has_signal(HostSignal::MissionStatePopup)
}

/// Silently drop every queued modal on `host`. Used by non-interactive
/// graphical drivers such as HTTP stepping and mission-map rendering so they
/// never deadlock on the blocking dialog/debriefing/popup UI. Returns the
/// number of modals that were dropped so the step reply can surface
/// it (mostly for debuggability: "why did my scripted driver miss the
/// briefing?" — because it was dismissed, here's the count).
pub(super) fn dismiss_pending_modals(host: &mut Host) -> usize {
    let n = host.effects.dialogue_count()
        + host.effects.popup_text_count()
        + host.effects.debriefing_count()
        + host.effects.has_sherwood_report() as usize
        + host.effects.has_signal(HostSignal::MissionStatePopup) as usize;
    if n > 0 {
        tracing::debug!(
            "non-interactive driver: dismissing {} pending modal(s) \
             (dialogues={}, popups={}, debriefings={}, sherwood_report={}, mission_state={})",
            n,
            host.effects.dialogue_count(),
            host.effects.popup_text_count(),
            host.effects.debriefing_count(),
            host.effects.has_sherwood_report(),
            host.effects.has_signal(HostSignal::MissionStatePopup),
        );
    }
    drop(
        host.effects
            .take_modals(robin_engine::engine::HostModalPhase::Dialogue),
    );
    drop(
        host.effects
            .take_modals(robin_engine::engine::HostModalPhase::Popup),
    );
    drop(
        host.effects
            .take_modals(robin_engine::engine::HostModalPhase::Debriefing),
    );
    host.effects.take_sherwood_report();
    host.effects.take_signal(HostSignal::MissionStatePopup);
    n
}

fn default_http_modal_result(
    kind: &robin_engine::player_command::ModalKind,
) -> robin_engine::player_command::DialogResult {
    use robin_engine::player_command::DialogResult;
    match kind {
        // Automation's historical behavior was to continue informational
        // screens and decline/abort choice screens.
        robin_engine::player_command::ModalKind::Dialog { .. }
        | robin_engine::player_command::ModalKind::PopupText { .. }
        | robin_engine::player_command::ModalKind::SherwoodReport
        | robin_engine::player_command::ModalKind::Debriefing { .. }
        | robin_engine::player_command::ModalKind::FinalDebriefing { .. } => {
            DialogResult::Completed
        }
        robin_engine::player_command::ModalKind::MissionState { .. } => DialogResult::Aborted,
    }
}

use super::session_policy::validate_modal_result as validate_http_modal_result;

/// Apply multiplayer authority to HTTP-supplied modal outcomes before any
/// local presentation state is changed. A host publishes the same decision
/// its own UI would publish; a client can only submit an advisory proposal and
/// must keep the modal open until that decision comes back from the host.
fn authorize_http_modal_dismissals(
    host: &Host,
    dismissals: &[crate::http_server::HttpModalDismissal],
) -> Result<(), RpcError> {
    let Some(net) = host.transport.net() else {
        return Ok(());
    };

    if host.transport.local_seat() == PlayerId::HOST {
        for dismissal in dismissals {
            let instance = net
                .open_modal_instance(&dismissal.kind)
                .map_err(RpcError::internal)?;
            net.decide_modal_dismiss(instance, dismissal.kind.clone(), dismissal.result)
                .map_err(RpcError::internal)?;
            net.complete_modal_instance(&dismissal.kind, instance)
                .map_err(RpcError::internal)?;
        }
        Ok(())
    } else {
        for dismissal in dismissals {
            let instance = net
                .open_modal_instance(&dismissal.kind)
                .map_err(RpcError::internal)?;
            net.propose_modal_dismiss(instance, dismissal.kind.clone(), dismissal.result)
                .map_err(RpcError::internal)?;
        }
        Err(RpcError::unavailable_capability(format!(
            "blocked by host-authoritative multiplayer modal; submitted {} proposal(s) and left local modal state unchanged",
            dismissals.len()
        )))
    }
}

fn resolve_http_step_modals(
    host: &mut Host,
    active_modal: Option<&mut Option<ActiveModal>>,
    policy: &mut crate::http_server::StepModalPolicy,
) -> Result<Vec<crate::http_server::HttpModalDismissal>, RpcError> {
    use robin_engine::player_command::{MissionStateModalKind, ModalKind};

    let mut pending = host.effects.pending_modal_kinds();
    if host.effects.has_signal(HostSignal::MissionStatePopup) {
        pending.push(ModalKind::MissionState {
            kind: MissionStateModalKind::LeaveMissionNow,
        });
    }
    if let Some(active) = active_modal.as_deref()
        && let Some(kind) = active.as_ref().and_then(ActiveModal::kind)
    {
        pending.push(kind);
    }
    if pending.is_empty() {
        return Ok(Vec::new());
    }

    let mut accepted = Vec::with_capacity(pending.len());
    for kind in pending {
        let explicit = policy
            .dismissals
            .iter()
            .position(|dismissal| dismissal.kind == kind)
            .map(|index| policy.dismissals.remove(index).result);
        let result = explicit
            .or_else(|| policy.auto_dismiss.then(|| default_http_modal_result(&kind)))
            .ok_or_else(|| {
                RpcError::unavailable_capability(format!(
                    "blocked by modal {}; retry with auto_dismiss=true or a matching typed dismissal",
                    serde_json::to_string(&kind).expect("ModalKind serializes")
                ))
            })?;
        validate_http_modal_result(&kind, result).map_err(RpcError::invalid_request)?;
        accepted.push(crate::http_server::HttpModalDismissal { kind, result });
    }

    authorize_http_modal_dismissals(host, &accepted)?;
    dismiss_pending_modals(host);
    if let Some(active) = active_modal {
        active.take();
    }
    Ok(accepted)
}

#[cfg(test)]
mod tests {
    /// Borrow the test's mission locals as one [`StepWorld`].
    macro_rules! step_world {
        ($manager:ident, $host:ident, $assets:ident, $dev:ident, $game:ident) => {
            StepWorld {
                manager: &mut $manager,
                host: &mut $host,
                assets: &$assets,
                dev: &mut $dev,
                game: &mut $game,
            }
        };
    }
    use super::*;
    use crate::rewind::RewindBuffer;
    use robin_engine::campaign::Campaign;
    use robin_engine::replay::{
        REPLAY_SCHEMA_VERSION, ReplayFile, ReplayFrame, ReplayHeader, ReplayPlayer,
    };
    use std::collections::BTreeMap;

    fn one_frame_replay(input: engine_api::SimulationFrameInput) -> ReplayPlayer {
        ReplayPlayer::new(
            one_frame_replay_file(input)
                .try_into()
                .expect("valid replay fixture"),
        )
    }

    fn one_frame_replay_file(input: engine_api::SimulationFrameInput) -> ReplayFile {
        ReplayFile {
            header: ReplayHeader {
                mission_profiles: None,
                mission_id: "step-test".into(),
                mission_assets: robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                    "step-test",
                    "step-test",
                    "step-test",
                )
                .unwrap(),
                rng_seed: 0,
                sim_config: engine_api::SimConfig::default(),
                spellforge_package: None,
                version: REPLAY_SCHEMA_VERSION,
                total_frames: 1,
                rankability: robin_engine::replay_rankability::ReplayRankability::rankable(),
                campaign: bitcode::encode(&Campaign::default()),
            },
            frames: BTreeMap::from([(
                0,
                ReplayFrame {
                    timeline_before: 0,
                    timeline_after: 1,
                    input,
                    host_controls: Vec::new(),
                },
            )]),
            hashes: BTreeMap::new(),
            save_markers: BTreeMap::new(),
            load_backs: BTreeMap::new(),
        }
    }

    #[test]
    fn replay_audio_does_not_resolve_consumed_speech_again() {
        let (assets, manager, _, _, _, _) = stepping_fixture(None);
        let before = manager.engine.encode_native_snapshot();
        let resolved = crate::sound::ResolvedHostExclamation {
            actor_id: 126,
            identifier: 1213333504,
            exclamation_id: 0,
            length_ms: 1000,
        };
        assert!(resolve_audio_boundary(&manager.engine, &assets, vec![resolved], true).is_none());
        assert_eq!(manager.engine.encode_native_snapshot(), before);
    }

    #[test]
    fn live_audio_ignores_stale_mixer_speech_after_reconstruction() {
        let (assets, manager, _, _, _, _) = stepping_fixture(None);
        let resolved = crate::sound::ResolvedHostExclamation {
            actor_id: 126,
            identifier: 1213333504,
            exclamation_id: 0,
            length_ms: 1000,
        };
        assert!(resolve_audio_boundary(&manager.engine, &assets, vec![resolved], false).is_none());
    }

    #[test]
    fn network_correction_drops_stale_live_resolution_but_preserves_replay_facts() {
        let (assets, manager, _, _, _, _) = stepping_fixture(None);
        let stale = robin_engine::sound::ResolvedExclamation {
            actor_id: 142,
            identifier: 0x5742_000b,
            exclamation_id: 11,
            duration_frames: 25,
        };
        let mut live = Some(engine_api::SoundBoundary::live(vec![stale.clone()]));
        refresh_live_sound_boundary(&mut live, &manager.engine, &assets, true);
        assert!(live.unwrap().resolutions.is_empty());
        let mut frame = engine_api::SimulationFrameInput::default();
        frame.external_facts.sound_boundary =
            Some(engine_api::SoundBoundary::live(vec![stale.clone()]));
        reconstruct_network_sound_boundary(&manager.engine, &assets, &mut frame, false);
        assert!(frame.external_facts.sound_boundary.is_none());
        frame.external_facts.sound_boundary =
            Some(engine_api::SoundBoundary::replay(vec![stale.clone()]));
        reconstruct_network_sound_boundary(&manager.engine, &assets, &mut frame, false);
        assert_eq!(
            frame
                .external_facts
                .sound_boundary
                .unwrap()
                .resolutions
                .len(),
            1
        );
        let mut recorded = Some(engine_api::SoundBoundary::replay(vec![stale]));
        refresh_live_sound_boundary(&mut recorded, &manager.engine, &assets, true);
        assert_eq!(recorded.unwrap().resolutions.len(), 1);
    }

    #[test]
    fn replay_upgrade_resamples_stale_speech_without_changing_commands() {
        let (assets, manager, _, _, _, _) = stepping_fixture(None);
        let mut frame = engine_api::SimulationFrameInput::default();
        frame.commands.push(
            robin_engine::player_command::PlayerInput::new(
                robin_engine::player_command::PlayerId::HOST,
                robin_engine::player_command::PlayerCommand::CrouchDown,
            )
            .into(),
        );
        let commands = serde_json::to_value(&frame.commands).unwrap();
        frame.external_facts.sound_boundary = Some(engine_api::SoundBoundary::live(vec![
            robin_engine::sound::ResolvedExclamation {
                actor_id: 64,
                identifier: 29,
                exclamation_id: 29,
                duration_frames: 25,
            },
        ]));
        reconstruct_live_sound_boundary(&manager.engine, &assets, &mut frame);
        assert!(frame.external_facts.sound_boundary.is_none());
        assert_eq!(serde_json::to_value(&frame.commands).unwrap(), commands);
    }

    #[test]
    fn missing_soldier_remark_completes_in_order_without_delaying_other_speech() {
        use robin_engine::sound::{ExclamationGroup, PendingExclamation};
        let catalog = engine_api::SpeechTimingCatalog {
            groups: [(
                0x4e53_000d,
                engine_api::SpeechTimingGroup {
                    gaps: 0,
                    variants: vec![engine_api::SpeechTimingVariant {
                        sample_identity: "fixture.wav".into(),
                        duration_frames: Some(19),
                    }],
                },
            )]
            .into(),
        };
        let pending = [(1, 0x1d, -1), (4, 0x0d, 0), (5, 0x0d, 2)].map(
            |(actor_id, exclamation_id, variant)| PendingExclamation {
                actor_id,
                exclamation_id,
                profile_id: 0x4e53_0000,
                group: ExclamationGroup::Soldier,
                variant,
            },
        );
        let boundary = resolve_pending_speech(&pending, &catalog).unwrap();
        assert_eq!(
            boundary
                .resolutions
                .iter()
                .map(|r| (r.actor_id, r.identifier, r.duration_frames))
                .collect::<Vec<_>>(),
            [
                (1, 0x4e53_001d, 0),
                (4, 0x4e53_000d, 19),
                (5, 0x4e53_000d, 0)
            ]
        );
    }

    #[test]
    fn reconstructed_speech_resolves_the_complete_canonical_fifo() {
        use robin_engine::sound::{ExclamationGroup, PendingExclamation};
        let catalog = engine_api::SpeechTimingCatalog {
            groups: [30u16, 11]
                .into_iter()
                .map(|id| {
                    (
                        0x5742_0000 | u32::from(id),
                        engine_api::SpeechTimingGroup {
                            gaps: 0,
                            variants: vec![engine_api::SpeechTimingVariant {
                                sample_identity: "fixture.wav".into(),
                                duration_frames: Some(25),
                            }],
                        },
                    )
                })
                .collect(),
        };
        let pending: Vec<_> = [(141, 30), (142, 11)]
            .into_iter()
            .map(|(actor_id, exclamation_id)| PendingExclamation {
                actor_id,
                exclamation_id,
                profile_id: 0x5742_0000,
                group: ExclamationGroup::Civilian,
                variant: -1,
            })
            .collect();
        let boundary = resolve_pending_speech(&pending, &catalog).unwrap();
        assert_eq!(
            boundary
                .resolutions
                .iter()
                .map(|r| r.actor_id)
                .collect::<Vec<_>>(),
            vec![141, 142]
        );
        assert!(boundary.resolutions.iter().all(|r| r.duration_frames == 25));
    }

    fn stepping_fixture(
        replay_player: Option<ReplayPlayer>,
    ) -> (
        engine_api::LevelAssets,
        engine_manager_api::EngineManager,
        Host,
        engine_api::DevState,
        Game,
        super::super::runtime::TimelineRuntime,
    ) {
        let mut assets = engine_api::LevelAssets::new();
        let engine = engine_api::Engine::new_for_test_with_level_size(
            1024.0,
            768.0,
            Campaign::default(),
            &mut assets,
            4096.0,
            4096.0,
        )
        .expect("fixture engine");
        let timeline = super::super::runtime::TimelineRuntime::new(
            super::super::replay_init::ReplayAndRollback {
                recording_control: std::sync::Arc::<crate::replay_service::ReplayService>::default(
                )
                .recording(),
                recorder: None,
                player: replay_player,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            super::super::runtime::FrameContract::Graphical,
            false,
            true,
        );
        (
            assets,
            engine_manager_api::EngineManager::new(engine),
            Host::default(),
            engine_api::DevState::default(),
            Game::default(),
            timeline,
        )
    }

    #[test]
    fn manual_input_owner_couples_recording_history_and_authoritative_input() {
        use super::super::runtime::TimelineFrame;
        use super::{ManualFrameSource, ManualHistory};
        let retained = engine_api::SimulationFrameInput::no_hourglass();
        let buffered = ManualFrameSource::Buffered(retained.clone());
        assert!(!buffered.records_live_input());
        assert_eq!(buffered.history(), ManualHistory::Retained);
        assert_eq!(buffered.replay_after(), None);
        assert!(
            !buffered
                .into_input(|| panic!("buffered input is authoritative"))
                .run_hourglass
        );
        for history in [ManualHistory::Append, ManualHistory::Retained] {
            let replay = ManualFrameSource::Replay {
                input: retained.clone(),
                after: TimelineFrame::ZERO,
                history,
            };
            assert!(!replay.records_live_input());
            assert_eq!(replay.history(), history);
            assert_eq!(replay.replay_after(), Some(TimelineFrame::ZERO));
            assert!(
                !replay
                    .into_input(|| panic!("replay input is authoritative"))
                    .run_hourglass
            );
        }
        let live = ManualFrameSource::Live;
        assert!(live.records_live_input());
        assert_eq!(live.history(), ManualHistory::Append);
        assert_eq!(live.replay_after(), None);
        assert!(live.into_input(Default::default).run_hourglass);
    }

    #[test]
    fn complete_normal_frame_then_manual_ticks_are_live_recorded_and_reconstructible() {
        use super::super::runtime::{FrameCommitPolicy, MissionFrame};
        use robin_engine::replay::{ReplayData, ReplayRecorder, state_hash};

        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(None);
        let initial = manager.engine.clone();
        let file = tempfile::NamedTempFile::new().unwrap();
        let path = file.path().to_string_lossy().into_owned();
        timeline.replay_mut().install_test_recorder(
            ReplayRecorder::new(
                &path,
                "step-test".into(),
                robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                    "step-test",
                    "step-test",
                    "step-test",
                )
                .unwrap(),
                0,
                engine_api::SimConfig::default(),
                &Campaign::default(),
            )
            .unwrap(),
        );

        // Match the interactive boundary: capture BEFORE input, execute the
        // normal tick, include its late post-refresh command, then commit
        // history AND its live recorder token before servicing the HTTP step.
        let mut normal = MissionFrame::new(0);
        timeline.open_frame(&mut normal, &manager.engine);
        timeline.replay_mut().begin_recording(&mut normal, true);
        normal.stage_post_commands().push(PlayerInput::new(
            PlayerId::HOST,
            PlayerCommand::SetLockAlt(true),
        ));
        let application_context = host.application_context().clone();
        timeline.lifecycle_mut().run_simulation(|| {
            game.run_engine_tick(
                &mut host.frontend,
                &mut host.audio,
                &mut host.effects,
                &application_context,
                host.transport.local_seat(),
                &assets,
                &mut manager.engine,
                &mut dev,
                normal.authoritative_input(),
                false,
                false,
            )
            .unwrap()
        });

        timeline.advance_frame();
        normal.commit_timeline_after(timeline.current_frame());
        timeline.commit_simulation_history(
            &mut manager,
            &normal,
            FrameCommitPolicy {
                store_rewind_commands: true,
            },
        );
        timeline.finish_recording(&mut normal);
        host.effects.extend_dialogues([7]);
        let accepted = resolve_http_step_modals(&mut host, None, &mut Default::default()).unwrap();
        timeline.record_manual_host_controls(
            &manager.engine,
            accepted
                .iter()
                .map(|dismissal| PlayerCommand::ModalDismiss {
                    kind: dismissal.kind.clone(),
                    result: dismissal.result,
                })
                .collect(),
        );
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            4,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(timeline.frame_number(), 5);
        assert_eq!(timeline.history().buffer().next_record_frame(), 5);
        let expected = state_hash(&manager.engine);
        let retained_inputs: Vec<_> = (0..5)
            .map(|frame| {
                serde_json::to_value(timeline.history().buffer().frame_for(frame).unwrap()).unwrap()
            })
            .collect();
        // Existing backwards controls remain available during recording.
        // Replaying the retained future must not append old timeline frames
        // to the recorder's already-committed dense ordinal frontier.
        rewind_to_frame(&mut manager, &mut host, &assets, &mut timeline, 4).unwrap();
        host.effects.extend_dialogues([8]);
        let accepted = resolve_http_step_modals(&mut host, None, &mut Default::default()).unwrap();
        timeline.record_manual_host_controls(
            &manager.engine,
            accepted
                .iter()
                .map(|dismissal| PlayerCommand::ModalDismiss {
                    kind: dismissal.kind.clone(),
                    result: dismissal.result,
                })
                .collect(),
        );
        // A zero-tick request can dismiss UI while scrubbing, but cannot
        // append a backwards stationary record into the live stream.
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            0,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(host.effects.dialogue_count(), 0);
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(state_hash(&manager.engine), expected);
        assert_eq!(timeline.history().buffer().next_record_frame(), 5);
        for (frame, input) in retained_inputs.iter().enumerate() {
            assert_eq!(
                &serde_json::to_value(timeline.history().buffer().frame_for(frame as u32).unwrap())
                    .unwrap(),
                input,
                "buffered stepping must retain the original history input"
            );
        }
        timeline.replay_mut().seal();
        let replay = ReplayData::from_file(&path).unwrap();
        assert_eq!(replay.frame_count(), 6);
        assert!(!replay.frame(0).unwrap().input.post_commands.is_empty());
        let modal_boundary = replay.frame(1).unwrap();
        assert_eq!(
            (
                modal_boundary.timeline_before,
                modal_boundary.timeline_after
            ),
            (1, 1)
        );
        assert_eq!(modal_boundary.host_controls.len(), 1);
        assert!(!modal_boundary.input.run_hourglass);
        assert!(!modal_boundary.input.run_post_initialize);
        for ordinal in [0, 2, 3, 4, 5] {
            let frame = replay.frame(ordinal).unwrap();
            let tick = if ordinal == 0 { 0 } else { ordinal - 1 };
            assert_eq!(
                (frame.timeline_before, frame.timeline_after),
                (tick, tick + 1)
            );
            assert_eq!(
                serde_json::to_value(&frame.input).unwrap(),
                serde_json::to_value(timeline.history().buffer().frame_for(tick).unwrap()).unwrap()
            );
        }

        let (
            _,
            mut playback_manager,
            mut playback_host,
            mut playback_dev,
            mut playback_game,
            mut playback,
        ) = stepping_fixture(Some(ReplayPlayer::new(replay)));
        playback_manager.engine = initial;
        run_forward_ticks(
            StepWorld {
                manager: &mut playback_manager,
                host: &mut playback_host,
                assets: &assets,
                dev: &mut playback_dev,
                game: &mut playback_game,
            },
            &mut playback,
            6,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(state_hash(&playback_manager.engine), expected);
        // Replay admission wins over buffered input, but the rewind slots
        // are still retained. Re-cross the recorded final frame through this
        // separate source path without appending or replacing its history.
        rewind_to_frame(
            &mut playback_manager,
            &mut playback_host,
            &assets,
            &mut playback,
            4,
        )
        .unwrap();
        assert_eq!(playback.replay().playback().unwrap().current_frame(), 5);
        assert_eq!(playback.history().buffer().next_record_frame(), 5);
        let (advanced, _) = run_forward_ticks(
            StepWorld {
                manager: &mut playback_manager,
                host: &mut playback_host,
                assets: &assets,
                dev: &mut playback_dev,
                game: &mut playback_game,
            },
            &mut playback,
            1,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(advanced, 1);
        assert_eq!(state_hash(&playback_manager.engine), expected);
        assert_eq!(playback.frame_number(), 5);
        assert_eq!(playback.replay().playback().unwrap().current_frame(), 6);
        assert_eq!(playback.history().buffer().next_record_frame(), 5);
        for (frame, input) in retained_inputs.iter().enumerate() {
            assert_eq!(
                &serde_json::to_value(playback.history().buffer().frame_for(frame as u32).unwrap())
                    .unwrap(),
                input,
                "replay stepping must retain the original history input"
            );
        }
        rewind_to_frame(&mut manager, &mut host, &assets, &mut timeline, 4).unwrap();
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(state_hash(&manager.engine), expected);
    }

    #[test]
    fn strict_modal_stop_keeps_the_executed_live_tick_in_the_recorder() {
        use robin_engine::replay::{ReplayData, ReplayRecorder};
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(None);
        let file = tempfile::NamedTempFile::new().unwrap();
        let path = file.path().to_string_lossy().into_owned();
        timeline.replay_mut().install_test_recorder(
            ReplayRecorder::new(
                &path,
                "step-test".into(),
                robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                    "step-test",
                    "step-test",
                    "step-test",
                )
                .unwrap(),
                0,
                engine_api::SimConfig::default(),
                &Campaign::default(),
            )
            .unwrap(),
        );
        // Model a modal encountered at the tick's post-dispatch boundary.
        // The strict policy leaves it pending, but cannot unexecute the tick.
        host.effects.extend_dialogues([7]);
        let mut policy = crate::http_server::StepModalPolicy {
            auto_dismiss: false,
            ..Default::default()
        };
        let error = run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            4,
            &mut policy,
        )
        .unwrap_err();
        assert!(error.contains("blocked by modal"));
        assert_eq!(timeline.frame_number(), 1);
        assert_eq!(host.effects.dialogue_count(), 1);
        policy.auto_dismiss = true;
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut policy,
        )
        .unwrap();
        timeline.replay_mut().seal();
        let replay = ReplayData::from_file(&path).unwrap();
        assert_eq!(replay.frame_count(), 2);
        assert!(replay.frame(0).unwrap().host_controls.is_empty());
        assert_eq!(replay.frame(1).unwrap().host_controls.len(), 1);
        assert_eq!(replay.frame(1).unwrap().timeline_after, 2);
    }

    #[test]
    fn recorded_forward_step_uses_existing_session_batch_across_stationary_dismissal() {
        use super::super::session_policy::{
            ModalDecisionSource, ReplayModalDismissals, SessionModalScheduler,
        };
        use robin_engine::player_command::{DialogResult, ModalKind};
        let mut file = one_frame_replay_file(engine_api::SimulationFrameInput::default());
        file.header.total_frames = 2;
        file.frames.insert(
            0,
            ReplayFrame {
                timeline_before: 0,
                timeline_after: 0,
                input: engine_api::SimulationFrameInput::default()
                    .with_hourglass(false)
                    .with_post_initialize(false),
                host_controls: vec![robin_engine::replay::ReplayHostControl::ModalDismiss {
                    modal: ModalKind::PopupText { text_id: 7 },
                    result: DialogResult::Completed,
                }],
            },
        );
        file.frames.insert(
            1,
            ReplayFrame {
                timeline_before: 0,
                timeline_after: 1,
                input: engine_api::SimulationFrameInput::default().with_post_initialize(true),
                host_controls: Vec::new(),
            },
        );
        let player = ReplayPlayer::new(file.try_into().unwrap());
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(Some(player));
        let mut scheduler = SessionModalScheduler::default();
        host.effects.extend_popup_texts([7]);
        scheduler.advance(
            &mut host.effects,
            &mut ReplayModalDismissals::default(),
            ModalDecisionSource::Recorded,
        );
        assert!(scheduler.is_active());
        let before_tick = manager.engine.simulation_tick().number();
        let mut strict = crate::http_server::StepModalPolicy {
            auto_dismiss: false,
            dismissals: Vec::new(),
            ..Default::default()
        };
        let stationary = run_forward_ticks_with_session_modals(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut strict,
            Some(&mut scheduler),
        )
        .unwrap();
        assert_eq!(stationary.0, 0);
        assert_eq!(stationary.1.len(), 1);
        assert_eq!(manager.engine.simulation_tick().number(), before_tick);
        assert_eq!(timeline.frame_number(), 0);
        assert!(!scheduler.is_active());
        let forward = run_forward_ticks_with_session_modals(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut strict,
            Some(&mut scheduler),
        )
        .unwrap();
        assert_eq!(forward.0, 1);
        assert!(forward.1.is_empty());
        assert_eq!(timeline.replay().playback().unwrap().current_frame(), 2);
        let mut missing = SessionModalScheduler::default();
        let tick_before_failed_seek = manager.engine.simulation_tick();
        assert!(
            rewind_with_session_modals(
                &mut manager,
                &mut host,
                &assets,
                &mut timeline,
                0,
                Some(&mut missing)
            )
            .unwrap_err()
            .to_string()
            .contains("checkpoint")
        );
        assert_eq!(timeline.frame_number(), 1);
        assert_eq!(manager.engine.simulation_tick(), tick_before_failed_seek);
        assert_eq!(timeline.replay().playback().unwrap().current_frame(), 2);

        // A future captured same-ID popup must not replace the earlier batch,
        // and a newly queued future dialogue must not survive the seek.
        host.effects.extend_popup_texts([7]);
        scheduler.advance(
            &mut host.effects,
            &mut ReplayModalDismissals::default(),
            ModalDecisionSource::Recorded,
        );
        host.effects.extend_dialogues([99]);
        rewind_with_session_modals(
            &mut manager,
            &mut host,
            &assets,
            &mut timeline,
            0,
            Some(&mut scheduler),
        )
        .unwrap();
        assert_eq!(timeline.replay().playback().unwrap().current_frame(), 0);
        assert!(scheduler.is_active());
        assert!(host.effects.pending_modal_kinds().is_empty());
        let repeated = run_forward_ticks_with_session_modals(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            2,
            &mut strict,
            Some(&mut scheduler),
        )
        .unwrap();
        assert_eq!(repeated.0, 1);
        assert_eq!(repeated.1.len(), 1);
        assert!(!scheduler.is_active());
    }

    #[test]
    fn paused_replay_record_does_not_replace_or_append_a_simulation_tick() {
        let mut file = one_frame_replay_file(engine_api::SimulationFrameInput::default());
        file.header.total_frames = 2;
        file.frames.insert(
            0,
            ReplayFrame {
                timeline_before: 0,
                timeline_after: 0,
                input: engine_api::SimulationFrameInput::default()
                    .with_hourglass(false)
                    .with_post_initialize(false),
                host_controls: Vec::new(),
            },
        );
        file.frames.insert(
            1,
            ReplayFrame {
                timeline_before: 0,
                timeline_after: 1,
                input: engine_api::SimulationFrameInput::default().with_post_initialize(true),
                host_controls: Vec::new(),
            },
        );
        let player = ReplayPlayer::new(file.try_into().unwrap());
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(Some(player));
        let result = run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            2,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(result.0, 1);
        assert_eq!(timeline.frame_number(), 1);
        assert_eq!(timeline.history().buffer().next_record_frame(), 1);
        assert_eq!(timeline.replay().playback().unwrap().current_frame(), 2);
        assert!(
            timeline
                .history()
                .buffer()
                .frame_for(0)
                .unwrap()
                .run_hourglass
        );
    }

    #[test]
    fn buffered_forward_steps_reapply_paused_history_at_the_same_boundary() {
        use robin_engine::replay::state_hash;
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(None);
        let initial = manager.engine.clone();
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut Default::default(),
        )
        .unwrap();
        let paused = engine_api::SimulationFrameInput::no_hourglass().with_external_actions(vec![
            engine_api::ExternalAction::ConsoleCommand {
                command: robin_engine::console::ConsoleCommand::Goldeneye,
                selected_view_element: None,
            },
        ]);
        timeline.begin_history_frame(1, &manager.engine);
        manager
            .engine
            .advance_frame(&assets, paused.clone())
            .unwrap();
        timeline.history_mut().commit_paused(1, paused.clone());
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut Default::default(),
        )
        .unwrap();
        let expected = state_hash(&manager.engine);
        rewind_to_frame(&mut manager, &mut host, &assets, &mut timeline, 0).unwrap();
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut Default::default(),
        )
        .unwrap();
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(state_hash(&manager.engine), expected);
        assert_eq!(timeline.history().buffer().paused_inputs_for(1).len(), 1);
        // Dense replay owns the paused record separately. Seeking to frame
        // one must restore before it and admit that record exactly once.
        let mut file =
            one_frame_replay_file(timeline.history().buffer().frame_for(0).unwrap().clone());
        file.header.total_frames = 3;
        file.frames.insert(
            1,
            ReplayFrame {
                timeline_before: 1,
                timeline_after: 1,
                input: paused,
                host_controls: Vec::new(),
            },
        );
        file.frames.insert(
            2,
            ReplayFrame {
                timeline_before: 1,
                timeline_after: 2,
                input: timeline.history().buffer().frame_for(1).unwrap().clone(),
                host_controls: Vec::new(),
            },
        );
        let (_, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(Some(ReplayPlayer::new(file.try_into().unwrap())));
        manager.engine = initial;
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            3,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(state_hash(&manager.engine), expected);
        rewind_to_frame(&mut manager, &mut host, &assets, &mut timeline, 1).unwrap();
        assert_eq!(timeline.replay().playback().unwrap().current_frame(), 1);
        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            2,
            &mut Default::default(),
        )
        .unwrap();
        assert_eq!(state_hash(&manager.engine), expected);
    }

    #[test]
    fn non_replay_forward_step_keeps_live_debugger_behavior() {
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(None);
        let mut modal_policy = crate::http_server::StepModalPolicy::default();

        let (advanced, dismissed) = run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut modal_policy,
        )
        .expect("live debugger step");

        assert_eq!(advanced, 1);
        assert!(dismissed.is_empty());
        assert_eq!(timeline.frame_number(), 1);
        let input = timeline
            .history()
            .buffer()
            .frame_for(0)
            .expect("live step recorded in rewind history");
        assert!(input.run_post_initialize);
    }

    #[test]
    fn multiplayer_host_manual_steps_refresh_reconnect_state() {
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(None);
        let (net, _incoming, _outgoing, frame_cursor, initial_snapshot) =
            crate::multiplayer::NetChannels::new();
        host.transport = crate::host::HostTransport::test_session(net, PlayerId::HOST);
        let mut modal_policy = crate::http_server::StepModalPolicy::default();

        run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut modal_policy,
        )
        .expect("multiplayer host forward step");

        assert_eq!(frame_cursor.load(std::sync::atomic::Ordering::Relaxed), 1);
        {
            let snapshot = initial_snapshot.lock().expect("initial snapshot lock");
            let (frame, engine_bytes) = snapshot.as_ref().expect("forward-step snapshot");
            assert_eq!(*frame, 1);
            assert_eq!(
                engine_bytes.as_slice(),
                manager.engine.encode_native_snapshot().as_slice()
            );
        }

        rewind_to_frame(&mut manager, &mut host, &assets, &mut timeline, 0)
            .expect("multiplayer host rewind");

        assert_eq!(frame_cursor.load(std::sync::atomic::Ordering::Relaxed), 0);
        let snapshot = initial_snapshot.lock().expect("initial snapshot lock");
        let (frame, engine_bytes) = snapshot.as_ref().expect("rewind snapshot");
        assert_eq!(*frame, 0);
        assert_eq!(
            engine_bytes.as_slice(),
            manager.engine.encode_native_snapshot().as_slice()
        );
    }

    #[test]
    fn multiplayer_rejects_local_pause_and_requires_explicit_host_sync() {
        use super::super::runtime::MultiplayerAdmission;
        let (net, _incoming, _outgoing, _cursor, _snapshot) =
            crate::multiplayer::NetChannels::new();
        let mut host = Host::default();
        host.transport = crate::host::HostTransport::test_session(net, PlayerId::HOST);

        let pause_error = validate_multiplayer_step_request(
            &host,
            MultiplayerAdmission::Running,
            &crate::http_server::StepKind::SetPaused { paused: true },
        )
        .expect_err("one peer must not pause a multiplayer timeline");
        assert!(pause_error.contains("manual pause is disabled"));

        let ordinary = crate::http_server::StepKind::Forward {
            n: 1,
            modal_policy: crate::http_server::StepModalPolicy::default(),
        };
        let ordinary_error =
            validate_multiplayer_step_request(&host, MultiplayerAdmission::Running, &ordinary)
                .expect_err("ordinary multiplayer stepping must be rejected");
        assert!(ordinary_error.contains("synchronized_multiplayer=true"));

        let synchronized = crate::http_server::StepKind::Forward {
            n: 1,
            modal_policy: crate::http_server::StepModalPolicy {
                synchronized_multiplayer: true,
                ..Default::default()
            },
        };
        validate_multiplayer_step_request(&host, MultiplayerAdmission::Running, &synchronized)
            .expect("the host may explicitly synchronize automation");
        for admission in [
            MultiplayerAdmission::HostWaitingForBegin,
            MultiplayerAdmission::WaitingForStart {
                frame: 0,
                start_epoch_ms: 1,
            },
            MultiplayerAdmission::HostWaitingForResyncBegin { snapshot_frame: 4 },
        ] {
            assert!(
                validate_multiplayer_step_request(&host, admission, &synchronized)
                    .unwrap_err()
                    .contains("wait for the ready barrier")
            );
        }

        host.transport.test_local_seat(PlayerId(1));
        let client_error =
            validate_multiplayer_step_request(&host, MultiplayerAdmission::Running, &synchronized)
                .expect_err("a client must never own timeline movement");
        assert!(client_error.contains("multiplayer clients"));
    }

    #[test]
    fn http_step_without_auto_dismiss_reports_typed_modal_blocker() {
        let mut host = Host::default();
        host.effects.extend_dialogues([7]);
        let mut policy = crate::http_server::StepModalPolicy {
            auto_dismiss: false,
            dismissals: Vec::new(),
            synchronized_multiplayer: false,
        };
        let error = resolve_http_step_modals(&mut host, None, &mut policy)
            .expect_err("unanswered modal must block");
        assert_eq!(
            error.kind,
            crate::http_server::RpcErrorKind::UnavailableCapability
        );
        assert!(error.to_string().contains("blocked by modal"));
        assert!(error.to_string().contains("dialog_id"));
        assert_eq!(host.effects.dialogue_count(), 1);
    }

    #[test]
    fn http_step_accepts_matching_typed_modal_result() {
        use robin_engine::player_command::{DialogResult, ModalKind};

        let mut host = Host::default();
        host.effects.extend_dialogues([7]);
        let expected = crate::http_server::HttpModalDismissal {
            kind: ModalKind::Dialog { dialog_id: 7 },
            result: DialogResult::Aborted,
        };
        let mut policy = crate::http_server::StepModalPolicy {
            auto_dismiss: false,
            dismissals: vec![expected.clone()],
            synchronized_multiplayer: false,
        };
        let accepted = resolve_http_step_modals(&mut host, None, &mut policy)
            .expect("matching typed dismissal");
        assert_eq!(accepted, vec![expected]);
        assert!(policy.dismissals.is_empty(), "typed outcomes are one-shot");
        assert_eq!(host.effects.dialogue_count(), 0);
    }

    #[test]
    fn multiplayer_client_http_step_proposes_but_cannot_dismiss_modal() {
        use crate::multiplayer::{NetChannels, NetOutbound};
        use robin_engine::player_command::{DialogResult, ModalKind, PlayerId};

        let (net, incoming, outgoing, _cursor, _snapshot) = NetChannels::new();
        net.install_session_id(crate::multiplayer::MultiplayerSessionId([1; 32]))
            .unwrap();
        let instance = robin_engine::multiplayer::ModalInstanceId {
            session_id: crate::multiplayer::MultiplayerSessionId([1; 32]),
            opened_frame: 0,
            occurrence: 1,
        };
        net.set_modal_player_count(2);
        incoming
            .send(crate::multiplayer::NetEvent::ModalProgress(
                robin_engine::multiplayer::ModalProgress {
                    instance,
                    kind: ModalKind::Dialog { dialog_id: 7 },
                    accepted: [false; robin_engine::coop::MAX_PLAYERS],
                    player_names: vec!["Host".into(), "Client".into()],
                },
            ))
            .unwrap();
        let announced = net.take_ready_story_announcements(0).unwrap();
        let mut host = Host::default();
        host.transport = crate::host::HostTransport::test_session(net, PlayerId(1));
        host.effects.bind_remote_modal_session();
        host.effects.modals.extend(announced);
        let expected = crate::http_server::HttpModalDismissal {
            kind: ModalKind::Dialog { dialog_id: 7 },
            result: DialogResult::Completed,
        };
        let mut policy = crate::http_server::StepModalPolicy::default();

        let error = resolve_http_step_modals(&mut host, None, &mut policy)
            .expect_err("client HTTP endpoint is not modal authority");

        assert_eq!(
            error.kind,
            crate::http_server::RpcErrorKind::UnavailableCapability
        );
        assert!(
            error
                .to_string()
                .contains("host-authoritative multiplayer modal")
        );
        assert_eq!(host.effects.dialogue_count(), 1);
        assert!(matches!(
            outgoing.try_recv().expect("advisory proposal"),
            NetOutbound::ModalProposal(robin_engine::multiplayer::ModalProposal { instance: actual, kind, result, .. })
                if actual == instance && kind == expected.kind && result == expected.result
        ));
    }

    #[test]
    fn multiplayer_host_http_step_broadcasts_modal_decision_before_dismissal() {
        use crate::multiplayer::{NetChannels, NetOutbound};
        use robin_engine::player_command::{DialogResult, ModalKind, PlayerId};

        let (net, _incoming, outgoing, _cursor, _snapshot) = NetChannels::new();
        net.install_session_id(crate::multiplayer::MultiplayerSessionId([2; 32]))
            .unwrap();
        let mut host = Host::default();
        host.effects
            .bind_modal_session(net.modal_effect_admission());
        host.transport = crate::host::HostTransport::test_session(net, PlayerId::HOST);
        host.effects.extend_popup_texts([9]);
        let expected = crate::http_server::HttpModalDismissal {
            kind: ModalKind::PopupText { text_id: 9 },
            result: DialogResult::Completed,
        };
        let mut policy = crate::http_server::StepModalPolicy::default();

        let accepted = resolve_http_step_modals(&mut host, None, &mut policy)
            .expect("host HTTP endpoint has modal authority");

        assert_eq!(accepted, vec![expected.clone()]);
        assert_eq!(host.effects.popup_text_count(), 0);
        assert!(matches!(
            outgoing.try_recv().expect("authoritative decision"),
            NetOutbound::ModalDecision(robin_engine::multiplayer::ModalDecision { kind, result, .. })
                if kind == expected.kind && result == expected.result
        ));
    }

    #[test]
    fn http_step_rejects_a_result_invalid_for_the_modal_kind() {
        use robin_engine::player_command::{DialogResult, ModalKind};

        let mut host = Host::default();
        host.effects.extend_popup_texts([9]);
        let mut policy = crate::http_server::StepModalPolicy {
            auto_dismiss: false,
            dismissals: vec![crate::http_server::HttpModalDismissal {
                kind: ModalKind::PopupText { text_id: 9 },
                result: DialogResult::Restart,
            }],
            synchronized_multiplayer: false,
        };
        let error = resolve_http_step_modals(&mut host, None, &mut policy)
            .expect_err("single-button popup cannot restart a mission");
        assert_eq!(error.kind, crate::http_server::RpcErrorKind::InvalidRequest);
        assert!(error.to_string().contains("cannot accept result"));
        assert_eq!(host.effects.popup_text_count(), 1);
    }

    #[test]
    fn empty_history_is_an_unavailable_rpc_capability_without_mutation() {
        let (assets, mut manager, mut host, _dev, _game, mut timeline) = stepping_fixture(None);
        let before = manager.engine.encode_native_snapshot();
        let error = rewind_to_frame(&mut manager, &mut host, &assets, &mut timeline, 0)
            .expect_err("no history has been retained");
        assert_eq!(
            error.kind,
            crate::http_server::RpcErrorKind::UnavailableCapability
        );
        assert_eq!(error.to_string(), "rewind buffer empty");
        assert_eq!(timeline.frame_number(), 0);
        assert_eq!(manager.engine.encode_native_snapshot(), before);
    }

    #[test]
    fn replay_eof_refuses_to_fabricate_another_step() {
        let recorded_input = engine_api::SimulationFrameInput::default();
        let player = one_frame_replay(recorded_input);
        let (assets, mut manager, mut host, mut dev, mut game, mut timeline) =
            stepping_fixture(Some(player));
        let mut modal_policy = crate::http_server::StepModalPolicy::default();

        let (advanced, _) = run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut modal_policy,
        )
        .expect("recorded replay step");
        assert_eq!(advanced, 1);
        assert!(
            !timeline
                .history()
                .buffer()
                .frame_for(0)
                .expect("recorded replay input")
                .run_post_initialize,
            "the recorded input must remain authoritative"
        );

        let error = run_forward_ticks_with_session_modals(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut modal_policy,
            None,
        )
        .expect_err("replay EOF must refuse a synthetic live frame");

        assert_eq!(
            error.kind,
            crate::http_server::RpcErrorKind::UnavailableCapability
        );
        assert_eq!(
            error.to_string(),
            "cannot step replay at timeline frame 1: replay is finished at ordinal 1 of 1"
        );
        assert_eq!(timeline.frame_number(), 1);
        assert_eq!(timeline.history().buffer().next_record_frame(), 1);
        assert!(timeline.history().buffer().frame_for(1).is_none());
        let player = timeline.replay().playback().expect("active replay remains");
        assert!(player.is_finished());
        assert_eq!(player.current_frame(), 1);
    }

    #[test]
    fn forward_scrub_reuses_recorded_span_without_appending_an_old_checkpoint() {
        let mut assets = engine_api::LevelAssets::new();
        let engine = engine_api::Engine::new_for_test_with_level_size(
            1024.0,
            768.0,
            Campaign::default(),
            &mut assets,
            4096.0,
            4096.0,
        )
        .expect("fixture engine");
        let mut rewind_buffer = RewindBuffer::new();

        // Model the state that triggered the timeline scrub crash: command
        // history through frame 425, followed by a seek back to frame 250.
        // The engine need not advance here because this test exercises the
        // history ownership contract, not deterministic replay itself.
        for frame in 0..=425 {
            rewind_buffer.begin_frame(frame, &engine);
            rewind_buffer.end_frame_input(robin_engine::engine::SimulationFrameInput::default());
        }
        assert_eq!(rewind_buffer.next_record_frame(), 426);

        let mut manager = engine_manager_api::EngineManager::new(engine);
        let mut host = Host::default();
        let mut dev = engine_api::DevState::default();
        let mut game = Game::default();
        let mut timeline = super::super::runtime::TimelineRuntime::new(
            super::super::replay_init::ReplayAndRollback {
                recording_control: std::sync::Arc::<crate::replay_service::ReplayService>::default(
                )
                .recording(),
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer,
                start_paused: false,
            },
            super::super::runtime::FrameContract::Graphical,
            false,
            true,
        );
        timeline.adopt_frame(super::super::runtime::TimelineFrame::from_wire(250));
        let mut modal_policy = crate::http_server::StepModalPolicy::default();

        let (advanced, _) = run_forward_ticks(
            step_world!(manager, host, assets, dev, game),
            &mut timeline,
            1,
            &mut modal_policy,
        )
        .expect("forward scrub should reuse frame 250");

        assert_eq!(advanced, 1);
        assert_eq!(timeline.frame_number(), 251);
        assert_eq!(timeline.history().buffer().next_record_frame(), 426);
    }
}

//! Final network correction, replay/rewind admission, and pointer commands.

use super::*;
use crate::game_session::interactive::{MissionInput, MissionUi};
use crate::game_session::runtime::{FrameContractStage, TimelineRuntime};

/// Drain packets which arrived while the frame was processing local input.
/// This is the final network mutation boundary before state hashing and tick.
fn drain_pre_tick_network(
    runtime: &mut crate::game_session::runtime::TimelineRuntime,
    host: &mut Host,
    manager: &mut robin_engine::engine_manager::EngineManager,
    assets: &mut std::sync::Arc<robin_engine::engine::LevelAssets>,
    frame: &mut MissionFrame,
    mp_clock_pause: &mut bool,
    rewind_active: bool,
) -> Result<(), MissionError> {
    if host.transport.net().is_none() || rewind_active {
        return Ok(());
    }

    runtime
        .lifecycle_mut()
        .trace(FrameContractStage::SecondNetworkDrain);
    let drain = drain_mission_network(runtime, host, manager, assets, false, current_epoch_ms())?;
    if drain.rewrote_sim_state {
        frame.refresh_live_sound_boundary(&manager.engine, assets, host.audio.resolves_live_sound);
        // Every correction invalidates the open history capture. Snapshot
        // admission can also move its boundary forward or backward.
        runtime.reopen_after_pre_tick_network_correction(
            frame,
            &manager.engine,
            drain.adopted_frame,
        );
    }
    *mp_clock_pause |= drain.pause_simulation;
    if drain.adopted_frame.is_some() {
        // Inputs collected for the old cursor are either already represented
        // by the snapshot or still queued for their original future frame.
        discard_abandoned_frame_inputs(frame);
    }
    frame.stage_commands().commands.extend(drain.inputs);
    frame.order_multiplayer_commands();
    if host.transport.local_seat() == engine_player_command::PlayerId::HOST
        && host.transport.reconnecting()
    {
        discard_abandoned_frame_inputs(frame);
    }
    Ok(())
}

fn discard_abandoned_frame_inputs(frame: &mut MissionFrame) {
    if !frame.commands().is_empty() {
        tracing::warn!(
            count = frame.commands().len(),
            "multiplayer: discarded accumulated inputs from the replaced frame"
        );
        frame.discard_commands();
    }
}

/// Publish or verify the periodic multiplayer state hash after the second
/// network drain has made this frame's command set final. Returns true only
/// when this call starts recovery, invalidating this frame's staged commands.
pub(in crate::game_session) fn process_pre_tick_state_hash(
    runtime: &mut crate::game_session::runtime::TimelineRuntime,
    host: &mut Host,
    manager: &robin_engine::engine_manager::EngineManager,
) -> Result<bool, MissionError> {
    process_pre_tick_state_hash_with_reporter(runtime, host, manager, |description| {
        #[cfg(not(target_arch = "wasm32"))]
        crate::bug_report::report_multiplayer_desync(description);
        // Browser diagnostics observe the warning emitted before this callback.
        #[cfg(target_arch = "wasm32")]
        let _ = description;
    })
}

fn process_pre_tick_state_hash_with_reporter(
    runtime: &mut TimelineRuntime,
    host: &mut Host,
    manager: &robin_engine::engine_manager::EngineManager,
    mut report: impl FnMut(&str),
) -> Result<bool, MissionError> {
    if host.transport.net().is_none()
        || host.transport.reconnecting()
        || host.transport.has_snapshot_transition()
    {
        return Ok(false);
    }
    let local_is_host = host.transport.local_seat() == engine_player_command::PlayerId::HOST;
    let hash_boundary = runtime
        .frame_number()
        .is_multiple_of(crate::multiplayer::STATE_HASH_INTERVAL);
    if local_is_host {
        let current_frame = runtime.frame_number();
        runtime
            .multiplayer_mut()
            .timing_mut()
            .sample_hash(current_frame, || {
                let mp_hash_start = web_time::Instant::now();
                let live_hash_start = web_time::Instant::now();
                let local_hash = robin_engine::replay::state_hash(&manager.engine);
                let live_hash_us = live_hash_start.elapsed().as_micros();
                tracing::debug!(
                    "multiplayer checkpoint role=host frame={current_frame} hash={local_hash:016x} {}",
                    robin_engine::replay::state_hash_domains(&manager.engine)
                );
                tracing::debug!(
                    frame = current_frame,
                    total_us = mp_hash_start.elapsed().as_micros(),
                    live_hash_us,
                    "multiplayer hash frame timing"
                );
                local_hash
            });
        return Ok(false);
    }
    if hash_boundary && !runtime.network().has_local_hash(runtime.frame_number()) {
        let frame = runtime.frame_number();
        let hash = robin_engine::replay::state_hash(&manager.engine);
        let domains = robin_engine::replay::state_hash_domains(&manager.engine);
        tracing::debug!(
            "multiplayer checkpoint role=client frame={frame} hash={hash:016x} {domains}"
        );
        runtime
            .network_mut()
            .remember_checkpoint(frame, hash, domains);
    }
    // Network ingress (including rollback) precedes this boundary. Compare
    // delayed host hashes against their exact retained pre-tick frame, never
    // against the newer live engine merely because it is available.
    let current = runtime.current_frame();
    for (frame, host_hash, local_hash) in runtime.network_mut().take_due_comparisons(current) {
        let Some(local_hash) = local_hash else {
            tracing::warn!(
                frame,
                local_frame = runtime.frame_number(),
                "multiplayer hash comparison missed: historical state expired or was invalidated by rollback"
            );
            continue;
        };
        if local_hash != host_hash {
            let last_rollback = runtime.multiplayer().last_rollback();
            let last_rollback_path = last_rollback.map_or("none", |r| r.path);
            let last_rollback_earliest = last_rollback.map_or(0, |r| r.earliest_frame);
            let last_rollback_target = last_rollback.map_or(0, |r| r.target_frame);
            let last_rollback_replayed = last_rollback.map_or(0, |r| r.replayed_frames);
            let last_rollback_total_us = last_rollback.map_or(0, |r| r.total.as_micros());
            let description = format!(
                "multiplayer DESYNC: frame={frame} local={local_hash:016x} host={host_hash:016x} \
                 local_seat={:?} local_frame={} host_schedule_frame={:?} pending_input_frames={} \
                 last_rollback_path={last_rollback_path} last_rollback_earliest={last_rollback_earliest} \
                 last_rollback_target={last_rollback_target} last_rollback_replayed={last_rollback_replayed} \
                 last_rollback_total_us={last_rollback_total_us} {}",
                host.transport.local_seat(),
                runtime.frame_number(),
                runtime.multiplayer().timing().schedule_frame(),
                runtime.network().pending_frame_count(),
                runtime.network().mismatch_evidence(frame),
            );
            tracing::warn!(
                frame,
                local = format!("{local_hash:016x}"),
                host = format!("{host_hash:016x}"),
                host_schedule_frame = runtime.multiplayer().timing().schedule_frame(),
                pending_input_frames = runtime.network().pending_frame_count(),
                last_rollback_path,
                last_rollback_earliest,
                last_rollback_target,
                last_rollback_replayed,
                last_rollback_total_us,
                "{description}"
            );
            report(&description);
            crate::game_session::multiplayer::reconnect_desynced_client(
                host,
                runtime,
                description,
            )?;
            // Remaining comparisons describe the prediction we just abandoned.
            return Ok(true);
        } else {
            tracing::debug!(frame, "multiplayer hash OK");
        }
    }
    Ok(false)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct PreTickPauseSources {
    pause_menu: bool,
    manual: bool,
    multiplayer_clock: bool,
    modal: bool,
}

fn pre_tick_is_paused(sources: PreTickPauseSources, replaying: bool) -> bool {
    // A replay carries its own simulation-body gate, including modal pauses.
    // Local presentation must not suppress a recorded simulation transaction.
    replay_cursor_is_paused(sources) || (!replaying && sources.modal)
}

fn local_pause_stops_timeline(menu_open: bool, multiplayer: bool) -> bool {
    menu_open && !multiplayer
}

/// A modal freezes the authoritative timeline but not the dense replay host
/// record cursor. Recording emits stationary records while the modal remains
/// open, including the later record carrying its dismissal. Explicit user or
/// network pauses still freeze playback entirely.
fn replay_cursor_is_paused(sources: PreTickPauseSources) -> bool {
    sources.pause_menu || sources.manual || sources.multiplayer_clock
}

/// Rewind and pause facts admitted for this frame before timeline work.
#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct PreTickPauseState {
    rewind_active: bool,
    paused: bool,
    /// Whether the replay cursor stays put (see `replay_cursor_is_paused`).
    replay_cursor_paused: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct PreTickTimelineOutput {
    paused: bool,
    consumed_buffered: bool,
}

/// Admit replay commands and reconcile rewind history after all live/network
/// commands for the frame are known.
fn prepare_pre_tick_timeline(
    runtime: &mut crate::game_session::runtime::TimelineRuntime,
    host: &mut Host,
    game: &mut crate::game::Game,
    manager: &mut robin_engine::engine_manager::EngineManager,
    assets: &robin_engine::engine::LevelAssets,
    frame: &mut MissionFrame,
    manual_pause: &mut bool,
    pause: PreTickPauseState,
) -> Result<PreTickTimelineOutput, MissionError> {
    let PreTickPauseState {
        rewind_active,
        mut paused,
        replay_cursor_paused,
    } = pause;
    if runtime.replay().playback().is_some() && !replay_cursor_paused {
        // Recorded save markers pin the boundary state and load-back
        // records swap a pinned state in, before this frame's commands.
        runtime.apply_playback_timeline_events(host, game, manager, assets)?;
    }
    if let Some(player) = runtime.replay().playback()
        && !replay_cursor_paused
    {
        if player.is_finished() {
            if !runtime.replay().finished_logged {
                tracing::info!("Replay finished after {} frames", player.current_frame());
                runtime.replay_mut().finished_logged = true;
            }
            *manual_pause = true;
            paused = true;
        } else {
            runtime.replay_mut().finished_logged = false;
            runtime.inject_replay_input(frame);
            frame.assert_replay_timeline_before(runtime.current_frame());
        }
    }

    if runtime.replay().playback().is_some() && !frame.has_recorded_input() {
        frame.host_controls_only();
    }

    let mut consumed_buffered = false;
    let current_frame = runtime.frame_number();
    if !rewind_active && !paused && current_frame < runtime.history().buffer().next_record_frame() {
        let Some(recorded) = runtime.history().buffer().frame_for(current_frame).cloned() else {
            return Err(MissionError::frame(format!(
                "cannot replay frame {}: rewind command history starts at frame {}",
                current_frame,
                runtime.history().buffer().oldest_cmd_frame()
            )));
        };
        if frame.has_recorded_input() && frame.external_actions().is_empty() {
            // The dense replay stream already admits paused inputs separately.
            consumed_buffered = true;
            tracing::trace!("Replay reused rewind-buffer frame {}", current_frame);
        } else if frame.commands().is_empty() && frame.external_actions().is_empty() {
            runtime.replay_buffered_paused_inputs(&mut manager.engine, assets, current_frame);
            frame.adopt_authoritative_input(recorded);
            consumed_buffered = true;
            tracing::trace!("Auto-replay -> frame {}", current_frame);
        } else {
            tracing::trace!(
                "Auto-replay interrupted by live input; truncating buffer at {}",
                current_frame
            );
            runtime.branch_history_at(current_frame);
        }
    }
    Ok(PreTickTimelineOutput {
        paused,
        consumed_buffered,
    })
}

/// Emit pointer-derived simulation commands only after replay/rewind/pause
/// admission is final, so they enter the same deterministic frame log.
fn dispatch_pre_tick_pointer_commands(
    runtime: &crate::game_session::runtime::TimelineRuntime,
    host: &mut Host,
    manager: &mut robin_engine::engine_manager::EngineManager,
    assets: &robin_engine::engine::LevelAssets,
    input: &MissionInput,
    frame: &mut MissionFrame,
    rewind_active: bool,
    paused: bool,
) {
    if runtime.replay().playback().is_some()
        || rewind_active
        || paused
        || (host.frontend.local_player_count > 0 && !host.frontend.local_keyboard_player)
    {
        return;
    }
    let Some(mouse_map) = input.camera_hit.unwrap_or_else(|| {
        host.frontend
            .viewport
            .screen_to_map(input.threaded.position())
    }) else {
        return;
    };

    if manager.engine.view_locked()
        && let Some(id) = manager.engine.find_focusable_npc_for_seat(
            host.transport.local_seat(),
            assets,
            mouse_map,
            engine_element::Focus::View,
        )
    {
        set_local_follow_target(host, &manager.engine, Some(id));
    }

    let bow_armed = manager
        .engine
        .selected_action_for_seat(host.transport.local_seat())
        == engine_profiles::Action::Bow;
    if host.frontend.trajectory_preview().hover_ticks() != 0 || bow_armed {
        let cmd = PlayerCommand::PerformOrientation { mouse_map };
        dispatch_local_command(&host.transport, &mut frame.stage_commands(), &cmd);
    }
}

/// The final deterministic boundary can observe input/UI pause state but
/// cannot consume events, render, play audio, or enqueue save operations.
pub(super) fn finalize_pre_tick(
    phase: MissionPreTickPhase<'_>,
    runtime: &mut TimelineRuntime,
    manual_pause: &mut bool,
    leaderboard: &mut Option<crate::game_session::leaderboard_runtime::MissionLeaderboardRuntime>,
    input: &MissionInput,
    ui: &MissionUi,
    saves: SavesPrepared,
) -> Result<FramePreparation, MissionError> {
    let PreparationPhaseState {
        mut frame,
        mut mp_clock_pause,
        pause_closed_this_frame: _,
        rewind_active,
        shift_held,
        step_forward_pressed,
        step_back_pressed,
        modal_rendered_this_frame,
    } = saves.0;
    let MissionPreTickPhase {
        host,
        game,
        manager,
        assets,
    } = phase;
    // ── Replay: inject recorded commands + desync check ──
    // `ModalDismiss` commands are split out of the recorded stream
    // here and handed to the modal drain step further down, so the
    // interactive dialog / popup event loops are skipped during
    // playback. All other commands are sim-affecting and applied
    // immediately.
    // Freeze every sim-advancing step (replay playback, engine
    // tick, rewind-buffer commit, sim-frame increment) whenever the
    // user has asked to pause.  Under `--replay`, this means the
    // player's cursor on the recorded command stream stops too —
    // otherwise `--start-paused --replay` would still race through
    // the replay even though the tick was suppressed.
    let modal_pause = ui
        .active_modal
        .as_ref()
        .is_some_and(|modal| modal.pauses_simulation(host.transport.net().is_some()))
        || ui.terminal_pauses_timeline(host.transport.net().is_some())
        || (ui.sherwood_campaign_flow.is_some() && host.transport.net().is_none())
        || ui
            .lost_sherwood_gate
            .blocks_mission(game.is_sherwood, &manager.engine);

    // Drain once more at the last deterministic pre-tick boundary.
    // Packets can arrive after the top-of-loop drain while this
    // frame handles UI, local input, and modal work.  Applying due
    // inputs here keeps them on the same `sim_frame` without
    // mutating sim state at arbitrary points in the frame.
    drain_pre_tick_network(
        runtime,
        host,
        manager,
        assets,
        &mut frame,
        &mut mp_clock_pause,
        rewind_active,
    )?;

    // ── Multiplayer: state hash broadcast / verify ──
    // Sample after the final deterministic pre-tick network drain.
    // Inputs can arrive between the top-of-loop drain and this
    // boundary; hashing earlier can compare two machines that will
    // tick the same commands but sampled before/after a current-frame
    // input that just arrived.
    let recovery_started = process_pre_tick_state_hash(runtime, host, manager)?;
    mp_clock_pause |= host.transport.reconnecting();
    if recovery_started {
        discard_abandoned_frame_inputs(&mut frame);
    }

    let pause_sources = PreTickPauseSources {
        // A local menu cannot stop an authoritative multiplayer clock.
        // It still owns local input and presentation, but peers and the
        // local simulation continue underneath it.
        pause_menu: local_pause_stops_timeline(
            ui.pause_menu.is_some() || ui.active_ui_task.is_some(),
            host.transport.net().is_some(),
        ),
        manual: *manual_pause,
        multiplayer_clock: mp_clock_pause,
        modal: modal_pause,
    };
    let paused = pre_tick_is_paused(pause_sources, runtime.replay().playback().is_some());
    let replay_cursor_paused = replay_cursor_is_paused(pause_sources);
    let PreTickTimelineOutput {
        paused,
        consumed_buffered,
    } = prepare_pre_tick_timeline(
        runtime,
        host,
        game,
        manager,
        assets.as_ref(),
        &mut frame,
        manual_pause,
        PreTickPauseState {
            rewind_active,
            paused,
            replay_cursor_paused,
        },
    )?;

    if runtime.lifecycle_mut().take_state_restored()
        && let Some(leaderboard) = leaderboard.as_mut()
    {
        leaderboard.after_state_restore(manager.engine.campaign());
    }

    dispatch_pre_tick_pointer_commands(
        runtime,
        host,
        manager,
        assets.as_ref(),
        input,
        &mut frame,
        rewind_active,
        paused,
    );

    if paused || rewind_active {
        runtime
            .lifecycle_mut()
            .trace(FrameContractStage::PausedOrRewind);
    }
    runtime
        .lifecycle_mut()
        .trace(FrameContractStage::PreTickCommands);
    Ok(FramePreparation::Ready(PreparedFrame {
        frame,
        rewind_active,
        paused,
        consumed_buffered,
        shift_held,
        modal_rendered: modal_rendered_this_frame,
        step_forward_pressed,
        step_back_pressed,
    }))
}
#[cfg(test)]
mod tests {
    #[test]
    fn second_drain_snapshot_rebinds_forward_and_backward_frame_boundaries() {
        use super::*;
        use crate::game_session::replay_init::ReplayAndRollback;
        use crate::game_session::runtime::{FrameContract, TimelineFrame};
        use crate::multiplayer::{NetChannels, NetEvent};
        use crate::rewind::RewindBuffer;
        use robin_engine::engine::{LevelAssets, SimulationFrameInput};
        use robin_engine::engine_manager::EngineManager;
        use robin_engine::player_command::{PlayerCommand, PlayerId, PlayerInput};
        use std::sync::Arc;

        for target in [30, 32] {
            let mut assets = LevelAssets::new();
            let mut manager = EngineManager::new(
                Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap(),
            );
            let mut assets = Arc::new(assets);
            let service = Arc::<crate::replay_service::ReplayService>::default();
            let recorder = robin_engine::replay::ReplayRecorder::with_writer(
                Box::new(service.recording().begin_recording()),
                "boundary".into(),
                robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                    "boundary", "boundary", "boundary",
                )
                .unwrap(),
                0,
                Default::default(),
                manager.engine.campaign(),
            )
            .unwrap();
            let mut timeline = TimelineRuntime::new(
                ReplayAndRollback {
                    recording_control: service.recording(),
                    recorder: Some(recorder.into()),
                    player: None,
                    rollback_checker: None,
                    rewind_buffer: RewindBuffer::new(),
                    start_paused: false,
                },
                FrameContract::Graphical,
                false,
                true,
            );
            timeline.adopt_frame(TimelineFrame::from_wire(31));
            let (channels, incoming, _outgoing, _, _) = NetChannels::new();
            let mut host = Host::scratch(640.0, 480.0);
            host.transport = crate::host::HostTransport::test_session(channels, PlayerId(1));
            host.transport.await_authoritative_snapshot();
            let mut frame = MissionFrame::new(17);
            timeline.open_frame(&mut frame, &manager.engine);
            frame.stage_commands().commands.push(PlayerInput::host(
                PlayerCommand::SetAmountOfSpeaking { amount: 9 },
            ));
            let due = PlayerInput::host(PlayerCommand::SetUnbindingEnabled { enabled: false });
            incoming.send(NetEvent::Disconnected).unwrap();
            incoming
                .send(NetEvent::InitialSnapshot {
                    frame: target,
                    engine_bytes: manager.engine.encode_native_snapshot(),
                })
                .unwrap();
            incoming
                .send(NetEvent::Input {
                    server_frame: target,
                    origin_frame: target,
                    target_frame: target,
                    input: due.clone(),
                })
                .unwrap();
            let mut paused = false;
            drain_pre_tick_network(
                &mut timeline,
                &mut host,
                &mut manager,
                &mut assets,
                &mut frame,
                &mut paused,
                false,
            )
            .unwrap();
            assert!(paused);
            assert_eq!(timeline.frame_number(), target);
            let recorded = service.exports().snapshot().unwrap().parse_sync().unwrap();
            assert_eq!(recorded.frame_count(), 1);
            let correction = recorded
                .load_back_for_frame(0)
                .unwrap()
                .snapshot
                .as_ref()
                .unwrap();
            assert_eq!(correction.timeline_frame, target);
            assert_eq!(
                correction.kind,
                robin_engine::replay::ReplaySnapshotKind::NetworkEngine
            );
            let decoded = Engine::decode_native_snapshot(&correction.payload).unwrap();
            assert_eq!(
                robin_engine::replay::state_hash(&decoded),
                robin_engine::replay::state_hash(&manager.engine)
            );

            assert_eq!(
                serde_json::to_value(frame.commands()).unwrap(),
                serde_json::to_value([due]).unwrap(),
                "only inputs for the adopted frame may be applied"
            );
            frame.adopt_authoritative_input(
                SimulationFrameInput::no_hourglass().with_post_initialize(true),
            );
            frame.commit_timeline_after(timeline.current_frame());
            let transition = frame.timeline_transition();
            assert_eq!(
                transition.before.number(),
                target,
                "the open frame must follow the adopted snapshot"
            );
            assert_eq!(transition.after.number(), target);
            timeline.commit_paused_history(&frame);
            // Paused inputs become queryable when the next running frame
            // publishes the pending history capture.
            timeline
                .history_mut()
                .append_fixture(SimulationFrameInput::default());
            assert_eq!(
                timeline.history().buffer().paused_inputs_for(target).len(),
                1
            );
            assert!(timeline.history().buffer().paused_inputs_for(31).is_empty());
        }
    }

    #[test]
    fn multiplayer_hash_mismatch_reports_once_and_recovers_from_host_snapshot() {
        use super::*;
        use crate::game_session::replay_init::ReplayAndRollback;
        use crate::game_session::runtime::{FrameContract, TimelineFrame};
        use crate::multiplayer::{NetChannels, NetEvent, NetOutbound};
        use crate::rewind::RewindBuffer;
        use robin_engine::engine::SimulationFrameInput;
        use robin_engine::engine_manager::EngineManager;
        use robin_engine::player_command::{PlayerCommand, PlayerId, PlayerInput};
        use robin_engine::replay::state_hash;
        use std::sync::Arc;

        let (engine, assets) = robin_engine::test_support::seeded_engine(17);
        let mut authoritative = engine.clone();
        authoritative
            .advance_frame(
                &assets,
                SimulationFrameInput::from_player_inputs(vec![PlayerInput::host(
                    PlayerCommand::SetLockAlt(true),
                )])
                .with_hourglass(false),
            )
            .unwrap();
        let mut manager = EngineManager::new(engine);
        let mut assets = Arc::new(assets);
        let mut timeline = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: Arc::<crate::replay_service::ReplayService>::default()
                    .recording(),
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Graphical,
            false,
            true,
        );
        timeline.adopt_frame(TimelineFrame::from_wire(25));
        let (channels, incoming, outgoing, _, _) = NetChannels::new();
        let mut host = Host::scratch(800.0, 600.0);
        host.transport = crate::host::HostTransport::test_session(channels, PlayerId(2));
        let hash = state_hash(&manager.engine);

        // Equal hashes and an expired historical sample must not reconnect.
        let domains = robin_engine::replay::state_hash_domains(&manager.engine);
        assert_ne!(
            domains,
            robin_engine::replay::state_hash_domains(&authoritative)
        );
        timeline.network_mut().remember_local_hash(0, hash);
        timeline.network_mut().admit_remote_hash(0, hash);
        timeline.network_mut().admit_remote_hash(25, hash);
        timeline.network_mut().admit_remote_hash(24, 1);
        process_pre_tick_state_hash_with_reporter(&mut timeline, &mut host, &manager, |_| {
            panic!("matching or unavailable hashes are not a desync")
        })
        .unwrap();
        assert!(!host.transport.reconnecting());
        assert!(outgoing.try_recv().is_err());

        // The packet describes the previous sample, not the live state.
        timeline.adopt_frame(TimelineFrame::from_wire(26));
        manager.engine = authoritative.clone();
        timeline.network_mut().queue_input(
            TimelineFrame::from_wire(30),
            PlayerInput::new(PlayerId(2), PlayerCommand::SetLockAlt(true)),
        );
        timeline
            .network_mut()
            .admit_remote_hash(25, state_hash(&authoritative));
        let mut reports = Vec::new();
        let recovery_started = process_pre_tick_state_hash_with_reporter(
            &mut timeline,
            &mut host,
            &manager,
            |report| {
                assert!(
                    outgoing.try_recv().is_err(),
                    "report is requested before reconnect"
                );
                reports.push(report.to_owned());
            },
        )
        .unwrap();
        assert!(
            recovery_started,
            "only a new recovery discards staged commands"
        );
        assert_eq!(reports.len(), 1);
        assert!(reports[0].contains("frame=25"));
        assert!(reports[0].contains("last_matching_frame=0"));
        assert!(reports[0].contains(&domains));
        assert!(matches!(
            outgoing.try_recv().unwrap(),
            NetOutbound::ReconnectForSnapshot {
                player_id: PlayerId(2),
                ..
            }
        ));
        assert!(host.transport.reconnecting());
        assert_eq!(timeline.network().pending_frame_count(), 0);
        assert!(
            timeline
                .multiplayer_mut()
                .admission_paused(current_epoch_ms())
        );
        host.transport
            .net()
            .unwrap()
            .send_input(PlayerCommand::SetLockAlt(true))
            .unwrap();
        assert!(
            outgoing.try_recv().is_err(),
            "local input is held immediately"
        );

        timeline.network_mut().admit_remote_hash(25, 1);
        let recovery_started =
            process_pre_tick_state_hash_with_reporter(&mut timeline, &mut host, &manager, |_| {
                panic!("already recovering")
            })
            .unwrap();
        assert!(
            !recovery_started,
            "a pending recovery must not discard replacement inputs"
        );
        assert!(outgoing.try_recv().is_err(), "one reconnect per recovery");

        incoming.send(NetEvent::Disconnected).unwrap();
        incoming
            .send(NetEvent::InitialSnapshot {
                frame: 24,
                engine_bytes: authoritative.encode_native_snapshot(),
            })
            .unwrap();
        let drain = drain_mission_network(
            &mut timeline,
            &mut host,
            &mut manager,
            &mut assets,
            true,
            current_epoch_ms(),
        )
        .unwrap();
        assert!(
            drain.pause_simulation,
            "snapshot alone does not release the readiness barrier"
        );
        assert_eq!(state_hash(&manager.engine), state_hash(&authoritative));
        assert_eq!(timeline.frame_number(), 24);
        assert!(matches!(
            outgoing.try_recv().unwrap(),
            NetOutbound::ReadyToSim { frame: 24 }
        ));
        incoming
            .send(NetEvent::BeginSim {
                frame: 24,
                start_epoch_ms: 0,
            })
            .unwrap();
        let drain = drain_mission_network(
            &mut timeline,
            &mut host,
            &mut manager,
            &mut assets,
            true,
            current_epoch_ms(),
        )
        .unwrap();
        assert!(!drain.pause_simulation);
        assert!(!host.transport.reconnecting());
        host.transport
            .net()
            .unwrap()
            .send_input(PlayerCommand::SetLockAlt(true))
            .unwrap();
        assert!(matches!(
            outgoing.try_recv().unwrap(),
            NetOutbound::Input { .. }
        ));

        // A second incident after completed recovery is recoverable too.
        timeline
            .network_mut()
            .remember_local_hash(24, state_hash(&manager.engine));
        timeline.network_mut().admit_remote_hash(24, 1);
        process_pre_tick_state_hash_with_reporter(&mut timeline, &mut host, &manager, |report| {
            reports.push(report.to_owned())
        })
        .unwrap();
        assert_eq!(reports.len(), 2);
        assert!(matches!(
            outgoing.try_recv().unwrap(),
            NetOutbound::ReconnectForSnapshot { .. }
        ));

        host.transport.begin_simulation();
        timeline
            .network_mut()
            .remember_local_hash(24, state_hash(&manager.engine));
        timeline.network_mut().admit_remote_hash(24, 1);
        drop(outgoing);
        let error =
            process_pre_tick_state_hash_with_reporter(&mut timeline, &mut host, &manager, |_| {})
                .unwrap_err();
        assert!(
            error
                .to_string()
                .contains("failed to request desync snapshot recovery")
        );

        host.transport.test_local_seat(PlayerId::HOST);
        timeline.network_mut().admit_remote_hash(24, 1);
        process_pre_tick_state_hash_with_reporter(&mut timeline, &mut host, &manager, |_| {
            panic!("host does not compare against client hashes")
        })
        .unwrap();
        assert!(!host.transport.reconnecting());
    }

    #[test]
    fn multiplayer_split_drains_preserve_canonical_order() {
        use super::*;
        use crate::game_session::replay_init::ReplayAndRollback;
        use crate::game_session::runtime::FrameContract;
        use crate::multiplayer::{NetChannels, NetEvent};
        use crate::rewind::RewindBuffer;
        use robin_engine::engine::SimulationFrameInput;
        use robin_engine::engine_manager::EngineManager;
        use robin_engine::player_command::{PlayerCommand, PlayerId, PlayerInput};
        use std::sync::Arc;

        for players in 2..=robin_engine::coop::MAX_PLAYERS as u8 {
            let commands: Vec<_> = (0..players)
                .flat_map(|seat| {
                    [false, true].map(|value| {
                        PlayerInput::new(PlayerId(seat), PlayerCommand::SetLockAlt(value))
                    })
                })
                .collect();
            // Each subset can arrive in the first drain; the complement is
            // received in the final drain of the same frame.
            for first_mask in 0..(1 << commands.len()) {
                // Reliable streams can split a seat's pair across drains, but
                // cannot deliver its second command before its first.
                if (0..players).any(|seat| (first_mask >> (2 * seat)) & 3 == 2) {
                    continue;
                }
                let (engine, assets) = robin_engine::test_support::seeded_engine(17);
                let mut expected = engine.clone();
                expected
                    .advance_frame(
                        &assets,
                        SimulationFrameInput::from_player_inputs(commands.clone()),
                    )
                    .unwrap();
                let mut manager = EngineManager::new(engine);
                let mut assets = Arc::new(assets);
                let mut timeline = TimelineRuntime::new(
                    ReplayAndRollback {
                        recording_control: Arc::<crate::replay_service::ReplayService>::default()
                            .recording(),
                        recorder: None,
                        player: None,
                        rollback_checker: None,
                        rewind_buffer: RewindBuffer::new(),
                        start_paused: false,
                    },
                    FrameContract::Graphical,
                    false,
                    true,
                );
                let (channels, incoming, _outgoing, _, _) = NetChannels::new();
                let mut host = Host::scratch(800.0, 600.0);
                host.transport = crate::host::HostTransport::test_session(channels, PlayerId(1));
                let mut frame = MissionFrame::new(17);
                for first in [true, false] {
                    for (index, input) in commands.iter().enumerate() {
                        if (first_mask & (1 << index) != 0) == first {
                            incoming
                                .send(NetEvent::Input {
                                    server_frame: 0,
                                    origin_frame: 0,
                                    target_frame: 0,
                                    input: input.clone(),
                                })
                                .unwrap();
                        }
                    }
                    if first {
                        let drained = drain_mission_network(
                            &mut timeline,
                            &mut host,
                            &mut manager,
                            &mut assets,
                            true,
                            current_epoch_ms(),
                        )
                        .unwrap();
                        frame.stage_commands().commands.extend(drained.inputs);
                    } else {
                        let mut paused = false;
                        drain_pre_tick_network(
                            &mut timeline,
                            &mut host,
                            &mut manager,
                            &mut assets,
                            &mut frame,
                            &mut paused,
                            false,
                        )
                        .unwrap();
                    }
                }
                assert_eq!(
                    serde_json::to_value(frame.commands()).unwrap(),
                    serde_json::to_value(&commands).unwrap(),
                    "players={players}, first_mask={first_mask}"
                );
                manager
                    .engine
                    .advance_frame(
                        &assets,
                        SimulationFrameInput::from_player_inputs(frame.commands().to_vec()),
                    )
                    .unwrap();
                assert_eq!(
                    robin_engine::replay::state_hash(&manager.engine),
                    robin_engine::replay::state_hash(&expected)
                );
            }
        }
    }

    #[test]
    fn second_drain_disconnect_retains_a_paused_history_boundary() {
        use super::*;
        use crate::game_session::replay_init::ReplayAndRollback;
        use crate::game_session::runtime::FrameContract;
        use crate::multiplayer::{NetChannels, NetEvent};
        use crate::rewind::RewindBuffer;
        use robin_engine::engine::{LevelAssets, SimulationFrameInput};
        use robin_engine::engine_manager::EngineManager;
        use robin_engine::player_command::PlayerId;
        use std::sync::Arc;

        let mut assets = LevelAssets::new();
        let mut manager = EngineManager::new(
            Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap(),
        );
        let mut assets = Arc::new(assets);
        let mut timeline = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: Arc::<crate::replay_service::ReplayService>::default()
                    .recording(),
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Graphical,
            false,
            true,
        );
        let (channels, incoming, _outgoing, _, _) = NetChannels::new();
        let mut host = Host::scratch(640.0, 480.0);
        host.transport = crate::host::HostTransport::test_session(channels, PlayerId(1));
        let mut frame = MissionFrame::new(17);
        timeline.open_frame(&mut frame, &manager.engine);
        incoming.send(NetEvent::Disconnected).unwrap();
        let mut paused = false;
        drain_pre_tick_network(
            &mut timeline,
            &mut host,
            &mut manager,
            &mut assets,
            &mut frame,
            &mut paused,
            false,
        )
        .unwrap();
        assert!(paused);
        assert!(host.transport.reconnecting());
        frame.adopt_authoritative_input(
            SimulationFrameInput::no_hourglass().with_post_initialize(true),
        );
        frame.commit_timeline_after(timeline.current_frame());
        timeline.commit_paused_history(&frame);
        assert_eq!(timeline.frame_number(), 0);
        assert!(timeline.history().buffer().commands_for(0).is_none());
        // A second held refresh must preserve the first paused transaction.
        timeline.open_frame(&mut MissionFrame::new(18), &manager.engine);
        timeline
            .history_mut()
            .append_fixture(SimulationFrameInput::no_hourglass());
        assert_eq!(timeline.history().buffer().paused_inputs_for(0).len(), 1);
    }

    #[test]
    fn final_boundary_preserves_handoff_without_advancing_simulation() {
        use super::*;
        use crate::game_session::replay_init::ReplayAndRollback;
        use crate::game_session::runtime::FrameContract;
        use robin_engine::engine::LevelAssets;
        use robin_engine::engine_manager::EngineManager;
        use robin_engine::replay::state_hash;
        use std::sync::Arc;

        // Exercise the production boundary without a window, renderer, audio,
        // or callback store: none is part of its capability set anymore.
        for (manual, network, rewind_active) in [
            (false, false, false),
            (true, false, false),
            (false, true, false),
            (false, false, true),
            (true, true, true),
        ] {
            let mut assets = LevelAssets::new();
            let mut manager = EngineManager::new(
                Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap(),
            );
            let mut assets = Arc::new(assets);
            let mut host = Host::scratch(640.0, 480.0);
            let mut game = crate::game::Game::new(engine_profiles::MissionLocation::Lincoln);
            let mut timeline = TimelineRuntime::new(
                ReplayAndRollback {
                    recording_control:
                        std::sync::Arc::<crate::replay_service::ReplayService>::default()
                            .recording(),
                    recorder: None,
                    player: None,
                    rollback_checker: None,
                    rewind_buffer: crate::rewind::RewindBuffer::new(),
                    start_paused: false,
                },
                FrameContract::Graphical,
                false,
                true,
            );
            let mut frame = MissionFrame::new(123);
            timeline.open_frame(&mut frame, &manager.engine);
            frame
                .stage_commands()
                .commands
                .push(robin_engine::player_command::PlayerInput::host(
                    PlayerCommand::CrouchDown,
                ));
            let hash_before = state_hash(&manager.engine);
            let mut manual_pause = manual;
            let input = MissionInput::new(
                crate::input::ThreadedInput::new(),
                crate::input_translator::InputTranslator::new(
                    640.0,
                    480.0,
                    &crate::key_config::KeyConfig::default_preset(),
                ),
            );
            let prepared = finalize_pre_tick(
                MissionPreTickPhase {
                    host: &mut host,
                    game: &mut game,
                    manager: &mut manager,
                    assets: &mut assets,
                },
                &mut timeline,
                &mut manual_pause,
                &mut None,
                &input,
                &MissionUi::new(true),
                SavesPrepared(PreparationPhaseState {
                    frame,
                    mp_clock_pause: network,
                    pause_closed_this_frame: true,
                    rewind_active,
                    shift_held: true,
                    step_forward_pressed: true,
                    step_back_pressed: true,
                    modal_rendered_this_frame: true,
                }),
            )
            .unwrap();
            let FramePreparation::Ready(prepared) = prepared else {
                panic!("pre-tick boundary unexpectedly requested mission control");
            };
            assert_eq!(prepared.paused, manual || network);
            assert_eq!(prepared.rewind_active, rewind_active);
            assert!(prepared.shift_held);
            assert!(prepared.step_forward_pressed);
            assert!(prepared.step_back_pressed);
            assert!(prepared.modal_rendered);
            assert!(!prepared.consumed_buffered);
            assert_eq!(prepared.frame.started_at_ms, 123);
            assert_eq!(prepared.frame.commands().len(), 1);
            assert_eq!(manual_pause, manual);
            assert_eq!(timeline.frame_number(), 0);
            assert_eq!(state_hash(&manager.engine), hash_before);
        }
    }

    fn second_drain_rollback_reopens_current_frame(use_recent_history: bool) {
        use crate::game_session::replay_init::ReplayAndRollback;
        use crate::game_session::runtime::{
            FrameCommitPolicy, FrameContract, MissionFrame, TimelineRuntime,
        };
        use crate::host::Host;
        use crate::multiplayer::{NetChannels, NetEvent};
        use crate::rewind::RewindBuffer;
        use robin_engine::engine::{Engine, LevelAssets, SimulationFrameInput};
        use robin_engine::engine_manager::EngineManager;
        use robin_engine::player_command::{PlayerCommand, PlayerId, PlayerInput};
        use robin_engine::replay::{ReplayRecorder, state_hash};
        use std::sync::Arc;

        let mut assets = LevelAssets::new();
        let mut manager = EngineManager::new(
            Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap(),
        );
        let mut assets = Arc::new(assets);
        let directory = tempfile::tempdir().unwrap();
        let recording_path = directory.path().join("second-drain.rhrec.jsonl");
        let recorder = ReplayRecorder::new(
            recording_path.to_str().unwrap(),
            "boundary".into(),
            robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                "boundary", "boundary", "boundary",
            )
            .unwrap(),
            0,
            Default::default(),
            &Default::default(),
        )
        .unwrap();
        let mut timeline = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: std::sync::Arc::<crate::replay_service::ReplayService>::default(
                )
                .recording(),
                recorder: Some(recorder.into()),
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Graphical,
            false,
            true,
        );
        // Commit two ordinary historical frames before opening this host
        // iteration, exactly as the graphical driver does before local UI.
        for number in 0..2 {
            timeline.begin_history_frame(number, &manager.engine);
            let input = SimulationFrameInput::default()
                .with_hourglass(false)
                .with_post_initialize(false);
            manager
                .engine
                .advance_frame(&assets, input.clone())
                .unwrap();
            timeline.history_mut().append_fixture(input);
            timeline.advance_frame();
        }
        if !use_recent_history {
            timeline.history_mut().clear_recent_fixture();
        }
        let (channels, incoming, _outgoing, _, _) = NetChannels::new();
        let mut host = Host::scratch(640.0, 480.0);
        // The graphical driver below samples and retains a live audio boundary.
        host.audio.resolves_live_sound = true;
        host.transport = crate::host::HostTransport::test_session(channels, PlayerId::HOST);
        let mut frame = MissionFrame::new(17);
        frame.adopt_authoritative_input(
            SimulationFrameInput::no_hourglass().with_post_initialize(false),
        );
        timeline.open_frame(&mut frame, &manager.engine);
        let original_hash = frame.recorder_hash.unwrap();
        let local = PlayerInput::host(PlayerCommand::SetUnbindingEnabled { enabled: false });
        let due = PlayerInput::host(PlayerCommand::SetAmountOfSpeaking { amount: 7 });
        frame.stage_commands().commands.push(local.clone());
        frame.adopt_authoritative_input(
            frame.authoritative_input().with_external_facts(
                robin_engine::engine::ExternalFacts::default()
                    .with_sound_boundary(robin_engine::engine::SoundBoundary::live(Vec::new())),
            ),
        );
        let facts_before =
            serde_json::to_value(&frame.authoritative_input().external_facts).unwrap();
        for (target_frame, input) in [
            (
                0,
                PlayerInput::host(PlayerCommand::SetAmountOfSpeaking { amount: 9 }),
            ),
            (2, due.clone()),
        ] {
            incoming
                .send(NetEvent::Input {
                    server_frame: 2,
                    origin_frame: target_frame,
                    target_frame,
                    input,
                })
                .unwrap();
        }

        let mut paused = false;
        // This is the actual production second-drain adapter, not a direct
        // call to a repair helper or a replacement mock network path.
        super::drain_pre_tick_network(
            &mut timeline,
            &mut host,
            &mut manager,
            &mut assets,
            &mut frame,
            &mut paused,
            false,
        )
        .expect("network drain succeeds");
        assert!(!paused);
        assert_eq!(
            timeline.multiplayer().last_rollback().unwrap().path,
            if use_recent_history {
                "recent-timeline-history"
            } else {
                "rewind-buffer"
            }
        );
        assert_eq!(
            serde_json::to_value(frame.commands()).unwrap(),
            serde_json::to_value(vec![local, due]).unwrap()
        );
        assert_eq!(
            serde_json::to_value(&frame.authoritative_input().external_facts).unwrap(),
            facts_before
        );
        assert_eq!(frame.started_at_ms, 17);
        assert_eq!(timeline.frame_number(), 2);
        let corrected_pre_tick_hash = state_hash(&manager.engine);
        assert_ne!(corrected_pre_tick_hash, original_hash);

        timeline.lifecycle_mut().begin_simulation();
        manager
            .engine
            .advance_frame(&assets, frame.authoritative_input())
            .unwrap();
        timeline.lifecycle_mut().begin_bookkeeping();
        timeline.commit_simulation_history(
            &mut manager,
            &frame,
            FrameCommitPolicy {
                store_rewind_commands: true,
            },
        );
        assert_eq!(timeline.history().buffer().next_record_frame(), 3);
        assert_eq!(
            frame.recorder_hash, None,
            "the correction already consumed ordinal zero's hash record"
        );
        assert_eq!(
            timeline.history().buffer().commands_for(2).unwrap().len(),
            2
        );
        let checkpoint = timeline
            .history()
            .buffer()
            .restore_recent(&assets, 2, robin_engine::sim_timeline::RestorePolicy::Exact)
            .unwrap();
        assert_eq!(state_hash(&checkpoint.engine), corrected_pre_tick_hash);
        let recorded = robin_engine::replay::ReplayData::from_reader(std::io::BufReader::new(
            std::fs::File::open(&recording_path).unwrap(),
        ))
        .unwrap();
        assert_eq!(recorded.frame_count(), 1);
        assert_eq!(recorded.hash_for_frame(0), Some(corrected_pre_tick_hash));
        let correction = recorded
            .load_back_for_frame(0)
            .unwrap()
            .snapshot
            .as_ref()
            .unwrap();
        assert_eq!(correction.timeline_frame, 2);
        assert_eq!(
            state_hash(&Engine::decode_native_snapshot(&correction.payload).unwrap()),
            corrected_pre_tick_hash
        );

        // The telemetry intentionally survives into the next host iteration.
        // Its empty second drain must not re-open/re-sample based on stale
        // last_mp_rollback. A sentinel makes an unwanted re-sample observable.
        timeline.advance_frame();
        let mut next_frame = MissionFrame::new(31);
        timeline.open_frame(&mut next_frame, &manager.engine);
        next_frame.recorder_hash = Some(0x55aa);
        super::drain_pre_tick_network(
            &mut timeline,
            &mut host,
            &mut manager,
            &mut assets,
            &mut next_frame,
            &mut paused,
            false,
        )
        .expect("network drain succeeds");
        assert_eq!(next_frame.recorder_hash, Some(0x55aa));
    }

    #[test]
    fn second_network_drain_recent_rollback_reopens_pre_tick_boundary() {
        second_drain_rollback_reopens_current_frame(true);
    }

    #[test]
    fn second_network_drain_sparse_rollback_reopens_pre_tick_boundary() {
        second_drain_rollback_reopens_current_frame(false);
    }

    #[test]
    fn host_snapshot_reset_discards_inputs_accumulated_before_second_drain() {
        let mut frame = super::MissionFrame::new(0);
        frame
            .stage_commands()
            .commands
            .push(robin_engine::player_command::PlayerInput::host(
                robin_engine::player_command::PlayerCommand::CrouchDown,
            ));
        super::discard_abandoned_frame_inputs(&mut frame);
        assert!(frame.commands().is_empty());
    }

    use super::{
        PreTickPauseSources, local_pause_stops_timeline, pre_tick_is_paused,
        replay_cursor_is_paused,
    };

    #[test]
    fn local_pause_only_stops_single_player_timeline() {
        assert!(local_pause_stops_timeline(true, false));
        assert!(!local_pause_stops_timeline(true, true));
        assert!(!local_pause_stops_timeline(false, false));
    }

    #[test]
    fn pre_tick_pause_combines_all_graphical_pause_sources() {
        let clear = PreTickPauseSources {
            pause_menu: false,
            manual: false,
            multiplayer_clock: false,
            modal: false,
        };
        assert!(!pre_tick_is_paused(clear, false));

        for paused in [
            PreTickPauseSources {
                pause_menu: true,
                ..clear
            },
            PreTickPauseSources {
                manual: true,
                ..clear
            },
            PreTickPauseSources {
                multiplayer_clock: true,
                ..clear
            },
            PreTickPauseSources {
                modal: true,
                ..clear
            },
        ] {
            assert!(pre_tick_is_paused(paused, false));
        }
    }

    #[test]
    fn modal_pause_keeps_replay_host_records_moving() {
        let modal_only = PreTickPauseSources {
            pause_menu: false,
            manual: false,
            multiplayer_clock: false,
            modal: true,
        };
        assert!(pre_tick_is_paused(modal_only, false));
        assert!(!pre_tick_is_paused(modal_only, true));
        assert!(!replay_cursor_is_paused(modal_only));

        for explicit_pause in [
            PreTickPauseSources {
                pause_menu: true,
                ..modal_only
            },
            PreTickPauseSources {
                manual: true,
                ..modal_only
            },
            PreTickPauseSources {
                multiplayer_clock: true,
                ..modal_only
            },
        ] {
            assert!(replay_cursor_is_paused(explicit_pause));
            assert!(pre_tick_is_paused(explicit_pause, true));
        }
    }
}

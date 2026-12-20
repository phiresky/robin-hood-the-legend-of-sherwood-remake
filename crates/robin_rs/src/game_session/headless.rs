//! Complete ownership and policy for a loaded true-headless mission.

use super::modal_state::ActiveModal;
use super::multiplayer::drain_mission_network;
use super::runtime::{
    FrameCommitPolicy, FrameContractStage, FrameOutcome, FramePacing, MissionHostPhase,
    MissionIngress, MissionRuntime, TickPolicy,
};
use super::session_policy::SessionModalScheduler;
use super::{StepUiGates, drain_steps};
use crate::multiplayer::current_epoch_ms;
use robin_engine::game_operation::GameCode;
use robin_engine::player_command::PlayerCommand;
use serde::{Deserialize, Serialize};

/// Frontend behavior which intentionally differs from interactive play.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct HeadlessPolicy {
    pub(super) auto_dismiss_modals: bool,
    pub(super) exit_when_replay_finishes: bool,
}

impl HeadlessPolicy {
    pub(super) const fn replay_runner() -> Self {
        Self {
            auto_dismiss_modals: true,
            exit_when_replay_finishes: true,
        }
    }
}

/// Complete process owner returned by true-headless bootstrap.
///
/// It deliberately does not implement serde: timeline writers, network
/// handles, and rollback workers are process resources.
pub(super) struct HeadlessMission {
    pub(super) runtime: MissionRuntime,
    pub(super) policy: HeadlessPolicy,
    pub(super) modals: SessionModalScheduler,
}

/// Why the headless driver requested an outer-session exit.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) enum HeadlessFrameExit {
    Mission,
    ReplayComplete,
}

/// Result of one complete true-headless host iteration.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct HeadlessFrameResult {
    pub(super) outcome: FrameOutcome,
    pub(super) exit: Option<HeadlessFrameExit>,
    pub(super) paused: bool,
}

/// Terminal result selected by the true-headless driver.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct HeadlessMissionOutcome {
    pub(super) code: GameCode,
    pub(super) exit: HeadlessFrameExit,
}

impl HeadlessMission {
    /// Run the complete true-headless mission without constructing graphical,
    /// input-device, menu, or native-audio shims.
    pub(super) async fn run(
        &mut self,
        args: &crate::main_entry::MissionRequest,
    ) -> Result<HeadlessMissionOutcome, super::MissionError> {
        let mut capture = args
            .config
            .cli
            .replay_hash_output
            .as_deref()
            .map(crate::replay_upgrade::HashCapture::create)
            .transpose()
            .map_err(|error| super::MissionError::replay(error.to_string()))?;
        self.runtime.timeline.replay_mut().recompute_marker_hashes = capture.is_some();
        loop {
            let frame_result = self.run_frame_with_capture(args, capture.as_mut())?;
            match frame_result.outcome {
                FrameOutcome::Exit(code) => {
                    if let Some(capture) = capture.as_mut() {
                        if frame_result.exit != Some(HeadlessFrameExit::ReplayComplete) {
                            return Err(super::MissionError::replay(
                                "upgrade playback exited before replay completion",
                            ));
                        }
                        capture
                            .finish()
                            .map_err(|error| super::MissionError::replay(error.to_string()))?;
                    }
                    return Ok(HeadlessMissionOutcome {
                        code,
                        exit: frame_result
                            .exit
                            .expect("runtime exit must have a campaign finalization context"),
                    });
                }
                FrameOutcome::Continue { sleep_ms } if frame_result.paused => {
                    crate::window::sleep_ms(u64::from(sleep_ms.max(10))).await;
                }
                FrameOutcome::Continue { sleep_ms: 0 } => {
                    crate::window::yield_to_runtime().await;
                }
                FrameOutcome::Continue { sleep_ms } => {
                    crate::window::sleep_ms(u64::from(sleep_ms)).await;
                }
            }
        }
    }

    /// Run one complete true-headless frame.
    ///
    /// The method is deliberately a short ordered list of the headless
    /// contract. Modal automation and replay-completion remain explicit
    /// policy here; consuming campaign return and async host pacing remain in
    /// the outer driver.
    #[cfg(test)]
    pub(super) fn run_frame(
        &mut self,
        args: &crate::main_entry::MissionRequest,
    ) -> Result<HeadlessFrameResult, super::MissionError> {
        self.run_frame_with_capture(args, None)
    }

    fn run_frame_with_capture(
        &mut self,
        args: &crate::main_entry::MissionRequest,
        mut capture: Option<&mut crate::replay_upgrade::HashCapture>,
    ) -> Result<HeadlessFrameResult, super::MissionError> {
        let profiling = super::frame_perf::enabled();
        let total_start = super::frame_perf::start(profiling);
        let frame_started_at_ms = crate::window::process_uptime_ms();
        let net_drain = {
            let MissionRuntime {
                world, timeline, ..
            } = &mut self.runtime;
            let MissionIngress {
                host,
                manager,
                assets,
            } = world.ingress();
            drain_mission_network(timeline, host, manager, assets, true, current_epoch_ms())?
        };
        let mut network_paused = net_drain.pause_simulation;
        let mut tick_paused = self.runtime.control.manual_pause || network_paused;
        let net_inputs = net_drain.inputs;
        // Network ingress may adopt/rewind whole state, but due commands are
        // inputs to the resulting frame boundary. Capture before applying
        // them so rollback replay does not start post-command and apply the
        // journaled inputs a second time.
        let mut frame = self.runtime.begin_frame(frame_started_at_ms);
        frame.stage_commands().commands.extend(net_inputs);

        let mut captured_boundary = None;
        if !tick_paused
            && self
                .runtime
                .timeline
                .replay()
                .playback()
                .is_some_and(|player| !player.is_finished())
        {
            let player = self
                .runtime
                .timeline
                .replay()
                .playback()
                .expect("active replay");
            let ordinal = player.current_frame();
            let loads_state = player.load_back_for_frame(ordinal).is_some();
            self.modals
                .checkpoint(ordinal, &self.runtime.world.view().host.effects);
            let before_hash = capture.as_ref().map(|_| {
                robin_engine::replay::state_hash(&self.runtime.world.view().manager.engine)
            });
            self.runtime.inject_next_replay_frame(&mut frame)?;
            if args.config.cli.replay_upgrade_capture {
                let view = self.runtime.world.ingress();
                let mut input = frame.authoritative_input();
                super::tick::reconstruct_live_sound_boundary(
                    &view.manager.engine,
                    view.assets,
                    &mut input,
                );
                frame.adopt_authoritative_input(input);
            }
            if capture.is_some() {
                let after_hash =
                    robin_engine::replay::state_hash(&self.runtime.world.view().manager.engine);
                captured_boundary = Some((
                    ordinal,
                    before_hash.expect("capture sampled before load"),
                    after_hash,
                    frame.authoritative_input().external_facts.sound_boundary,
                ));
            }
            if loads_state {
                self.modals.after_load_back();
            }
        }

        self.runtime
            .timeline
            .lifecycle_mut()
            .trace(FrameContractStage::PreTickCommands);
        {
            let MissionRuntime {
                world, timeline, ..
            } = &mut self.runtime;
            let view = world.ingress();
            let recovery_started = super::frame_prepare::process_pre_tick_state_hash(
                timeline,
                view.host,
                view.manager,
            )?;
            if view.host.transport.reconnecting() {
                network_paused = true;
                tick_paused = true;
            }
            if recovery_started {
                frame.discard_commands();
            }
        }
        let simulation_start = super::frame_perf::start(profiling);
        let tick_exit_code = self.runtime.run_tick(
            TickPolicy {
                skip_tick: tick_paused,
                paused: false,
            },
            &mut frame,
        )?;
        super::frame_perf::record(super::frame_perf::Phase::Simulation, simulation_start);
        self.runtime.drain_host_rpc(&mut frame);
        self.drain_headless_modals(&mut frame, args.config.cli.replay_upgrade_capture);
        if let (Some(capture), Some((ordinal, before, after, sound_boundary))) =
            (capture.as_mut(), captured_boundary)
        {
            let controls = frame
                .modal_dismissals
                .iter()
                .map(|command| match command {
                    PlayerCommand::ModalDismiss { kind, result } => {
                        robin_engine::replay::ReplayHostControl::ModalDismiss {
                            modal: kind.clone(),
                            result: *result,
                        }
                    }
                    _ => unreachable!("modal journal contains a non-modal command"),
                })
                .collect();
            capture
                .record(ordinal, before, after, sound_boundary, controls)
                .map_err(|error| super::MissionError::replay(error.to_string()))?;
        }
        self.runtime
            .timeline
            .lifecycle_mut()
            .trace(FrameContractStage::ModalDrain);

        // Original ordering differs here: graphical crosses this boundary
        // after presentation, but headless must do so before frame-zero
        // recorder commit and before a debugger step can advance frame one.
        // See the frame-contract tests in runtime.rs.
        self.runtime.run_post_initialize(&mut frame);
        let paused = tick_paused;
        let timeline_advances = frame.timeline_advances(!paused);
        self.commit_simulation_history(&mut frame, timeline_advances);
        self.finish_frame_recording(&mut frame);
        if let Some(player) = self.runtime.timeline.replay().playback() {
            self.modals.checkpoint(
                player.current_frame(),
                &self.runtime.world.view().host.effects,
            );
        }
        self.drain_headless_steps(!network_paused);

        let replay_finished = self
            .runtime
            .timeline
            .replay()
            .playback()
            .is_some_and(|player| player.is_finished());
        if replay_finished {
            tracing::info!("headless replay finished");
        }

        self.runtime.timeline.lifecycle_mut().begin_presentation();
        self.runtime
            .timeline
            .lifecycle_mut()
            .trace(FrameContractStage::Presentation);
        let replaying = self.runtime.timeline.replay().playback().is_some();
        if replaying && let Some(code) = tick_exit_code {
            super::session_policy::validate_replay_terminal(
                code,
                frame.commands(),
                frame.post_commands(),
            )
            .map_err(super::MissionError::replay)?;
        }
        let (exit_code, exit) = if let Some(code) = tick_exit_code.filter(|_| !replaying) {
            (Some(code), Some(HeadlessFrameExit::Mission))
        } else if self.policy.exit_when_replay_finishes && replay_finished {
            (
                Some(GameCode::Quit),
                Some(HeadlessFrameExit::ReplayComplete),
            )
        } else {
            (None, None)
        };
        if exit_code.is_some() {
            self.runtime
                .timeline
                .lifecycle_mut()
                .trace(FrameContractStage::Exit);
        }
        self.runtime
            .timeline
            .lifecycle_mut()
            .trace(FrameContractStage::Pacing);
        let world_view = self.runtime.world.view();
        let host_deadline_ms = if world_view.host.transport.net().is_some()
            && world_view.host.transport.local_seat()
                != robin_engine::player_command::PlayerId::HOST
        {
            self.runtime
                .timeline
                .multiplayer()
                .timing()
                .pacing_deadline_ms(
                    self.runtime.timeline.frame_number(),
                    crate::window::process_uptime_ms(),
                )
        } else {
            None
        };
        let outcome = self.runtime.timeline.lifecycle().plan_frame_outcome(
            crate::window::process_uptime_ms(),
            FramePacing {
                fast_forward_requested: args.config.cli.fast_forward,
                headless: true,
                engine_fast_forward: world_view.manager.engine.is_fast_forward(),
                slow_motion: world_view.host.frontend.slow_motion,
                host_deadline_ms,
            },
            exit_code,
        );
        if let FrameOutcome::Continue { sleep_ms } = outcome {
            let clock_frame = self.runtime.timeline.frame_number();
            self.runtime.timeline.multiplayer_mut().publish_timing(
                &world_view.host.transport,
                clock_frame,
                sleep_ms,
            );
        }

        let result = HeadlessFrameResult {
            outcome,
            exit,
            paused,
        };
        super::frame_perf::record(super::frame_perf::Phase::Total, total_start);
        Ok(result)
    }

    // Post-initialize can enqueue popups after the previous frame's drain.
    // Leave them queued until this point so their dismissals enter the replay.
    fn drain_headless_modals(
        &mut self,
        frame: &mut super::runtime::MissionFrame,
        upgrade_capture: bool,
    ) {
        use super::session_policy::ModalDecisionSource;
        let replaying = self.runtime.timeline.replay().playback().is_some();
        let source = if replaying {
            ModalDecisionSource::Recorded
        } else {
            ModalDecisionSource::Automatic
        };
        let MissionHostPhase { host } = self.runtime.world.host_phase();
        if replaying || self.policy.auto_dismiss_modals {
            while let Some(command) = self.modals.advance(
                &mut host.effects,
                &mut frame.replay_modal_dismissals,
                source,
            ) {
                if !replaying
                    && matches!(
                        &command,
                        PlayerCommand::ModalDismiss {
                            kind: robin_engine::player_command::ModalKind::MissionState { .. },
                            result: robin_engine::player_command::DialogResult::Completed,
                        }
                    )
                {
                    super::dispatch::dispatch_confirmed_mission_exit(
                        &host.transport,
                        &mut frame.stage_post_commands(),
                    );
                }
                frame.modal_dismissals.push(command);
                if replaying && frame.replay_modal_dismissals.is_empty() {
                    break;
                }
            }
        }
        if upgrade_capture {
            frame
                .replay_modal_dismissals
                .discard_obsolete_upgrade_popups();
        }
        frame.replay_modal_dismissals.assert_consumed();
    }

    /// Commit the outer frame before any debugger-driven forward ticks reuse
    /// the rewind/checker begin/end lifecycle. Graphical already has this
    /// ordering; headless must not leave its pending frame open across steps.
    fn commit_simulation_history(
        &mut self,
        frame: &mut super::runtime::MissionFrame,
        timeline_advances: bool,
    ) {
        let MissionRuntime {
            world, timeline, ..
        } = &mut self.runtime;
        let MissionIngress {
            host,
            manager,
            assets: _,
        } = world.ingress();
        if timeline_advances {
            timeline.commit_simulation_history(
                manager,
                frame,
                FrameCommitPolicy {
                    store_rewind_commands: true,
                },
            );
            let next_frame = timeline.advance_frame().number();
            if let Some(net) = host.transport.net()
                && host.transport.local_seat() == robin_engine::player_command::PlayerId::HOST
            {
                net.set_initial_snapshot(next_frame, &manager.engine);
            }
        }
        frame.commit_timeline_after(timeline.current_frame());
        if !timeline_advances {
            timeline.commit_paused_history(frame);
        }
    }

    fn drain_headless_steps(&mut self, allow_timeline_steps: bool) {
        if !allow_timeline_steps {
            return;
        }
        let MissionRuntime {
            world,
            timeline,
            control,
            http,
            leaderboard: _,
        } = &mut self.runtime;
        let mut active_modal: Option<ActiveModal> = None;
        drain_steps(
            http.take_pending_steps(),
            world.mutation(),
            timeline,
            &mut control.manual_pause,
            StepUiGates {
                active_modal: &mut active_modal,
                terminal_debriefing: None,
                terminal_save_manager: None,
                mission_ui_block_reason: None,
                session_modals: Some(&mut self.modals),
            },
            |_| Ok(()),
        );
    }

    fn finish_frame_recording(&mut self, frame: &mut super::runtime::MissionFrame) {
        if self.runtime.timeline.replay().is_recording() {
            self.runtime
                .timeline
                .replay_mut()
                .begin_recording(frame, true);
        }
        self.runtime.timeline.finish_recording(frame);
    }
}

#[cfg(test)]
mod tests {
    use super::{HeadlessMission, HeadlessPolicy, SessionModalScheduler};
    use crate::game::Game;
    use crate::game_session::replay_init::ReplayAndRollback;
    use crate::game_session::runtime::{
        FrameContract, MissionControl, MissionMutation, MissionRuntime, MissionWorld,
        TimelineRuntime,
    };
    use crate::host::Host;
    use crate::multiplayer::{NetChannels, NetEvent};
    use crate::rewind::RewindBuffer;
    use robin_engine::engine::DevState;
    use robin_engine::engine_manager::EngineManager;
    use robin_engine::player_command::{PlayerCommand, PlayerId, PlayerInput};
    use std::sync::Arc;

    #[test]
    fn replay_runner_policy_keeps_current_headless_contract_explicit() {
        let policy = HeadlessPolicy::replay_runner();

        assert!(policy.auto_dismiss_modals);
        assert!(policy.exit_when_replay_finishes);
    }

    fn terminal_replay(
        record_update: bool,
        restored_sound: Option<robin_engine::engine::SoundBoundary>,
    ) -> HeadlessMission {
        use robin_engine::engine::SimulationFrameInput;
        use robin_engine::game_operation::GameCode;
        use robin_engine::replay::{
            REPLAY_SCHEMA_VERSION, ReplayFile, ReplayFrame, ReplayHeader, ReplayLoadBack,
            ReplayPlayer, ReplaySaveMarker, state_hash,
        };
        let (engine, assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let hash = state_hash(&engine);
        let stationary = SimulationFrameInput::no_hourglass().with_simulation_body_allowed(false);
        let mut terminal = SimulationFrameInput::from_player_inputs(vec![PlayerInput::host(
            PlayerCommand::QuitMissionRequested,
        )]);
        if record_update {
            terminal.post_commands.push(
                PlayerInput::host(PlayerCommand::ApplyQuitMissionUpdates {
                    exit_code: GameCode::LevelInterrupted,
                    difficulty: engine.sim_config().difficulty,
                    completed_at_unix_seconds: None,
                    campaign_run_nonce: Some(1),
                })
                .into(),
            );
        }
        let mut restored = stationary.clone();
        restored.external_facts.sound_boundary = restored_sound;
        let replay = ReplayFile {
            header: ReplayHeader {
                mission_profiles: None,
                mission_id: "headless-history".into(),
                mission_assets: robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                    "headless-history",
                    "headless-history",
                    "headless-history",
                )
                .unwrap(),
                rng_seed: 0,
                sim_config: engine.sim_config(),
                spellforge_package: None,
                version: REPLAY_SCHEMA_VERSION,
                total_frames: 4,
                rankability: robin_engine::replay_rankability::ReplayRankability::rankable(),
                campaign: bitcode::encode(engine.campaign()),
            },
            frames: [stationary, terminal.clone(), restored, terminal]
                .into_iter()
                .enumerate()
                .map(|(ordinal, input)| {
                    (
                        ordinal as u32,
                        ReplayFrame {
                            timeline_before: 0,
                            timeline_after: u32::from(ordinal % 2 == 1),
                            input,
                            host_controls: Vec::new(),
                        },
                    )
                })
                .collect(),
            hashes: [(0, hash)].into(),
            save_markers: [(
                0,
                ReplaySaveMarker {
                    state_hash: hash,
                    timeline_frame: 0,
                },
            )]
            .into(),
            load_backs: [(
                2,
                ReplayLoadBack {
                    to_frame: 0,
                    is_continue: false,
                    snapshot: None,
                },
            )]
            .into(),
        }
        .try_into()
        .unwrap();
        test_mission(engine, assets, Some(ReplayPlayer::new(replay)), None)
    }

    fn test_mission(
        engine: robin_engine::engine::Engine,
        assets: robin_engine::engine::LevelAssets,
        player: Option<robin_engine::replay::ReplayPlayer>,
        recorder: Option<crate::replay_recording::SharedReplayRecorder>,
    ) -> HeadlessMission {
        let manager = EngineManager::new(engine);
        let control = MissionControl::new(
            false,
            manager.engine.weather().night_color,
            manager.engine.weather().ambiance,
        );
        let timeline = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: Arc::<crate::replay_service::ReplayService>::default()
                    .recording(),
                recorder,
                player,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Headless,
            false,
            true,
        );
        let runtime = MissionRuntime::new(
            crate::http_server::SessionIngress::detached_for_test(),
            MissionWorld::new(
                Host::scratch(640.0, 480.0),
                Game::default(),
                manager,
                Arc::new(assets),
                DevState::default(),
            ),
            timeline,
            control,
            None,
        );
        HeadlessMission {
            runtime,
            policy: HeadlessPolicy::replay_runner(),
            modals: SessionModalScheduler::default(),
        }
    }

    #[test]
    fn popup_queued_between_headless_frames_is_recorded_on_the_next_frame() {
        use robin_engine::player_command::{DialogResult, ModalKind};
        use robin_engine::replay::{ReplayData, ReplayHostControl, ReplayRecorder};

        let temp = tempfile::tempdir().unwrap();
        let recording = temp.path().join("popup.rhrec.jsonl");
        let path = recording.to_str().unwrap();
        let (engine, assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let recorder = ReplayRecorder::new(
            path,
            "H01".into(),
            robin_engine::mission_assets::MissionAssetDescriptor::built_in("H01", "H01", "H01")
                .unwrap(),
            3,
            engine.sim_config(),
            engine.campaign(),
        )
        .unwrap();
        let mut mission = test_mission(engine, assets, None, Some(recorder.into()));
        let args = crate::main_entry::MissionRequest::default();
        mission.run_frame(&args).unwrap();
        mission
            .runtime
            .world
            .host_phase()
            .host
            .effects
            .extend_popup_texts([34]);
        mission.run_frame(&args).unwrap();
        assert_eq!(
            mission.runtime.world.view().host.effects.popup_text_count(),
            0
        );
        drop(mission);

        let replay = ReplayData::from_file(path).unwrap();
        assert!(replay.frame(0).unwrap().host_controls.is_empty());
        assert!(matches!(
            replay.frame(1).unwrap().host_controls.as_slice(),
            [ReplayHostControl::ModalDismiss {
                modal: ModalKind::PopupText { text_id: 34 },
                result: DialogResult::Completed,
            }]
        ));
    }

    #[test]
    fn replay_rejects_stale_speech_after_load_back_without_panicking() {
        let stale = robin_engine::engine::SoundBoundary::live(vec![
            robin_engine::sound::ResolvedExclamation {
                actor_id: 57,
                identifier: 77,
                exclamation_id: 77,
                duration_frames: 5,
            },
        ]);
        let mut mission = terminal_replay(true, Some(stale));
        let args = crate::main_entry::MissionRequest::default();
        for _ in 0..2 {
            assert_eq!(mission.run_frame(&args).unwrap().exit, None);
        }
        let error = mission.run_frame(&args).unwrap_err();
        assert!(matches!(
            error,
            crate::game_session::MissionError::Replay(_)
        ));
        assert!(error.to_string().contains("replay frame 2 rejected"));
        assert!(error.to_string().contains("no pending request"));
    }

    #[test]
    fn replay_terminal_without_campaign_update_returns_replay_error() {
        let mut mission = terminal_replay(false, None);
        let args = crate::main_entry::MissionRequest::default();
        assert_eq!(mission.run_frame(&args).unwrap().exit, None);
        let error = mission.run_frame(&args).unwrap_err();
        assert!(matches!(
            error,
            crate::game_session::MissionError::Replay(_)
        ));
        assert!(
            error
                .to_string()
                .contains("must match exactly one recorded campaign update, got []")
        );
    }

    #[test]
    fn replay_keeps_abandoned_terminal_and_continues_through_restore() {
        let mut mission = terminal_replay(true, None);
        for _ in 0..3 {
            assert_eq!(
                mission
                    .run_frame(&crate::main_entry::MissionRequest::default())
                    .expect("network drain succeeds")
                    .exit,
                None
            );
            assert!(
                mission
                    .runtime
                    .timeline
                    .history()
                    .buffer()
                    .oldest_reachable_frame()
                    .is_none()
            );
            assert!(
                mission
                    .runtime
                    .timeline
                    .history()
                    .buffer()
                    .frame_for(0)
                    .is_none()
            );
        }
        assert_eq!(
            mission
                .run_frame(&crate::main_entry::MissionRequest::default())
                .expect("network drain succeeds")
                .exit,
            Some(super::HeadlessFrameExit::ReplayComplete)
        );
    }

    #[test]
    fn due_network_commands_are_applied_after_the_headless_checkpoint() {
        let (engine, level_assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let initial_hash = robin_engine::replay::state_hash(&engine);
        let assets = Arc::new(level_assets);
        let (channels, incoming, _outgoing, _, _) = NetChannels::new();
        let mut host = Host::scratch(640.0, 480.0);
        host.transport = crate::host::HostTransport::test_session(channels, PlayerId::HOST);
        incoming
            .send(NetEvent::Input {
                server_frame: 0,
                origin_frame: 0,
                target_frame: 0,
                input: PlayerInput::host(PlayerCommand::SetUnbindingEnabled { enabled: false }),
            })
            .expect("queue current-frame network command");
        let manager = EngineManager::new(engine);
        let timeline = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: std::sync::Arc::<crate::replay_service::ReplayService>::default(
                )
                .recording(),
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Headless,
            false,
            true,
        );
        let control = MissionControl::new(
            false,
            manager.engine.weather().night_color,
            manager.engine.weather().ambiance,
        );
        let runtime = MissionRuntime::new(
            crate::http_server::SessionIngress::detached_for_test(),
            MissionWorld::new(
                host,
                Game::default(),
                manager,
                Arc::clone(&assets),
                DevState::default(),
            ),
            timeline,
            control,
            None,
        );
        let mut mission = HeadlessMission {
            modals: SessionModalScheduler::default(),
            runtime,
            policy: HeadlessPolicy::replay_runner(),
        };

        mission
            .run_frame(&crate::main_entry::MissionRequest::default())
            .expect("network drain succeeds");
        assert!(
            !mission
                .runtime
                .world
                .view()
                .manager
                .engine
                .sim_config()
                .enable_unbinding,
            "host-authored network settings must apply on the admitted frame"
        );

        let checkpoint = mission
            .runtime
            .timeline
            .history_mut()
            .reconstruct_fixture(&assets, 0)
            .expect("frame-0 pre-command checkpoint");
        assert_eq!(robin_engine::replay::state_hash(&checkpoint), initial_hash);
        assert_eq!(
            mission
                .runtime
                .timeline
                .history()
                .buffer()
                .commands_for(0)
                .map(|commands| commands.len()),
            Some(1)
        );
    }

    #[test]
    fn headless_outer_frame_commits_before_forward_step_reuses_timeline_lifecycle() {
        let (engine, level_assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let assets = Arc::new(level_assets);
        let host = Host::scratch(640.0, 480.0);
        let manager = EngineManager::new(engine);
        let timeline = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: std::sync::Arc::<crate::replay_service::ReplayService>::default(
                )
                .recording(),
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Headless,
            false,
            true,
        );
        let control = MissionControl::new(
            false,
            manager.engine.weather().night_color,
            manager.engine.weather().ambiance,
        );
        let runtime = MissionRuntime::new(
            crate::http_server::SessionIngress::detached_for_test(),
            MissionWorld::new(
                host,
                Game::default(),
                manager,
                Arc::clone(&assets),
                DevState::default(),
            ),
            timeline,
            control,
            None,
        );
        let mut mission = HeadlessMission {
            modals: SessionModalScheduler::default(),
            runtime,
            policy: HeadlessPolicy::replay_runner(),
        };
        let mut frame = mission.runtime.begin_frame(0);
        mission
            .runtime
            .run_tick(
                super::TickPolicy {
                    skip_tick: false,
                    paused: false,
                },
                &mut frame,
            )
            .unwrap();

        // This is the ordering enforced by run_frame: publish the normal
        // frame before run_forward_ticks opens and commits its own frame.
        mission.commit_simulation_history(&mut frame, true);
        let advanced = {
            let MissionRuntime {
                world, timeline, ..
            } = &mut mission.runtime;
            let MissionMutation {
                host,
                game,
                manager,
                assets,
                dev,
            } = world.mutation();
            let mut modal_policy = crate::http_server::StepModalPolicy::default();
            crate::game_session::tick::run_forward_ticks(
                crate::game_session::tick::StepWorld {
                    manager,
                    host,
                    assets,
                    dev,
                    game,
                },
                timeline,
                1,
                &mut modal_policy,
            )
            .expect("forward step after outer commit")
            .0
        };

        assert_eq!(advanced, 1);
        assert_eq!(mission.runtime.timeline.frame_number(), 2);
        assert!(
            mission
                .runtime
                .timeline
                .history()
                .buffer()
                .commands_for(0)
                .is_some()
        );
        assert!(
            mission
                .runtime
                .timeline
                .history()
                .buffer()
                .commands_for(1)
                .is_some()
        );
    }
}

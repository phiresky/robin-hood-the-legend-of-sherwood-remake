//! Owning state and phase boundaries for one loaded mission.
//!
//! The native and headless loops still differ in input, modal, and
//! presentation work, but they share the same deterministic frame
//! bookkeeping through [`TimelineRuntime`].

use super::MissionError;
use super::multiplayer::MultiplayerAdmissionEvent;
use super::replay_init::ReplayAndRollback;
use crate::game::Game;
use crate::host::Host;
use crate::rewind::RewindBuffer;
use crate::save_file::{CompressedGameRuntimeSnapshot, GameRuntimeSnapshot, ReplaySaveIdentity};
use robin_engine::engine::{DevState, Engine, LevelAssets};
use robin_engine::engine_manager::EngineManager;
use robin_engine::game_operation::GameCode;
use robin_engine::player_command::PlayerCommand;
use robin_engine::replay::ReplayPlayer;
#[cfg(test)]
use robin_engine::replay::ReplayRecorder;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::sync::Arc;

pub(super) use robin_engine::replay::{ReplayFrameOrdinal, TimelineFrame};

mod frame;
mod history;
mod multiplayer_sync;
pub(super) mod reconciliation;
mod recording;
mod timing;
#[cfg(test)]
use frame::MissionFrameSnapshot;
use frame::RecorderFrameState;
pub(super) use frame::{FrameActionBatch, FrameCommandBatch, MissionFrame};
use history::ReconstructionHistory;
use multiplayer_sync::MultiplayerSync;
use reconciliation::NetworkReconciliation;
#[cfg(test)]
use recording::RecordingValidity;
use recording::ReplayLifecycle;

/// Result of asking the timeline for the next replay-owned debugger step.
///
/// A live debugger step and an exhausted replay are deliberately different:
/// only the former may synthesize the normal empty/PostInitialize frame used
/// when stepping a non-replay session.
#[derive(Debug)]
pub(super) enum ReplayStepAdmission {
    NoActiveReplay,
    Recorded(robin_engine::replay::ReplayFrame),
    Finished { ordinal: u32, total_frames: u32 },
}

/// Explicit lockstep cursor transition carried by one persisted replay record.
/// It cannot be derived from hourglass admission: host actions, multiplayer
/// admission, debugger steps, and frozen engine ticks have distinct policies.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct TimelineTransition {
    pub(super) before: TimelineFrame,
    pub(super) after: TimelineFrame,
}

/// Common owned state for one loaded mission.
///
/// This deliberately stops at the simulation/host boundary. Renderer, input,
/// audio backend, and modal resources are owned by the graphical driver's
/// `InteractiveFrontend`. None of these process resources is serializable;
/// deterministic persistence remains the Engine snapshot.
pub(super) struct MissionWorld {
    host: Host,
    game: Game,
    manager: EngineManager,
    assets: Arc<LevelAssets>,
    dev: DevState,
}

/// Capability-limited borrow for wire ingress and rollback adoption.
///
/// Keeping `Game` and developer state out of this context makes it impossible
/// for the network prelude to mutate unrelated mission state while admitting
/// inputs or snapshots.
pub(super) struct MissionIngress<'a> {
    pub(super) host: &'a mut Host,
    pub(super) manager: &'a mut EngineManager,
    pub(super) assets: &'a mut Arc<LevelAssets>,
}

/// Read-only view used by pacing, diagnostics, and presentation decisions.
pub(super) struct MissionWorldView<'a> {
    pub(super) host: &'a Host,
    pub(super) manager: &'a EngineManager,
}

/// Host-only mutation capability for modal/effect drains.
pub(super) struct MissionHostPhase<'a> {
    pub(super) host: &'a mut Host,
}

/// Read-only simulation plus command outputs for live input.
/// The consumer cannot tick, restore, replace the engine, or edit frame/history
/// metadata. Snapshot/rewind/console work uses the explicit mutation boundary.
pub(super) struct MissionInputPhase<'a> {
    pub(super) host: &'a mut Host,
    pub(super) game: &'a mut Game,
    pub(super) engine: &'a Engine,
    pub(super) assets: &'a Arc<LevelAssets>,
    pub(super) dev: &'a mut DevState,
    pub(super) commands: FrameCommandBatch<'a>,
    pub(super) external_actions: FrameActionBatch<'a>,
}

/// Explicit privileged simulation mutation boundary: simulation, snapshot
/// adoption, rewind, console administration, and post-initialization.
/// These used to be equivalent input/operation/simulation phase wrappers.
/// This capability must not cross into rendering or live command producers.
pub(super) struct MissionMutation<'a> {
    pub(super) host: &'a mut Host,
    pub(super) game: &'a mut Game,
    pub(super) manager: &'a mut EngineManager,
    pub(super) assets: &'a Arc<LevelAssets>,
    pub(super) dev: &'a mut DevState,
}

/// Borrow issued at the final deterministic pre-tick boundary.
pub(super) struct MissionPreTickPhase<'a> {
    pub(super) host: &'a mut Host,
    pub(super) game: &'a mut Game,
    pub(super) manager: &'a mut EngineManager,
    pub(super) assets: &'a mut Arc<LevelAssets>,
}

/// Borrow issued only while process-side audio is drained.
pub(super) struct MissionAudioPhase<'a> {
    pub(super) audio: &'a mut crate::host::HostAudio,
    pub(super) viewport: &'a crate::host::ViewportState,
    pub(super) engine: &'a Engine,
    pub(super) assets: &'a Arc<LevelAssets>,
}

/// Render capability: host presentation can change, simulation and developer
/// state cannot. There is deliberately no EngineManager or mutable Engine.
pub(super) struct MissionPresentationPhase<'a> {
    pub(super) host: crate::host::HostPresentation<'a>,
    pub(super) game: &'a mut Game,
    pub(super) engine: &'a Engine,
    pub(super) assets: &'a Arc<LevelAssets>,
    pub(super) dev: &'a DevState,
}

impl MissionWorld {
    pub(super) fn new(
        host: Host,
        game: Game,
        manager: EngineManager,
        assets: Arc<LevelAssets>,
        dev: DevState,
    ) -> Self {
        Self {
            host,
            game,
            manager,
            assets,
            dev,
        }
    }

    pub(super) fn into_campaign_and_simulation(
        self,
    ) -> (
        robin_engine::campaign::Campaign,
        u64,
        robin_engine::engine::SimConfig,
    ) {
        self.manager.engine.into_campaign_and_simulation()
    }

    pub(super) fn preserve_multiplayer_session_for_next_mission(&mut self) {
        self.host.transport.preserve_session_for_next_mission();
    }

    pub(super) fn ingress(&mut self) -> MissionIngress<'_> {
        MissionIngress {
            host: &mut self.host,
            manager: &mut self.manager,
            assets: &mut self.assets,
        }
    }

    pub(super) fn view(&self) -> MissionWorldView<'_> {
        MissionWorldView {
            host: &self.host,
            manager: &self.manager,
        }
    }

    pub(super) fn host_phase(&mut self) -> MissionHostPhase<'_> {
        MissionHostPhase {
            host: &mut self.host,
        }
    }

    pub(super) fn input_phase<'a>(
        &'a mut self,
        frame: &'a mut MissionFrame,
    ) -> MissionInputPhase<'a> {
        MissionInputPhase {
            host: &mut self.host,
            game: &mut self.game,
            engine: &self.manager.engine,
            assets: &self.assets,
            dev: &mut self.dev,
            commands: FrameCommandBatch::new(&mut frame.commands),
            external_actions: FrameActionBatch::new(&mut frame.external_actions),
        }
    }

    pub(super) fn mutation(&mut self) -> MissionMutation<'_> {
        MissionMutation {
            host: &mut self.host,
            game: &mut self.game,
            manager: &mut self.manager,
            assets: &self.assets,
            dev: &mut self.dev,
        }
    }

    /// Cursor/orientation producers run after simulation and append to the
    /// post-command batch. They must never mutate the already-consumed inputs.
    pub(super) fn post_tick_input_phase<'a>(
        &'a mut self,
        frame: &'a mut MissionFrame,
    ) -> MissionInputPhase<'a> {
        MissionInputPhase {
            host: &mut self.host,
            game: &mut self.game,
            engine: &self.manager.engine,
            assets: &self.assets,
            dev: &mut self.dev,
            commands: FrameCommandBatch::new(&mut frame.post_commands),
            external_actions: FrameActionBatch::new(&mut frame.post_external_actions),
        }
    }

    pub(super) fn pre_tick_phase(&mut self) -> MissionPreTickPhase<'_> {
        MissionPreTickPhase {
            host: &mut self.host,
            game: &mut self.game,
            manager: &mut self.manager,
            assets: &mut self.assets,
        }
    }

    pub(super) fn audio_phase(&mut self) -> MissionAudioPhase<'_> {
        MissionAudioPhase {
            audio: &mut self.host.audio,
            viewport: &self.host.frontend.viewport,
            engine: &self.manager.engine,
            assets: &self.assets,
        }
    }

    pub(super) fn presentation_phase(&mut self) -> MissionPresentationPhase<'_> {
        MissionPresentationPhase {
            host: self.host.presentation(),
            game: &mut self.game,
            engine: &self.manager.engine,
            assets: &self.assets,
            dev: &self.dev,
        }
    }
}

/// Mission-lifetime host controls which are neither deterministic Engine state
/// nor timeline resources.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct MissionControl {
    pub(super) manual_pause: bool,
    pub(super) step_forward_repeat_at_ms: Option<u32>,
    pub(super) step_back_repeat_at_ms: Option<u32>,
    pub(super) last_shadow_color: u16,
    pub(super) last_visual_ambiance: robin_engine::engine::Ambiance,
}

impl MissionControl {
    pub(super) fn new(
        manual_pause: bool,
        last_shadow_color: u16,
        last_visual_ambiance: robin_engine::engine::Ambiance,
    ) -> Self {
        Self {
            manual_pause,
            step_forward_repeat_at_ms: None,
            step_back_repeat_at_ms: None,
            last_shadow_color,
            last_visual_ambiance,
        }
    }
}

/// Owner of the common state for one active mission.
///
/// `TimelineRuntime` remains a focused component rather than growing Engine,
/// Host, and UI responsibilities. Both drivers borrow these three disjoint
/// fields; the graphical driver keeps native process resources in a separate
/// `InteractiveFrontend` owner.
pub(super) struct MissionRuntime {
    pub(super) http: crate::http_server::SessionIngress,
    pub(super) world: MissionWorld,
    pub(super) timeline: TimelineRuntime,
    pub(super) control: MissionControl,
    /// Graphical mission-end board preparation. Headless missions deliberately
    /// own no presentation/network task here.
    pub(super) leaderboard: Option<super::leaderboard_runtime::MissionLeaderboardRuntime>,
}

impl MissionRuntime {
    pub(super) fn new(
        http: crate::http_server::SessionIngress,
        world: MissionWorld,
        timeline: TimelineRuntime,
        control: MissionControl,
        leaderboard: Option<super::leaderboard_runtime::MissionLeaderboardRuntime>,
    ) -> Self {
        Self {
            http,
            world,
            timeline,
            control,
            leaderboard,
        }
    }

    pub(super) fn into_campaign_and_simulation(
        self,
    ) -> (
        robin_engine::campaign::Campaign,
        u64,
        robin_engine::engine::SimConfig,
    ) {
        self.world.into_campaign_and_simulation()
    }

    pub(super) fn preserve_multiplayer_session_for_next_mission(&mut self) {
        self.world.preserve_multiplayer_session_for_next_mission();
    }

    /// Open one host frame at the deterministic pre-command boundary.
    ///
    /// Network ingress remains a driver concern and must run before this
    /// method. That ordering is observable for late multiplayer inputs.
    pub(super) fn begin_frame(&mut self, now_ms: u32) -> MissionFrame {
        self.timeline.lifecycle.reset_execution_trace();
        let mut frame = MissionFrame::new(now_ms);
        self.timeline
            .open_frame(&mut frame, &self.world.manager.engine);
        frame
    }

    /// Apply the next replay frame, separating modal acknowledgements from
    /// deterministic engine commands.
    ///
    /// Callers decide whether playback is currently allowed (for example,
    /// the graphical driver freezes playback while paused). Once admitted,
    /// both drivers use this exact command injection contract.
    pub(super) fn inject_next_replay_frame(
        &mut self,
        frame: &mut MissionFrame,
    ) -> Result<(), MissionError> {
        self.timeline.apply_playback_timeline_events(
            &mut self.world.host,
            &mut self.world.game,
            &mut self.world.manager,
            &self.world.assets,
        )?;
        self.timeline.inject_replay_input(frame);
        Ok(())
    }

    /// Advance the common simulation phase while preserving each driver's
    /// explicit pause/rewind policy.
    pub(super) fn run_tick(
        &mut self,
        policy: TickPolicy,
        mission_frame: &mut MissionFrame,
    ) -> Result<Option<GameCode>, MissionError> {
        if policy.skip_tick || policy.paused {
            self.timeline
                .lifecycle
                .trace(FrameContractStage::PausedOrRewind);
        }
        self.timeline
            .lifecycle
            .trace(FrameContractStage::Simulation);
        let tick = self.timeline.lifecycle.run_simulation(|| {
            let application_context = self.world.host.application_context().clone();
            let mission_transitioning = !self
                .world
                .game
                .operation
                .is(robin_engine::game_operation::GameCode::LevelInProgress);
            mission_frame.restrict_hourglass(
                !policy.skip_tick
                    && self.world.game.should_run_hourglass(
                        false,
                        mission_transitioning,
                        policy.paused,
                    ),
            );
            let frame = mission_frame.hourglass_input();
            mission_frame.admit_simulation();
            self.world.game.run_engine_tick(
                &mut self.world.host.frontend,
                &mut self.world.host.audio,
                &mut self.world.host.effects,
                &application_context,
                self.world.host.transport.local_seat(),
                self.world.assets.as_ref(),
                &mut self.world.manager.engine,
                &mut self.world.dev,
                frame,
                false,
                policy.paused,
            )
        });
        tick.map_err(|error| self.timeline.admission_error(error))
    }

    /// Drain host RPC requests at the shared post-tick boundary.
    pub(super) fn drain_host_rpc(&mut self, frame: &mut MissionFrame) {
        let application_context = self.world.host.application_context().clone();
        drain_post_tick_rpc(
            &mut self.http,
            &mut self.timeline,
            PostTickRpcPhase {
                frontend: &mut self.world.host.frontend,
                audio: &mut self.world.host.audio,
                effects: &mut self.world.host.effects,
                application_context: &application_context,
                transport: &self.world.host.transport,
                engine: &mut self.world.manager.engine,
                assets: &self.world.assets,
                dev: &mut self.world.dev,
            },
            frame,
        );
        self.timeline
            .lifecycle
            .trace(FrameContractStage::HostRpcAndTimelineCommit);
    }

    /// Cross the original game's deferred post-initialization boundary.
    ///
    /// Drivers intentionally choose when to call this: headless does so
    /// before frame-zero recorder commit, graphical does so after refresh.
    pub(super) fn run_post_initialize(&mut self, frame: &mut MissionFrame) -> bool {
        let Self {
            world, timeline, ..
        } = self;
        let requested = frame.begin_post_initialize();
        let initialized = timeline.lifecycle.cross_post_initialize(|| {
            let application_context = world.host.application_context().clone();
            let initialized = crate::sim_timeline::run_post_initialize_stage_with_actions(
                &mut world.host.frontend,
                &mut world.host.audio,
                &mut world.host.effects,
                &application_context,
                world.host.transport.local_seat(),
                &world.assets,
                &mut world.manager.engine,
                &mut world.dev,
                frame.unapplied_post_external_actions(),
                &frame.post_commands.commands,
                requested,
            );

            initialized
        });
        frame.complete_post_initialize(initialized);
        initialized
    }
}

/// Borrows admitted at the shared post-tick RPC boundary: host effect domains,
/// shared transport, and the live engine. `Game`, `EngineManager` and the
/// aggregate `Host` are deliberately absent.
pub(super) struct PostTickRpcPhase<'a> {
    pub(super) frontend: &'a mut crate::host::HostFrontend,
    pub(super) audio: &'a mut crate::host::HostAudio,
    pub(super) effects: &'a mut crate::host::HostEffectBatches,
    pub(super) application_context: &'a crate::host::ApplicationContext,
    pub(super) transport: &'a crate::host::HostTransport,
    pub(super) engine: &'a mut Engine,
    pub(super) assets: &'a LevelAssets,
    pub(super) dev: &'a mut DevState,
}

/// Shared post-tick effect/RPC boundary. Neither driver grants access to Game,
/// EngineManager (snapshot replacement), or the aggregate Host here. Only
/// presentation/audio effect domains and shared transport access without session
/// replacement authority are admitted.
/// Recorded effects must precede new requests; taints and applied actions must
/// enter this same frame before its timeline or recording is committed.
pub(super) fn drain_post_tick_rpc(
    http: &mut crate::http_server::SessionIngress,
    timeline: &mut TimelineRuntime,
    phase: PostTickRpcPhase<'_>,
    frame: &mut MissionFrame,
) {
    let PostTickRpcPhase {
        frontend,
        audio,
        effects,
        application_context,
        transport,
        engine,
        assets,
        dev,
    } = phase;
    let pending_actions = frame.unapplied_post_external_actions();
    if !pending_actions.is_empty() {
        crate::sim_timeline::run_post_external_action_stage(
            frontend,
            audio,
            effects,
            application_context,
            transport.local_seat(),
            assets,
            engine,
            dev,
            pending_actions,
        );
        frame.mark_post_external_actions_applied();
    }
    let actions = http.drain(
        engine,
        frontend,
        transport.local_seat(),
        transport.net(),
        assets,
        &mut frame.stage_post_commands(),
    );
    timeline
        .replay
        .record_taints(http.take_pending_replay_taints());
    frame.record_applied_post_external_actions(actions);
}

/// Driver-owned policy for the common engine-tick phase.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct TickPolicy {
    pub(super) skip_tick: bool,
    pub(super) paused: bool,
}

/// Driver-owned choices at the deterministic post-tick commit boundary.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct FrameCommitPolicy {
    /// Buffered auto-replay already owns this frame's rewind slot.
    pub(super) store_rewind_commands: bool,
}

/// Coarse stages that both mission-loop implementations pass through.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) enum MissionPhase {
    Input,
    Simulation,
    Bookkeeping,
    Presentation,
}

/// Which host driver is advancing the deterministic mission timeline.
///
/// This is intentionally distinct from `CliArgs::headless`: the graphical
/// driver can suppress drawing for tooling, while the dedicated headless
/// driver has a different modal and replay-completion contract.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) enum FrameContract {
    Graphical,
    Headless,
}

/// Behavior-sensitive checkpoint emitted by the code that performs the work.
///
/// This is a process-side diagnostic contract, not deterministic engine state.
/// Tests inspect traces produced through these same execution seams instead of
/// comparing a second, hand-maintained description of the loop.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum FrameContractStage {
    NetworkIngress,
    TimelineBegin,
    InputAndMenus,
    OperationAndSave,
    SecondNetworkDrain,
    PreTickCommands,
    PausedOrRewind,
    Simulation,
    HostRpcAndTimelineCommit,
    ModalDrain,
    ManualTransactionBegin,
    RecorderCommit,
    AppEffects,
    Audio,
    Presentation,
    PostInitialize,
    Pacing,
    EarlyRestart,
    Exit,
}

#[derive(Default)]
struct FrameExecutionTrace {
    stages: Vec<FrameContractStage>,
}

impl FrameExecutionTrace {
    fn begin(&mut self, first: FrameContractStage) {
        self.stages.clear();
        self.emit(first);
    }

    fn emit(&mut self, stage: FrameContractStage) {
        assert_ne!(
            self.stages.last().copied(),
            Some(stage),
            "mission frame emitted duplicate adjacent phase {stage:?}"
        );
        self.stages.push(stage);
        tracing::trace!(?stage, "mission frame phase");
    }
}

/// The decision produced at the end of one host frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) enum FrameOutcome {
    Continue { sleep_ms: u32 },
    Exit(GameCode),
}

/// Inputs needed to turn elapsed host time into the next pacing delay.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) struct FramePacing {
    pub(super) fast_forward_requested: bool,
    pub(super) headless: bool,
    pub(super) engine_fast_forward: bool,
    pub(super) slow_motion: bool,
    /// Absolute process-uptime deadline supplied by the host, for a
    /// multiplayer client. `None` keeps the local cadence.
    pub(super) host_deadline_ms: Option<i64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
struct FrameClock {
    started_at_ms: u32,
}

impl FrameClock {
    fn new() -> Self {
        Self { started_at_ms: 0 }
    }

    fn begin(&mut self, now_ms: u32) {
        self.started_at_ms = now_ms;
    }

    fn plan(&self, now_ms: u32, pacing: FramePacing) -> u32 {
        let elapsed_ms = now_ms.saturating_sub(self.started_at_ms);
        let target_ms = if pacing.fast_forward_requested || pacing.headless {
            0
        } else if pacing.engine_fast_forward {
            1
        } else if pacing.slow_motion {
            // Original-game behavior:
            // The original game loop waits for `40 * 10` while the messenger
            // reports slow motion, and 40 ms otherwise.
            robin_engine::engine::FRAME_TIME_MS * 10
        } else {
            robin_engine::engine::FRAME_TIME_MS
        };
        let local_sleep_ms = target_ms.saturating_sub(elapsed_ms);
        pacing
            .host_deadline_ms
            .map_or(local_sleep_ms, |deadline_ms| {
                // Recheck the clock and service incoming control messages at
                // least once per tick, even when the peer is far ahead.
                (deadline_ms - i64::from(now_ms))
                    .clamp(0, i64::from(robin_engine::engine::FRAME_TIME_MS)) as u32
            })
    }
}

/// Host-frame phase state machine for one mission driver: its contract, the
/// coarse phase, the pacing clock, the diagnostic execution trace, facts
/// waiting for the next opened frame, and the restoration flag awaiting
/// process-owned lifecycle synchronization.
pub(super) struct FrameLifecycle {
    contract: FrameContract,
    phase: MissionPhase,
    clock: FrameClock,
    execution_trace: FrameExecutionTrace,
    pending_external_facts: robin_engine::engine::ExternalFacts,
    /// Actual save/replay restoration awaiting process-owned lifecycle sync.
    state_restored: bool,
}

impl FrameLifecycle {
    fn new(contract: FrameContract) -> Self {
        Self {
            contract,
            phase: MissionPhase::Presentation,
            clock: FrameClock::new(),
            execution_trace: FrameExecutionTrace::default(),
            pending_external_facts: robin_engine::engine::ExternalFacts::default(),
            state_restored: false,
        }
    }

    pub(super) fn contract(&self) -> FrameContract {
        self.contract
    }

    pub(super) fn begin_execution_trace(&mut self, stage: FrameContractStage) {
        self.execution_trace.begin(stage);
    }

    fn reset_execution_trace(&mut self) {
        self.execution_trace.stages.clear();
    }

    pub(super) fn trace(&mut self, stage: FrameContractStage) {
        self.execution_trace.emit(stage);
    }

    /// Execute the one-shot host dispatch, then record that the boundary was
    /// crossed. Both mission drivers use this seam while choosing their own
    /// presentation/recorder ordering around it.
    pub(super) fn cross_post_initialize<T>(&mut self, dispatch: impl FnOnce() -> T) -> T {
        let result = dispatch();
        self.trace(FrameContractStage::PostInitialize);
        result
    }

    #[cfg(test)]
    fn execution_trace(&self) -> &[FrameContractStage] {
        &self.execution_trace.stages
    }

    pub(super) fn queue_sound_boundary(&mut self, boundary: robin_engine::engine::SoundBoundary) {
        assert!(
            self.pending_external_facts.sound_boundary.is_none(),
            "a host frame cannot cross more than one sound boundary",
        );
        self.pending_external_facts.sound_boundary = Some(boundary);
    }

    pub(super) fn begin_simulation(&mut self) {
        self.transition(MissionPhase::Input, MissionPhase::Simulation);
    }

    /// Execute exactly one simulation-stage action between the shared phase
    /// transitions. Driver-specific pause and rewind decisions belong in the
    /// closure, while the timeline owns the ordering invariant.
    pub(super) fn run_simulation<T>(&mut self, action: impl FnOnce() -> T) -> T {
        self.begin_simulation();
        let result = action();
        self.begin_bookkeeping();
        result
    }

    pub(super) fn begin_bookkeeping(&mut self) {
        self.transition(MissionPhase::Simulation, MissionPhase::Bookkeeping);
    }

    pub(super) fn begin_presentation(&mut self) {
        self.transition(MissionPhase::Bookkeeping, MissionPhase::Presentation);
    }

    pub(super) fn plan_frame_outcome(
        &self,
        now_ms: u32,
        pacing: FramePacing,
        exit: Option<GameCode>,
    ) -> FrameOutcome {
        assert_eq!(
            self.phase,
            MissionPhase::Presentation,
            "frame outcome requested before presentation phase"
        );
        if let Some(code) = exit {
            FrameOutcome::Exit(code)
        } else {
            FrameOutcome::Continue {
                sleep_ms: self.clock.plan(now_ms, pacing),
            }
        }
    }

    pub(super) fn note_state_restored(&mut self) {
        // The mixer resolved requests against the abandoned sound queue.
        // Leave recorded facts to replay injection after restoration.
        self.pending_external_facts.sound_boundary = None;
        self.state_restored = true;
    }

    pub(super) fn take_state_restored(&mut self) -> bool {
        std::mem::take(&mut self.state_restored)
    }

    fn transition(&mut self, expected: MissionPhase, next: MissionPhase) {
        transition_phase(&mut self.phase, expected, next);
    }
}

/// The exact pre-command state captured when bootstrap admits its Restart
/// save. Keep it while persistence completes, rather than hashing a later state.
#[derive(Debug, Clone, Copy, serde::Serialize, serde::Deserialize)]
pub(super) struct BootstrapSaveBoundary {
    identity: ReplaySaveIdentity,
    marker: robin_engine::replay::ReplaySaveMarker,
}

impl BootstrapSaveBoundary {
    pub(super) fn capture(
        engine: &Engine,
        host: &Host,
        game: &Game,
        session_identity: Option<ReplaySaveIdentity>,
    ) -> Self {
        Self {
            identity: session_identity.unwrap_or_else(|| {
                GameRuntimeSnapshot::identity_of_live(engine, host, game)
                    .unwrap_or_else(|error| panic!("bootstrap save identity failed: {error:#}"))
            }),
            marker: robin_engine::replay::ReplaySaveMarker {
                state_hash: robin_engine::replay::state_hash(engine),
                timeline_frame: 0,
            },
        }
    }
}

/// Mission-lifetime timeline cursor and the owners that must follow it.
///
/// The facade owns only the authoritative lockstep cursor. Everything else
/// lives in one sub-owner per concern, reachable through accessors:
/// [`FrameLifecycle`] (phase, clock, trace, pending facts), `ReplayLifecycle`
/// (recording/playback and the dense host ordinal), `ReconstructionHistory`
/// (rewind buffer and rollback checker), `NetworkReconciliation` (pending
/// inputs and rollback hashes), and `MultiplayerSync` (admission gate, host
/// clock, rollback telemetry). Methods remaining on `TimelineRuntime` read or
/// move the cursor, or sequence two or more sub-owners in a fixed order.
///
/// This is deliberately not serializable: recorder writers, rollback
/// workers, and live network diagnostics are process resources, not game
/// state. Persisting them would create a fake/default runtime on restore.
pub(super) struct TimelineRuntime {
    /// Single authority for history, network, and replay frame identity.
    current_frame: TimelineFrame,
    lifecycle: FrameLifecycle,
    replay: ReplayLifecycle,
    history: ReconstructionHistory,
    network: NetworkReconciliation,
    multiplayer: MultiplayerSync,
}

/// Network admission state for the deterministic mission timeline.
///
mod admission;
pub(super) use admission::MultiplayerAdmission;

/// Move the cursor and drop network inputs queued before it. Shared by
/// [`TimelineRuntime::adopt_frame`] and history rebasing, which may run while
/// the replay owner is mutably borrowed.
fn adopt_cursor(
    current_frame: &mut TimelineFrame,
    network: &mut NetworkReconciliation,
    frame: TimelineFrame,
) {
    *current_frame = frame;
    network.discard_inputs_before(frame);
}

/// Reset every in-memory reconstruction of the current deterministic
/// future after a whole-state discontinuity such as save-load adoption.
///
/// Original-game loading is followed by
/// post-load resynchronization; the original game has no command journal. The Rust
/// equivalent must additionally invalidate all journals and checkpoints
/// whose future was derived from the replaced state.
fn rebase_reconstruction(
    current_frame: &mut TimelineFrame,
    network: &mut NetworkReconciliation,
    history: &mut ReconstructionHistory,
    target: TimelineFrame,
    engine: &Engine,
) {
    adopt_cursor(current_frame, network, target);
    history.adopt_snapshot(target.number(), engine);
}

impl TimelineRuntime {
    pub(super) fn new(
        replay: ReplayAndRollback,
        contract: FrameContract,
        wait_for_multiplayer_start: bool,
        local_is_host: bool,
    ) -> Self {
        // Headless replay owns save/load snapshots separately and has no rewind UI.
        let capture_history = contract != FrameContract::Headless || replay.player.is_none();
        Self {
            current_frame: TimelineFrame::ZERO,
            lifecycle: FrameLifecycle::new(contract),
            replay: ReplayLifecycle::new(
                replay.recorder,
                replay.player,
                replay.recording_control,
                replay.start_paused,
            ),
            history: ReconstructionHistory::new(
                replay.rewind_buffer,
                replay.rollback_checker,
                capture_history,
            ),
            network: NetworkReconciliation::default(),
            multiplayer: MultiplayerSync::new(wait_for_multiplayer_start, local_is_host),
        }
    }

    pub(super) fn lifecycle(&self) -> &FrameLifecycle {
        &self.lifecycle
    }

    pub(super) fn lifecycle_mut(&mut self) -> &mut FrameLifecycle {
        &mut self.lifecycle
    }

    pub(super) fn replay(&self) -> &ReplayLifecycle {
        &self.replay
    }

    pub(super) fn replay_mut(&mut self) -> &mut ReplayLifecycle {
        &mut self.replay
    }

    pub(super) fn history(&self) -> &ReconstructionHistory {
        &self.history
    }

    pub(super) fn history_mut(&mut self) -> &mut ReconstructionHistory {
        &mut self.history
    }

    pub(super) fn network(&self) -> &NetworkReconciliation {
        &self.network
    }

    pub(super) fn network_mut(&mut self) -> &mut NetworkReconciliation {
        &mut self.network
    }

    pub(super) fn multiplayer(&self) -> &MultiplayerSync {
        &self.multiplayer
    }

    pub(super) fn multiplayer_mut(&mut self) -> &mut MultiplayerSync {
        &mut self.multiplayer
    }

    /// Inject the admitted replay record, then prove it starts at the cursor.
    pub(super) fn inject_replay_input(&mut self, frame: &mut MissionFrame) {
        self.replay.inject_replay_input(frame);
        frame.assert_replay_timeline_before(self.current_frame());
    }

    /// History capture is keyed by the cursor; callers cannot choose a frame.
    pub(super) fn begin_history_frame(&mut self, frame: u32, engine: &Engine) {
        assert_eq!(
            frame,
            self.frame_number(),
            "history capture must use the authoritative timeline frame"
        );
        self.history.begin_frame(frame, engine);
    }

    pub(super) fn begin_replay_seek_history_frame(&mut self, frame: u32, engine: &Engine) {
        assert_eq!(frame, self.frame_number());
        assert!(self.replay.playback().is_some());
        self.history.begin_seek_frame(frame, engine);
    }

    /// Live input diverged from buffered history: truncate history, reset the
    /// checker, then drop hash samples derived from the abandoned future.
    pub(super) fn branch_history_at(&mut self, frame: u32) {
        self.history.buffer.truncate_future(frame);
        self.history.reset_checker();
        self.network.invalidate_after(frame);
    }

    /// Network drain rewrites history and network state together; the
    /// checker is reset only after the drain reports rewritten state.
    pub(super) fn drain_network_inputs(
        &mut self,
        host: &mut Host,
        manager: &mut EngineManager,
        assets: &mut Arc<LevelAssets>,
    ) -> Result<super::multiplayer::NetDrainResult, super::multiplayer::MultiplayerSessionError>
    {
        let result = super::multiplayer::drain_net_inputs(
            host,
            manager,
            self.frame_number(),
            &mut self.network,
            assets,
            &mut self.history.buffer,
        )?;
        if result.rewrote_sim_state {
            if result.rollback.is_some()
                || result.adopted_frame.is_some()
                || result.admission_events.iter().any(|event| {
                    matches!(
                        event,
                        MultiplayerAdmissionEvent::InitialSnapshotAdopted { .. }
                    )
                })
            {
                self.replay.record_network_correction(
                    &manager.engine,
                    result.adopted_frame.unwrap_or(self.frame_number()),
                );
            }
            self.history.reset_checker();
            super::tick::refresh_live_sound_boundary(
                &mut self.lifecycle.pending_external_facts.sound_boundary,
                &manager.engine,
                assets,
                host.audio.resolves_live_sound,
            );
        }
        Ok(result)
    }

    pub(super) const fn current_frame(&self) -> TimelineFrame {
        self.current_frame
    }

    pub(super) const fn frame_number(&self) -> u32 {
        self.current_frame.number()
    }

    /// Advance after one authoritative transaction has committed. This says
    /// nothing about whether that transaction executed an engine hourglass.
    pub(super) fn advance_frame(&mut self) -> TimelineFrame {
        self.current_frame = self.current_frame.next();
        self.current_frame
    }

    /// Reposition the authoritative cursor after snapshot adoption, load-back,
    /// or debugger rewind. Callers must have already replaced/restored Engine
    /// state at precisely this pre-transaction boundary.
    pub(super) fn adopt_frame(&mut self, frame: TimelineFrame) {
        adopt_cursor(&mut self.current_frame, &mut self.network, frame);
    }

    /// Restore the engine and every cursor/history consumer to a retained
    /// pre-transaction boundary. Session caching is controlled by the caller
    /// so hold-to-rewind can reuse reconstruction work across host frames.
    pub(super) fn restore_retained_frame(
        &mut self,
        manager: &mut EngineManager,
        assets: &LevelAssets,
        target: TimelineFrame,
    ) -> bool {
        let Some(engine) = self.history.buffer.rewind_to(assets, target.number()) else {
            return false;
        };
        let Ok(mapped_ordinal) = self.replay.seek_timeline(target) else {
            return false;
        };
        manager.engine = engine;
        self.adopt_frame(target);
        if let Some(ordinal) = mapped_ordinal {
            self.replay.ordinal = ordinal;
        }
        self.history.finish_restore(target.number());
        true
    }

    /// See [`rebase_reconstruction`].
    fn reset_reconstruction_history(&mut self, target: TimelineFrame, engine: &Engine) {
        rebase_reconstruction(
            &mut self.current_frame,
            &mut self.network,
            &mut self.history,
            target,
            engine,
        );
    }

    /// Called by the host operation that publishes a replacement snapshot and
    /// resets the transport ready barrier. A spontaneous BeginSim is still an
    /// error; only this explicitly adopted frame can release the new gate.
    ///
    /// Sequences admission (at the cursor), network prediction and host clock.
    pub(super) fn begin_synchronized_step_resync(&mut self) {
        assert!(
            matches!(
                self.multiplayer.admission,
                MultiplayerAdmission::Running
                    | MultiplayerAdmission::HostWaitingForResyncBegin { .. }
            ),
            "host resynchronization requested outside a running/adopting session"
        );
        self.multiplayer.admission = MultiplayerAdmission::HostWaitingForResyncBegin {
            snapshot_frame: self.frame_number(),
        };
        self.network.abandon_prediction();
        self.multiplayer.timing.reset_for_resynchronization();
    }

    /// Per event, discard the network hash samples and host clock sample that
    /// the event invalidates before the admission transition is applied.
    pub(super) fn apply_multiplayer_admission_events(
        &mut self,
        events: &[MultiplayerAdmissionEvent],
    ) -> Result<(), super::multiplayer::MultiplayerSessionError> {
        for event in events {
            if matches!(event, MultiplayerAdmissionEvent::HostResynchronizing { .. }) {
                self.network.clear_hashes();
                self.multiplayer.timing.reset_for_resynchronization();
            }
            if matches!(
                event,
                MultiplayerAdmissionEvent::Disconnected
                    | MultiplayerAdmissionEvent::InitialSnapshotAdopted { .. }
            ) {
                self.network.clear_local_hashes();
                self.multiplayer.timing.clear_schedule();
            }
            self.multiplayer.admission.apply(*event)?;
        }
        Ok(())
    }

    pub(super) fn admission_error(
        &self,
        error: robin_engine::engine::FrameAdvanceError,
    ) -> MissionError {
        if self.replay.playback().is_some() {
            MissionError::replay(format!(
                "replay frame {} rejected: {error}",
                self.replay.ordinal.number()
            ))
        } else {
            MissionError::frame(format!(
                "simulation frame {} rejected: {error}",
                self.frame_number()
            ))
        }
    }

    /// Capture timeline state into an already-created driver frame.
    ///
    /// Graphical networking can append current-frame inputs before this
    /// boundary; true headless creates an empty frame and opens it directly.
    pub(super) fn open_frame(&mut self, frame: &mut MissionFrame, engine: &Engine) {
        #[cfg(not(target_arch = "wasm32"))]
        crate::diagnostic_context::frame(self.frame_number());
        frame.bind_timeline(self.current_frame());
        assert!(
            frame.external_facts.is_empty(),
            "timeline facts must be attached before replay/rewind input adoption",
        );
        frame.external_facts = std::mem::take(&mut self.lifecycle.pending_external_facts);
        frame.recorder_hash = self.begin_frame(frame.started_at_ms, engine);
        self.lifecycle.trace(FrameContractStage::TimelineBegin);
    }

    /// A second ingress drain may reconstruct or replace the open frame.
    /// Rebind snapshot jumps and reopen capture at the final pre-command state,
    /// preserving this host iteration's commands, facts, clock and ordinal.
    pub(super) fn reopen_after_pre_tick_network_correction(
        &mut self,
        frame: &mut MissionFrame,
        engine: &Engine,
        adopted_frame: Option<u32>,
    ) {
        assert_eq!(
            self.lifecycle.phase,
            MissionPhase::Input,
            "network correction must precede simulation"
        );
        assert!(
            frame.timeline_before.is_some(),
            "network correction requires an already-open frame"
        );
        assert!(
            frame.timeline_after.is_none(),
            "cannot reopen an already committed frame"
        );
        if let Some(adopted) = adopted_frame {
            assert_eq!(adopted, self.frame_number());
            frame.rebind_timeline_after_discontinuity(self.current_frame());
        } else {
            assert_eq!(
                frame.timeline_before,
                Some(self.current_frame()),
                "late-input rollback must reconstruct the already-open frame"
            );
        }
        self.history.begin_frame(self.frame_number(), engine);
        // Recording samples the final pre-command state, not the speculative
        // state captured before the late input arrived. Do not call open_frame:
        // it would bind twice and consume external facts a second time.
        frame.recorder_hash = self.replay.recorder_hash(engine);
    }

    /// Start the input phase and capture the shared pre-command snapshots.
    ///
    /// `begin_frame` intentionally permits replacing any previous phase:
    /// native event handlers can restart the outer loop before simulation,
    /// abandoning that host frame exactly as the old loop did.
    pub(super) fn begin_frame(&mut self, now_ms: u32, engine: &Engine) -> Option<u64> {
        if let Some(ordinal) = self.replay.next_ordinal() {
            self.replay.ordinal = ReplayFrameOrdinal::from_wire(ordinal);
        }
        self.lifecycle.phase = MissionPhase::Input;
        self.lifecycle.clock.begin(now_ms);
        self.multiplayer.timing.begin_host_frame();
        let current_frame = self.frame_number();
        self.history.begin_frame(current_frame, engine);

        let recorder_hash = self.replay.recorder_hash(engine);
        if let Some(player) = self.replay.playback()
            && !player.is_finished()
        {
            let frame = player.current_frame();
            assert_eq!(
                frame,
                self.replay.ordinal.number(),
                "replay player cursor diverged from timeline-owned host ordinal"
            );
            let is_terminal_frame = frame + 1 >= player.total_frames();
            let restore = player.load_back_for_frame(frame).is_some();
            if !is_terminal_frame
                && !restore
                && let Some(expected) = player.hash_for_frame(frame)
            {
                let actual = robin_engine::replay::state_hash(engine);
                if actual != expected {
                    tracing::error!(
                        "Replay desync at frame {frame}: expected {expected:016x}, got {actual:016x}"
                    );
                } else {
                    tracing::debug!("Replay hash OK @ frame {frame}: {actual:016x}");
                }
            }
        }
        recorder_hash
    }

    /// Commit rollback and rewind history for a frame already admitted by its
    /// driver.
    ///
    /// Pause/rewind admission and recorder ordering remain driver concerns.
    /// Once admitted, rollback verification and rewind history are one owner
    /// boundary. Graphical cursor admission occurs before manual debugger
    /// steps; headless admission occurs here immediately afterward.
    pub(super) fn commit_simulation_history(
        &mut self,
        manager: &mut EngineManager,
        frame: &MissionFrame,
        policy: FrameCommitPolicy,
    ) {
        assert!(
            matches!(
                self.lifecycle.phase,
                MissionPhase::Bookkeeping | MissionPhase::Presentation
            ),
            "simulation commit requested outside bookkeeping/presentation phase"
        );
        if policy.store_rewind_commands {
            self.history
                .commit(frame.authoritative_input(), &manager.engine);
        }
    }

    pub(super) fn commit_paused_history(&mut self, frame: &MissionFrame) {
        let transition = frame.timeline_transition();
        assert_eq!(transition.before, transition.after);
        self.history
            .commit_paused(transition.before.number(), frame.authoritative_input());
    }

    pub(super) fn replay_buffered_paused_inputs(
        &self,
        engine: &mut Engine,
        assets: &LevelAssets,
        boundary: u32,
    ) {
        robin_engine::sim_timeline::replay_paused_inputs(
            engine,
            assets,
            self.history.buffer.paused_inputs_for(boundary),
        )
        .expect("buffered paused input admission failed");
    }

    /// React to a completed in-mission save or load on the live side,
    /// keeping the recording one linear timeline.
    ///
    /// Saves are replay-only ([`ReplayLifecycle::note_save_written`]). A load
    /// marks the lifecycle restored, then lets the replay owner record it
    /// while rebasing cursor, network inputs and rewind history (the buffered
    /// timeline no longer describes the engine's future) at the exact point
    /// of its sequence where the reset belongs.
    pub(super) fn restore_bootstrap_replay(
        &mut self,
        recording_index: &crate::mission_replays::RecordingIndex,
        event: crate::main_entry::SaveLoadEvent,
        engine: &Engine,
    ) {
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(self.current_frame());
        self.note_save_load_event(recording_index, event, &mut frame, engine);
    }

    pub(super) fn note_save_load_event(
        &mut self,
        recording_index: &crate::mission_replays::RecordingIndex,
        event: crate::main_entry::SaveLoadEvent,
        frame: &mut MissionFrame,
        engine: &Engine,
    ) {
        match event {
            crate::main_entry::SaveLoadEvent::SaveWritten { identity } => {
                self.replay
                    .note_save_written(identity, self.current_frame, frame, engine);
            }
            crate::main_entry::SaveLoadEvent::LoadApplied {
                snapshot,
                identity,
                is_continue,
            } => {
                self.lifecycle.note_state_restored();
                // open_frame may already have moved the previous boundary here.
                frame.external_facts.sound_boundary = None;
                let Self {
                    current_frame,
                    replay,
                    history,
                    network,
                    ..
                } = self;
                let current = *current_frame;
                replay.note_load_applied(
                    snapshot,
                    identity,
                    is_continue,
                    current,
                    recording::RestoreBoundary {
                        recording_index,
                        frame,
                        engine,
                    },
                    |target| rebase_reconstruction(current_frame, network, history, target, engine),
                );
            }
        }
    }

    /// Apply recorded save/load timeline events at the current playback
    /// frame's pre-command boundary, before that frame's commands are
    /// injected.
    ///
    /// Save markers pin a complete in-memory save payload (verified against
    /// the recorded engine-state hash); load-back records apply that payload
    /// through the normal engine/host/game restoration path.
    pub(super) fn apply_playback_timeline_events(
        &mut self,
        host: &mut Host,
        game: &mut Game,
        manager: &mut EngineManager,
        assets: &LevelAssets,
    ) -> Result<(), MissionError> {
        let adopted_timeline = self.replay.apply_playback_boundary(
            self.current_frame,
            &mut self.history.buffer,
            host,
            game,
            manager,
            assets,
        )?;
        if let Some(target) = adopted_timeline {
            self.lifecycle.note_state_restored();
            // The boundary helper resets rewind itself because debugger-step
            // callers use it directly. TimelineRuntime additionally rebases
            // every reconstruction consumer on the adopted pre-tick state.
            self.reset_reconstruction_history(target, &manager.engine);
        }
        Ok(())
    }

    /// Rebuild ordinal seeks from the immutable mission start. Simulation-frame
    /// rewind history is intentionally discarded on each save load and cannot
    /// identify an abandoned branch.
    pub(super) fn rewind_replay_to_start(
        &mut self,
        manager: &mut EngineManager,
        host: &mut Host,
        game: &mut Game,
        assets: &LevelAssets,
    ) -> Result<(), MissionError> {
        self.replay.restore_initial(manager, host, game, assets)?;
        self.replay.ordinal = ReplayFrameOrdinal::ZERO;
        self.reset_reconstruction_history(TimelineFrame::ZERO, &manager.engine);
        self.lifecycle.note_state_restored();
        self.replay.finished_logged = false;
        Ok(())
    }

    pub(super) fn restore_replay_checkpoint(
        &mut self,
        target: u32,
        manager: &mut EngineManager,
        host: &mut Host,
        game: &mut Game,
        assets: &LevelAssets,
        modals: Option<&mut super::session_policy::SessionModalScheduler>,
    ) -> Result<bool, MissionError> {
        self.replay.prepare_seek_cache(host, game, manager)?;
        let Some(timeline) = self
            .replay
            .restore_seek_checkpoint(target, manager, host, game, assets, modals)?
        else {
            return Ok(false);
        };
        self.reset_reconstruction_history(timeline, &manager.engine);
        self.lifecycle.note_state_restored();
        Ok(true)
    }

    /// Manual ticks have their own recorder transaction without restarting the
    /// enclosing driver's clock or phase. The caller must first finalize the
    /// ordinary host frame, including its post-refresh contributions.
    pub(super) fn open_manual_frame(
        &mut self,
        engine: &Engine,
        fresh_live_input: bool,
    ) -> MissionFrame {
        self.lifecycle
            .trace(FrameContractStage::ManualTransactionBegin);
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(self.current_frame());
        if fresh_live_input {
            frame.external_facts = std::mem::take(&mut self.lifecycle.pending_external_facts);
        }
        frame.recorder_hash = self.replay.recorder_hash(engine);
        frame
    }

    /// A step request may dismiss an already-open modal before its first
    /// tick (including a zero-tick request). Keep that host-only boundary in
    /// the dense stream without inventing an engine tick or consuming facts
    /// intended for the next simulation transaction.
    pub(super) fn record_manual_host_controls(
        &mut self,
        engine: &Engine,
        controls: Vec<PlayerCommand>,
    ) {
        if controls.is_empty()
            || !self.replay.is_recording()
            || self.replay.playback().is_some()
            || self.frame_number() < self.history.buffer.next_record_frame()
        {
            return;
        }
        self.lifecycle
            .trace(FrameContractStage::ManualTransactionBegin);
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(self.current_frame());
        frame.host_controls_only();
        frame.modal_dismissals = controls;
        frame.recorder_hash = self
            .replay
            .ordinal
            .number()
            .is_multiple_of(25)
            .then(|| robin_engine::replay::state_hash(engine));
        self.replay.begin_recording(&mut frame, true);
        frame.commit_timeline_after(self.current_frame());
        self.finish_recording(&mut frame);
    }

    /// Close the recorder frame opened by `ReplayLifecycle::begin_recording`.
    ///
    /// Normal presentation and emergency modal exits call this same owner
    /// method. Inactive frames (rewind, buffered replay, or no recorder)
    /// do not call `end_frame`, but they still cross this finalization boundary;
    /// closing an already-finished frame is a lifecycle bug.
    ///
    /// Sequences the replay write and ordinal advance before the lifecycle's
    /// `RecorderCommit` trace.
    pub(super) fn finish_recording(&mut self, frame: &mut MissionFrame) {
        let mut consumed_record = frame.replay_record_consumed;
        if frame.close_recording() {
            let transition = frame.timeline_transition();
            let input = frame.authoritative_input();
            let host_controls = std::mem::take(&mut frame.modal_dismissals)
                .into_iter()
                .map(|command| match command {
                    PlayerCommand::ModalDismiss { kind, result } => {
                        robin_engine::replay::ReplayHostControl::ModalDismiss {
                            modal: kind,
                            result,
                        }
                    }
                    other => panic!("non-modal host control reached replay recorder: {other:?}"),
                })
                .collect();
            if self.replay.write_frame(
                self.replay.ordinal,
                transition.before,
                transition.after,
                input,
                host_controls,
                frame.recorder_hash,
            ) {
                consumed_record = true;
            }
        }
        if consumed_record {
            let transition = frame.timeline_transition();
            if let Some(expected) = frame.replay_timeline_transition {
                assert_eq!(transition, expected, "replay timeline transition diverged");
            }
            tracing::trace!(
                replay_ordinal = self.replay.ordinal.number(),
                timeline_before = transition.before.number(),
                timeline_after = transition.after.number(),
                "replay host record committed"
            );
            self.replay.ordinal.advance();
        }
        self.lifecycle.trace(FrameContractStage::RecorderCommit);
    }
}

/// Apply the recorded save/load timeline events at the playback cursor's
/// pre-command boundary.
///
/// A save marker pins the complete current runtime save state (verified
/// against the recorded engine hash). A load-back restores it through the
/// normal load path, applies slot-specific post-load synchronization, and
/// resets rewind history, which no longer describes the engine's future.
#[cfg(test)]
pub(super) fn apply_replay_timeline_events_at_boundary(
    player: &ReplayPlayer,
    current_timeline: TimelineFrame,
    pinned_saves: &mut BTreeMap<u32, CompressedGameRuntimeSnapshot>,
    rewind_buffer: &mut RewindBuffer,
    host: &mut Host,
    game: &mut Game,
    manager: &mut EngineManager,
    assets: &LevelAssets,
) -> Result<Option<TimelineFrame>, MissionError> {
    apply_replay_timeline_events_with_hash_policy(
        player,
        current_timeline,
        pinned_saves,
        rewind_buffer,
        host,
        game,
        manager,
        assets,
        true,
    )
}

/// Upgrade workers recompute marker hashes while retaining normal timeline and
/// snapshot validation. Ordinary playback always verifies recorded hashes.
pub(super) fn apply_replay_timeline_events_with_hash_policy(
    player: &ReplayPlayer,
    current_timeline: TimelineFrame,
    pinned_saves: &mut BTreeMap<u32, CompressedGameRuntimeSnapshot>,
    rewind_buffer: &mut RewindBuffer,
    host: &mut Host,
    game: &mut Game,
    manager: &mut EngineManager,
    assets: &LevelAssets,
    verify_marker_hash: bool,
) -> Result<Option<TimelineFrame>, MissionError> {
    let frame = player.current_frame();
    let mut adopted_timeline = None;
    if let Some(marker) = player.save_marker_for_frame(frame) {
        if current_timeline.number() != marker.timeline_frame {
            return Err(MissionError::replay(format!(
                "replay save marker at ordinal {frame} belongs to timeline {}, current timeline is {}",
                marker.timeline_frame,
                current_timeline.number()
            )));
        }
        let actual = robin_engine::replay::state_hash(&manager.engine);
        if verify_marker_hash && actual != marker.state_hash {
            let hint = if frame == 0 && player.header().sim_config.coop.players > 1 {
                ". The host nickname affects the initial state. If the host set one, retry with --mp-nickname \"<original host nickname>\"."
            } else {
                ""
            };
            return Err(MissionError::replay(format!(
                "replay save-marker desync at frame {frame}: \
                 expected {:016x}, got {actual:016x}{hint}",
                marker.state_hash
            )));
        }
        pinned_saves.insert(
            frame,
            CompressedGameRuntimeSnapshot::capture(&manager.engine, host, game).map_err(|error| {
                MissionError::replay(format!(
                    "replay save marker at ordinal {frame} could not pin save payload: {error:#}"
                ))
            })?,
        );
        tracing::info!(frame, "replay playback: pinned save state");
    }
    if let Some(load_back) = player.load_back_for_frame(frame) {
        if let Some(snapshot) = &load_back.snapshot {
            if snapshot.kind == robin_engine::replay::ReplaySnapshotKind::NetworkEngine {
                let decoded =
                    Engine::decode_native_snapshot(&snapshot.payload).map_err(|error| {
                        MissionError::replay(format!(
                            "invalid network snapshot at frame {frame}: {error}"
                        ))
                    })?;
                manager.engine =
                    Engine::adopt_authoritative_snapshot(decoded, assets).map_err(|error| {
                        MissionError::replay(format!(
                            "network snapshot at frame {frame} is incompatible: {error}"
                        ))
                    })?;
            } else {
                let save: crate::save_file::GameSaveFile =
                    serde_json::from_slice(&snapshot.payload).map_err(|error| {
                        MissionError::replay(format!(
                            "invalid embedded save at frame {frame}: {error}"
                        ))
                    })?;
                save.validate_current_schema().map_err(|error| {
                    MissionError::replay(format!("invalid embedded save: {error:#}"))
                })?;
                save.engine
                    .campaign()
                    .validate_history_schema()
                    .map_err(|error| {
                        MissionError::replay(format!("invalid embedded save campaign: {error}"))
                    })?;
                if save.header.mission_assets != player.header().mission_assets {
                    return Err(MissionError::replay(format!(
                        "embedded save at frame {frame} requires different mission assets"
                    )));
                }
                save.apply_to_with_game(&mut manager.engine, host, game, assets)
                    .map_err(|error| {
                        MissionError::replay(format!(
                            "embedded save restore at frame {frame} failed: {error}"
                        ))
                    })?;
                game.apply_post_load_sync(load_back.is_continue);
                game.post_load_resolution_resync();
            }
            *rewind_buffer = RewindBuffer::new();
            if let Some(expected) = player.hash_for_frame(frame) {
                let actual = robin_engine::replay::state_hash(&manager.engine);
                if actual != expected {
                    return Err(MissionError::replay(format!(
                        "replay embedded-save desync at frame {frame}: expected {expected:016x}, got {actual:016x}"
                    )));
                }
            }
            return Ok(Some(TimelineFrame::from_wire(snapshot.timeline_frame)));
        }
        let pinned = pinned_saves
            .get(&load_back.to_frame)
            .cloned()
            .ok_or_else(|| {
                MissionError::replay(format!(
                    "replay load-back at frame {frame} targets frame {}, \
                 but no save state was pinned there (corrupt recording?)",
                    load_back.to_frame
                ))
            })?;
        pinned
            .apply_to_with_game(&mut manager.engine, host, game, assets)
            .map_err(|error| {
                MissionError::replay(format!(
                    "replay load-back at frame {frame} could not restore marker \
                     frame {}: {error}",
                    load_back.to_frame
                ))
            })?;
        adopted_timeline = Some(TimelineFrame::from_wire(
            player
                .save_marker_for_frame(load_back.to_frame)
                .expect("validated load-back target marker")
                .timeline_frame,
        ));
        game.apply_post_load_sync(load_back.is_continue);
        game.post_load_resolution_resync();
        let restored_hash = robin_engine::replay::state_hash(&manager.engine);
        if let Some(expected) = player.hash_for_frame(frame)
            && restored_hash != expected
        {
            return Err(MissionError::replay(format!(
                "Replay desync after save restore at frame {frame}: expected {expected:016x}, got {restored_hash:016x}"
            )));
        }
        *rewind_buffer = RewindBuffer::new();
        tracing::info!(
            frame,
            to_frame = load_back.to_frame,
            state_hash = format_args!("{restored_hash:016x}"),
            "replay playback: jumped back to saved state"
        );
    }
    Ok(adopted_timeline)
}

fn transition_phase(phase: &mut MissionPhase, expected: MissionPhase, next: MissionPhase) {
    assert_eq!(
        *phase, expected,
        "invalid mission frame phase transition: {:?} -> {:?}",
        *phase, next
    );
    *phase = next;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn command_batches_cannot_edit_previously_admitted_inputs() {
        let mut frame = MissionFrame::new(0);
        frame.stage_commands().push(PlayerCommand::CrouchDown);
        {
            let mut batch = frame.stage_commands();
            assert!(
                batch.is_empty(),
                "producers never receive the existing journal"
            );
            batch.push(PlayerCommand::SetLockAlt(false));
            batch.commands.clear();
            batch.push(PlayerCommand::SetLockAlt(true));
        }
        frame
            .stage_post_commands()
            .push(PlayerCommand::QuitMissionRequested);
        drop(frame.stage_commands());
        assert_eq!(frame.commands().len(), 2);
        assert!(matches!(
            frame.commands()[0].command,
            PlayerCommand::CrouchDown
        ));
        assert!(matches!(
            frame.commands()[1].command,
            PlayerCommand::SetLockAlt(true)
        ));
        assert_eq!(frame.post_commands().len(), 1);
        frame.discard_commands();
        assert!(frame.commands().is_empty());
        assert_eq!(frame.post_commands().len(), 1, "discard is phase-specific");
    }

    #[test]
    fn appended_actions_preserve_applied_prefix_and_drain_once() {
        use robin_engine::engine::ExternalAction;
        let action = |ares| ExternalAction::ReplaceCampaign {
            campaign: robin_engine::campaign::Campaign {
                ares,
                ..Default::default()
            },
        };
        let mut frame = MissionFrame::new(0);
        frame.record_applied_post_external_actions(vec![action(1)]);
        {
            let mut batch = frame.stage_post_external_actions();
            batch.push(action(2));
            batch.clear();
            batch.push(action(3));
        }
        assert_eq!(frame.post_external_actions_applied, 1);
        assert_eq!(frame.unapplied_post_external_actions().len(), 1);
        assert!(matches!(frame.unapplied_post_external_actions()[0],
            ExternalAction::ReplaceCampaign { ref campaign } if campaign.ares == 3));
        frame.mark_post_external_actions_applied();
        frame.mark_post_external_actions_applied();
        assert!(frame.unapplied_post_external_actions().is_empty());
        frame.record_applied_post_external_actions(vec![action(4)]);
        assert!(frame.unapplied_post_external_actions().is_empty());
        assert_eq!(frame.authoritative_input().post_external_actions.len(), 3);

        frame.reset_after_terminal_restore(42);
        assert!(frame.authoritative_input().post_external_actions.is_empty());
        frame.stage_post_external_actions().push(action(5));
        assert_eq!(frame.unapplied_post_external_actions().len(), 1);
        assert_eq!(frame.recorder_hash, Some(42));
        assert_eq!(frame.recorder_state, RecorderFrameState::Inactive);
    }

    #[test]
    fn append_authority_is_diagnostic_only() {
        let mut frame = MissionFrame::new(0);
        let value = serde_json::to_value(frame.stage_commands()).unwrap();
        assert!(serde_json::from_value::<FrameCommandBatch<'_>>(value).is_err());
        let value = serde_json::to_value(frame.stage_external_actions()).unwrap();
        assert!(serde_json::from_value::<FrameActionBatch<'_>>(value).is_err());
    }

    #[test]
    fn post_tick_effects_preserve_recorded_order_and_are_not_reapplied() {
        use robin_engine::engine::{ExternalAction, SimulationFrameInput};

        let mut assets = LevelAssets::new();
        let mut engine = Engine::new_for_test_with_level_size(
            1024.0,
            768.0,
            Default::default(),
            &mut assets,
            4096.0,
            4096.0,
        )
        .unwrap();
        let mut host = Host::default();
        let application_context = host.application_context().clone();
        let mut dev = DevState::default();
        let mut http = crate::http_server::SessionIngress::detached_for_test();
        let mut timeline = TimelineRuntime::new(
            super::super::replay_init::ReplayAndRollback {
                recording_control: Arc::new(crate::replay_service::ReplayService::default())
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
        let mut frame = MissionFrame::new(0);
        let replace_campaign = |ares| ExternalAction::ReplaceCampaign {
            campaign: robin_engine::campaign::Campaign {
                ares,
                ..Default::default()
            },
        };
        frame.post_external_actions = vec![replace_campaign(3), replace_campaign(7)];
        drain_post_tick_rpc(
            &mut http,
            &mut timeline,
            PostTickRpcPhase {
                frontend: &mut host.frontend,
                audio: &mut host.audio,
                effects: &mut host.effects,
                application_context: &application_context,
                transport: &host.transport,
                engine: &mut engine,
                assets: &assets,
                dev: &mut dev,
            },
            &mut frame,
        );
        assert_eq!(
            engine.campaign().ares,
            7,
            "recorded actions retain FIFO order"
        );
        assert_eq!(
            dev.noise_display_start_radius, 14,
            "both effect batches run, even when empty"
        );
        assert!(frame.unapplied_post_external_actions().is_empty());
        assert_eq!(
            frame.post_external_actions.len(),
            2,
            "journal keeps each recorded action once"
        );

        engine
            .advance_frame(
                &assets,
                SimulationFrameInput::no_hourglass()
                    .with_post_external_actions(vec![replace_campaign(9)]),
            )
            .unwrap();
        drain_post_tick_rpc(
            &mut http,
            &mut timeline,
            PostTickRpcPhase {
                frontend: &mut host.frontend,
                audio: &mut host.audio,
                effects: &mut host.effects,
                application_context: &application_context,
                transport: &host.transport,
                engine: &mut engine,
                assets: &assets,
                dev: &mut dev,
            },
            &mut frame,
        );
        assert_eq!(
            engine.campaign().ares,
            9,
            "a second drain cannot replay old actions"
        );
        assert_eq!(
            dev.noise_display_start_radius, 14,
            "a second drain cannot replay old effects"
        );
        assert_eq!(frame.post_external_actions.len(), 2);
    }

    #[test]
    fn input_and_presentation_capabilities_preserve_simulation_until_command_admission() {
        let mut assets = LevelAssets::new();
        let engine = Engine::new_for_test_with_level_size(
            1024.0,
            768.0,
            Default::default(),
            &mut assets,
            4096.0,
            4096.0,
        )
        .expect("capability fixture engine");
        let original = robin_engine::replay::state_hash(&engine);
        let mut world = MissionWorld::new(
            Host::scratch(1024.0, 768.0),
            Game::default(),
            EngineManager::new(engine),
            Arc::new(assets),
            DevState::default(),
        );
        let mut frame = MissionFrame::new(17);
        {
            let MissionInputPhase {
                host,
                game,
                engine,
                mut commands,
                ..
            } = world.input_phase(&mut frame);
            super::super::mouse_input::dispatch_corner_button_left_click(
                crate::corner_hud::CornerButton::Sight,
                engine,
                game,
                host,
                &mut commands,
            );
            assert_eq!(robin_engine::replay::state_hash(engine), original);
        }
        assert_eq!(frame.commands.commands.len(), 1);
        assert!(matches!(
            frame.commands.commands[0].command,
            PlayerCommand::SetLockAlt(true)
        ));
        {
            let mut phase = world.post_tick_input_phase(&mut frame);
            phase
                .external_actions
                .push(robin_engine::engine::ExternalAction::Native {
                    name: "post-tick cursor fixture".into(),
                    args: Vec::new(),
                    this_actor: None,
                });
            assert_eq!(robin_engine::replay::state_hash(phase.engine), original);
        }
        assert_eq!(frame.commands.commands.len(), 1);
        assert!(frame.external_actions.is_empty());
        assert_eq!(frame.post_commands.commands.len(), 0);
        assert_eq!(frame.post_external_actions.len(), 1);
        {
            let phase = world.audio_phase();
            phase.audio.sound.set_listen_point(
                phase.viewport.sound_listen_point(),
                phase.viewport.zoom_factor,
            );
            assert_eq!(robin_engine::replay::state_hash(phase.engine), original);
        }
        {
            let MissionPresentationPhase {
                host, game, engine, ..
            } = world.presentation_phase();
            host.frontend.presentation.draw_order = engine.compute_display_order();
            game.display_message("presentation only".into(), 2);
            assert_eq!(robin_engine::replay::state_hash(engine), original);
        }
        assert_eq!(
            robin_engine::replay::state_hash(&world.view().manager.engine),
            original
        );
    }

    fn test_mission_assets(mission: &str) -> robin_engine::mission_assets::MissionAssetDescriptor {
        robin_engine::mission_assets::MissionAssetDescriptor::built_in(mission, mission, mission)
            .expect("valid built-in test mission descriptor")
    }

    fn timeline_for_trace_test(contract: FrameContract) -> TimelineRuntime {
        timeline_for_trace_test_with_control(
            contract,
            Arc::new(crate::replay_service::ReplayService::default()).recording(),
        )
    }

    fn timeline_for_trace_test_with_control(
        contract: FrameContract,
        recording_control: crate::replay_service::ReplayRecordingControl,
    ) -> TimelineRuntime {
        TimelineRuntime::new(
            ReplayAndRollback {
                recording_control,
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            contract,
            false,
            true,
        )
    }

    fn multiplayer_timeline(local_is_host: bool) -> TimelineRuntime {
        TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: Arc::new(crate::replay_service::ReplayService::default())
                    .recording(),
                recorder: None,
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Headless,
            true,
            local_is_host,
        )
    }

    #[test]
    fn terminal_apply_quit_is_eof_for_local_and_echoed_multiplayer_admission() {
        for echoed_multiplayer_command in [false, true] {
            let replay = tempfile::NamedTempFile::new().unwrap();
            let path = replay.path().to_string_lossy().into_owned();
            drop(replay);
            let recorder = ReplayRecorder::new(
                &path,
                "H01".to_owned(),
                test_mission_assets("H01"),
                7,
                robin_engine::engine::SimConfig::default(),
                &robin_engine::campaign::Campaign::default(),
            )
            .unwrap();
            let recorder = crate::replay_recording::SharedReplayRecorder::from(recorder);
            let mut timeline = TimelineRuntime::new(
                ReplayAndRollback {
                    recording_control: Arc::new(crate::replay_service::ReplayService::default())
                        .recording(),
                    recorder: Some(recorder.clone()),
                    player: None,
                    rollback_checker: None,
                    rewind_buffer: RewindBuffer::new(),
                    start_paused: false,
                },
                FrameContract::Graphical,
                false,
                true,
            );

            let mut terminal = MissionFrame::new(0);
            terminal.bind_timeline(timeline.current_frame());
            let command = PlayerCommand::ApplyQuitMissionUpdates {
                exit_code: GameCode::LevelSucceeded,
                difficulty: Default::default(),
                completed_at_unix_seconds: Some(1),
                campaign_run_nonce: Some(2),
            };
            if echoed_multiplayer_command {
                terminal.commands.push(command);
            } else {
                terminal.post_commands.push(command);
            }
            timeline.replay_mut().begin_recording(&mut terminal, true);
            let after = timeline.advance_frame();
            terminal.commit_timeline_after(after);
            timeline.finish_recording(&mut terminal);
            assert!(timeline.replay_mut().seal_terminal_recording(&terminal));
            assert!(!timeline.replay().is_recording());
            assert!(!recorder.write_frame(1, 1, 1, Default::default(), Vec::new(), None));

            // Narrative UI continues for more outer frames, but sealing makes
            // it impossible for a modal dismissal (or any other host input)
            // to extend the artifact beyond the terminal command.
            timeline
                .lifecycle_mut()
                .begin_execution_trace(FrameContractStage::NetworkIngress);
            let mut debrief = MissionFrame::new(1);
            debrief.bind_timeline(timeline.current_frame());
            debrief.modal_dismissals.push(PlayerCommand::ModalDismiss {
                kind: robin_engine::player_command::ModalKind::MissionState {
                    kind: robin_engine::player_command::MissionStateModalKind::EndState {
                        won: true,
                    },
                },
                result: robin_engine::player_command::DialogResult::Completed,
            });
            timeline.replay_mut().begin_recording(&mut debrief, true);
            debrief.commit_timeline_after(timeline.current_frame());
            timeline.finish_recording(&mut debrief);
            drop(timeline);

            let replay = robin_engine::replay::ReplayData::from_file(&path).unwrap();
            assert_eq!(replay.frame_count(), 1);
            let final_frame = replay.frame(0).unwrap();
            let terminal_commands = final_frame
                .input
                .commands
                .iter()
                .chain(final_frame.input.post_commands.iter())
                .filter(|command| {
                    matches!(
                        &command.player_input().command,
                        PlayerCommand::ApplyQuitMissionUpdates { .. }
                    )
                })
                .count();
            assert_eq!(terminal_commands, 1);
        }
    }

    #[test]
    fn nonterminal_record_does_not_seal_recorder() {
        let mut timeline = timeline_for_trace_test(FrameContract::Graphical);
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(timeline.current_frame());
        frame.commit_timeline_after(timeline.current_frame());
        frame.recorder_state = RecorderFrameState::Finished;

        assert!(!timeline.replay_mut().seal_terminal_recording(&frame));
    }

    #[test]
    fn bootstrap_marker_requires_a_completed_restart_save() {
        let directory = tempfile::tempdir().unwrap();
        let (engine, _assets) = robin_engine::test_support::fresh_engine_sized(1024.0, 768.0);
        let host = Host::scratch(1024.0, 768.0);
        let game = Game::default();
        for restart_save_started in [false, true] {
            let path = directory
                .path()
                .join(format!("{restart_save_started}.rhrec.jsonl"));
            let recorder = ReplayRecorder::new(
                path.to_str().unwrap(),
                "bootstrap".into(),
                test_mission_assets("bootstrap"),
                0,
                robin_engine::engine::SimConfig::default(),
                engine.campaign(),
            )
            .unwrap();
            let mut timeline = timeline_for_trace_test(FrameContract::Graphical);
            timeline.replay_mut().install_test_recorder(recorder);
            timeline.replay_mut().register_bootstrap(
                restart_save_started
                    .then(|| BootstrapSaveBoundary::capture(&engine, &host, &game, None)),
            );
            if restart_save_started {
                let identity =
                    GameRuntimeSnapshot::identity_of_live(&engine, &host, &game).unwrap();
                assert_eq!(
                    timeline.replay.saved_frame(identity),
                    Some((ReplayFrameOrdinal::ZERO, TimelineFrame::ZERO)),
                );
            } else {
                assert!(timeline.replay.saved_frame_count() == 0);
            }
            // Metadata is valid only beside an authoritative recorded frame.
            assert!(timeline.replay.write_frame(
                ReplayFrameOrdinal::ZERO,
                TimelineFrame::ZERO,
                TimelineFrame::from_wire(1),
                robin_engine::engine::SimulationFrameInput::new(Vec::new()).with_hourglass(true),
                Vec::new(),
                None,
            ));
            drop(timeline);
            let replay =
                robin_engine::replay::ReplayData::from_file(path.to_str().unwrap()).unwrap();
            assert_eq!(
                replay.save_marker_for_frame(0),
                restart_save_started.then(|| robin_engine::replay::ReplaySaveMarker {
                    state_hash: robin_engine::replay::state_hash(&engine),
                    timeline_frame: 0,
                }),
            );
        }
    }

    #[test]
    fn terminal_restart_exports_new_attempt_and_replays_its_restore_boundary() {
        let service = Arc::new(crate::replay_service::ReplayService::default());
        let mut assets = LevelAssets::new();
        let campaign = robin_engine::campaign::Campaign::default();
        let mut engine =
            Engine::new_for_test(1024.0, 768.0, campaign.clone(), &mut assets).unwrap();
        let mut host = Host::scratch(1024.0, 768.0);
        let mut game = Game::default();
        engine
            .advance_frame(
                &assets,
                robin_engine::engine::SimulationFrameInput::new(vec![
                    PlayerCommand::SetFastForward.into(),
                ])
                .with_hourglass(false),
            )
            .unwrap();
        let pristine = engine.clone();
        let checkpoint = crate::save_file::PreparedGameSave::capture_session_restart(
            &engine,
            &host,
            &game,
            crate::save_file::SaveHeader::new(
                1,
                test_mission_assets("restart"),
                "Restart".into(),
                crate::save_file::SaveProvenance::new("Restart".into(), 0, "Player".into())
                    .unwrap(),
            )
            .unwrap(),
        )
        .unwrap();
        let identity = checkpoint.replay_identity().unwrap();
        let recorder = ReplayRecorder::with_writer(
            Box::new(service.recording().begin_recording()),
            "restart".into(),
            test_mission_assets("restart"),
            17,
            Default::default(),
            &campaign,
        )
        .unwrap();
        let mut timeline =
            timeline_for_trace_test_with_control(FrameContract::Graphical, service.recording());
        timeline.replay_mut().install_test_recorder(recorder);
        timeline
            .replay_mut()
            .register_bootstrap(Some(BootstrapSaveBoundary::capture(
                &engine,
                &host,
                &game,
                Some(identity),
            )));

        // Complete the first attempt. Its immutable export must remain intact
        // while the active spool switches to each subsequent restored attempt.
        let mut terminal = MissionFrame::new(0);
        terminal.bind_timeline(timeline.current_frame());
        terminal
            .post_commands
            .push(PlayerCommand::ApplyQuitMissionUpdates {
                exit_code: GameCode::LevelFailed,
                difficulty: Default::default(),
                completed_at_unix_seconds: Some(1),
                campaign_run_nonce: Some(2),
            });
        timeline.replay_mut().begin_recording(&mut terminal, true);
        terminal.commit_timeline_after(timeline.advance_frame());
        timeline.finish_recording(&mut terminal);
        timeline.replay_mut().seal_terminal_recording(&terminal);
        let previous = service.exports().snapshot().unwrap();
        let original = previous.parse_sync().unwrap();

        for attempt in 0..2 {
            engine.test_set_frame_counter(123);
            checkpoint
                .clone()
                .apply_to_with_game(&mut engine, &mut host, &mut game, &assets)
                .unwrap();
            let restored_hash = robin_engine::replay::state_hash(&engine);
            assert_ne!(restored_hash, robin_engine::replay::state_hash(&pristine));
            let mut frame = MissionFrame::new(0);
            frame.bind_timeline(timeline.current_frame());
            timeline.note_save_load_event(
                &crate::mission_replays::RecordingIndex::disabled(),
                crate::main_entry::SaveLoadEvent::LoadApplied {
                    snapshot: serde_json::to_vec(&*checkpoint).unwrap(),
                    identity,
                    is_continue: false,
                },
                &mut frame,
                &engine,
            );
            assert!(timeline.replay().is_recording());
            assert_eq!(timeline.replay.ordinal, ReplayFrameOrdinal::ZERO);
            assert_eq!(frame.recorder_hash, Some(restored_hash));
            frame
                .post_commands
                .push(PlayerCommand::ApplyQuitMissionUpdates {
                    exit_code: GameCode::LevelFailed,
                    difficulty: Default::default(),
                    completed_at_unix_seconds: Some(10 + attempt),
                    campaign_run_nonce: Some(2),
                });
            timeline
                .lifecycle_mut()
                .begin_execution_trace(FrameContractStage::TimelineBegin);
            timeline.replay_mut().begin_recording(&mut frame, true);
            frame.commit_timeline_after(timeline.advance_frame());
            timeline.finish_recording(&mut frame);
            timeline.replay_mut().seal_terminal_recording(&frame);
            let restarted = service.exports().snapshot().unwrap().parse_sync().unwrap();
            let compact = robin_replay_format::encode_compact(
                &restarted,
                robin_replay_format::ENGINE_VERSION_HASH,
            )
            .unwrap();
            let (_, restarted) = robin_replay_format::decode_compact(&compact).unwrap();
            assert_eq!(restarted.frame_count(), 1);
            assert_eq!(restarted.header().campaign, original.header().campaign);
            assert_eq!(restarted.header().rng_seed, 17);
            assert_eq!(
                restarted.load_back_for_frame(0).cloned().unwrap().to_frame,
                0
            );
            assert!(
                restarted.ranked_submission_verdict().is_ok(),
                "a replay-derived bootstrap restore remains eligible"
            );
            assert_eq!(
                serde_json::to_value(
                    &previous
                        .parse_sync()
                        .unwrap()
                        .frame(0)
                        .unwrap()
                        .input
                        .post_commands
                )
                .unwrap(),
                serde_json::to_value(&original.frame(0).unwrap().input.post_commands).unwrap(),
            );

            for contract in [FrameContract::Graphical, FrameContract::Headless] {
                let mut playback = timeline_for_trace_test(contract);
                playback
                    .replay
                    .install_test_player(ReplayPlayer::new(restarted.clone()));
                let mut manager =
                    robin_engine::engine_manager::EngineManager::new(pristine.clone());
                let mut playback_host = Host::scratch(1024.0, 768.0);
                let mut playback_game = Game::default();
                // Match both drivers: open the frame first, then pin and restore
                // before admitting input. The recorded hash is post-restore.
                playback.begin_frame(0, &manager.engine);
                playback
                    .apply_playback_timeline_events(
                        &mut playback_host,
                        &mut playback_game,
                        &mut manager,
                        &assets,
                    )
                    .unwrap();
                assert_eq!(
                    robin_engine::replay::state_hash(&manager.engine),
                    restored_hash
                );
            }
            let mut corrupted = restarted.clone();
            corrupted
                .replace_state_hashes(BTreeMap::from([(0, restored_hash ^ 1)]))
                .unwrap();
            let mut playback = timeline_for_trace_test(FrameContract::Headless);
            playback
                .replay
                .install_test_player(ReplayPlayer::new(corrupted));
            let mut manager = robin_engine::engine_manager::EngineManager::new(pristine.clone());
            assert!(
                playback
                    .apply_playback_timeline_events(
                        &mut Host::scratch(1024.0, 768.0),
                        &mut Game::default(),
                        &mut manager,
                        &assets,
                    )
                    .unwrap_err()
                    .to_string()
                    .contains("desync after save restore")
            );
            let mut playback = timeline_for_trace_test(FrameContract::Headless);
            playback
                .replay
                .install_test_player(ReplayPlayer::new(restarted));
            manager.engine.test_set_frame_counter(999);
            assert!(
                playback
                    .apply_playback_timeline_events(
                        &mut Host::scratch(1024.0, 768.0),
                        &mut Game::default(),
                        &mut manager,
                        &assets,
                    )
                    .unwrap_err()
                    .to_string()
                    .contains("save-marker desync")
            );
        }
        // A different post-terminal save carries its own required snapshot.
        // Reopen an unranked attempt without inventing a bootstrap marker.
        let foreign = crate::save_file::PreparedGameSave::capture_session_restart(
            &engine,
            &host,
            &game,
            checkpoint.header.clone(),
        )
        .unwrap();
        let snapshot = serde_json::to_vec(&*foreign).unwrap();
        let identity = foreign.replay_identity().unwrap();
        foreign
            .apply_to_with_game(&mut engine, &mut host, &mut game, &assets)
            .unwrap();
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(timeline.current_frame());
        timeline.note_save_load_event(
            &crate::mission_replays::RecordingIndex::disabled(),
            crate::main_entry::SaveLoadEvent::LoadApplied {
                snapshot,
                identity,
                is_continue: false,
            },
            &mut frame,
            &engine,
        );
        assert!(timeline.replay().is_recording());
        assert_eq!(timeline.replay.validity(), RecordingValidity::Linear);
        timeline
            .lifecycle_mut()
            .begin_execution_trace(FrameContractStage::TimelineBegin);
        timeline.replay_mut().begin_recording(&mut frame, true);
        frame.commit_timeline_after(timeline.advance_frame());
        timeline.finish_recording(&mut frame);
        let external = service.exports().snapshot().unwrap().parse_sync().unwrap();
        assert!(external.load_back_for_frame(0).unwrap().snapshot.is_some());
        assert!(external.save_marker_for_frame(0).is_none());
        assert_eq!(previous.parse_sync().unwrap().frame_count(), 1);
    }

    #[test]
    fn session_restart_records_load_back_to_its_bootstrap_marker() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("session-restart.rhrec.jsonl");
        let (mut engine, assets) = robin_engine::test_support::fresh_engine_sized(1024.0, 768.0);
        let mut host = Host::scratch(1024.0, 768.0);
        let mut game = Game::default();
        let header = crate::save_file::SaveHeader::new(
            1,
            test_mission_assets("restart"),
            "Restart".into(),
            crate::save_file::SaveProvenance::new("Restart".into(), 0, "Player".into()).unwrap(),
        )
        .unwrap();
        let checkpoint = crate::save_file::PreparedGameSave::capture_session_restart(
            &engine, &host, &game, header,
        )
        .unwrap();
        let identity = checkpoint.replay_identity().unwrap();
        let marker_hash = robin_engine::replay::state_hash(&engine);
        let recorder = ReplayRecorder::new(
            path.to_str().unwrap(),
            "restart".into(),
            test_mission_assets("restart"),
            0,
            Default::default(),
            engine.campaign(),
        )
        .unwrap();
        let mut timeline = timeline_for_trace_test(FrameContract::Headless);
        timeline.replay_mut().install_test_recorder(recorder);
        timeline
            .replay_mut()
            .register_bootstrap(Some(BootstrapSaveBoundary::capture(
                &engine,
                &host,
                &game,
                Some(identity),
            )));
        for _ in 0..3 {
            timeline
                .lifecycle_mut()
                .begin_execution_trace(FrameContractStage::TimelineBegin);
            let mut frame = MissionFrame::new(0);
            frame.bind_timeline(timeline.current_frame());
            timeline.replay_mut().begin_recording(&mut frame, true);
            frame.commit_timeline_after(timeline.advance_frame());
            timeline.finish_recording(&mut frame);
        }
        engine.test_set_frame_counter(123);
        let snapshot = serde_json::to_vec(&*checkpoint).unwrap();
        checkpoint
            .apply_to_with_game(&mut engine, &mut host, &mut game, &assets)
            .unwrap();
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(timeline.current_frame());
        timeline.note_save_load_event(
            &crate::mission_replays::RecordingIndex::disabled(),
            crate::main_entry::SaveLoadEvent::LoadApplied {
                snapshot,
                identity,
                is_continue: false,
            },
            &mut frame,
            &engine,
        );
        assert!(timeline.lifecycle_mut().take_state_restored());
        assert!(!timeline.lifecycle_mut().take_state_restored());
        assert_eq!(timeline.current_frame(), TimelineFrame::ZERO);
        timeline
            .lifecycle_mut()
            .begin_execution_trace(FrameContractStage::TimelineBegin);
        timeline.replay_mut().begin_recording(&mut frame, true);
        frame.commit_timeline_after(timeline.advance_frame());
        timeline.finish_recording(&mut frame);
        drop(timeline);
        let replay = robin_engine::replay::ReplayData::from_file(path.to_str().unwrap()).unwrap();
        assert_eq!(
            replay.save_marker_for_frame(0).unwrap().state_hash,
            marker_hash
        );
        assert_eq!(
            replay.load_back_for_frame(3).cloned(),
            Some(robin_engine::replay::ReplayLoadBack {
                snapshot: None,
                to_frame: 0,
                is_continue: false
            })
        );
    }

    #[test]
    fn in_mission_save_and_load_record_and_replay_as_one_linear_timeline() {
        let path = std::env::temp_dir()
            .join(format!(
                "robin_runtime_timeline_{}.rhrec.jsonl",
                std::process::id()
            ))
            .to_string_lossy()
            .into_owned();

        let mut assets = LevelAssets::new();
        let mut engine = Engine::new_for_test_with_level_size(
            1024.0,
            768.0,
            robin_engine::campaign::Campaign::default(),
            &mut assets,
            4096.0,
            4096.0,
        )
        .expect("fixture engine");
        let mut host = Host::scratch(1024.0, 768.0);
        let mut game = Game::default();
        host.frontend.input.feedback.draw_hidden = true;
        game.persistent.campaign_map_displayed = true;
        game.persistent.campaign_map_active = false;
        engine
            .advance_frame(
                &assets,
                robin_engine::engine::SimulationFrameInput::new(Vec::new()),
            )
            .expect("initialize normal owner-pass scratch");
        assert!(engine.ai_global().primary_target_multiplicity_initialized);
        engine
            .advance_frame(
                &assets,
                robin_engine::engine::SimulationFrameInput::new(vec![
                    PlayerCommand::SetFastForward.into(),
                ])
                .with_hourglass(false),
            )
            .expect("fast-forward command admission");
        assert!(engine.is_fast_forward());
        let marker_engine = engine.clone();
        let marker_hash = robin_engine::replay::state_hash(&engine);
        let save = crate::save_file::GameSaveFile::capture_with_game(
            &engine,
            &host,
            &game,
            1,
            test_mission_assets("timeline"),
            "timeline".into(),
            crate::save_file::SaveProvenance::new("Timeline Test".into(), 0, "Test Player".into())
                .expect("valid test save provenance"),
        )
        .expect("capture timeline save");
        let identity = save.replay_identity().expect("save identity");
        // A live load reads the persisted JSON, not the captured in-memory
        // clone. Exercise the actual persistence boundary in this comparison.
        let save_directory = tempfile::tempdir().expect("save directory");
        let save_path = save_directory.path().join("QuickSave.json");
        save.write_to(&save_path).expect("write live save");
        let save = crate::save_file::GameSaveFile::read_from(&save_path).expect("read live save");

        // ── Live side: save at frame 0, diverge, load back at frame 5. ──
        let recorder = ReplayRecorder::new(
            &path,
            "timeline".into(),
            test_mission_assets("timeline"),
            0,
            robin_engine::engine::SimConfig::default(),
            &robin_engine::campaign::Campaign::default(),
        )
        .expect("recorder");
        let mut live = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: Arc::new(crate::replay_service::ReplayService::default())
                    .recording(),
                recorder: Some(recorder.into()),
                player: None,
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Headless,
            false,
            true,
        );
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(live.current_frame());
        live.note_save_load_event(
            &crate::mission_replays::RecordingIndex::disabled(),
            crate::main_entry::SaveLoadEvent::SaveWritten { identity },
            &mut frame,
            &engine,
        );
        for _ in 0..5 {
            live.lifecycle_mut()
                .begin_execution_trace(FrameContractStage::TimelineBegin);
            let mut frame = MissionFrame::new(0);
            frame.bind_timeline(live.current_frame());
            live.replay_mut().begin_recording(&mut frame, true);
            let after = live.advance_frame();
            frame.commit_timeline_after(after);
            live.finish_recording(&mut frame);
        }
        // Exercise the real restore path. Engine post-load fixups intentionally
        // normalize transient state, so its resulting hash differs from the raw
        // payload hash. Identity matching must still find the frame-0 save.
        engine
            .advance_frame(
                &assets,
                robin_engine::engine::SimulationFrameInput::new(vec![
                    PlayerCommand::SetAmountOfSpeaking { amount: 3 }.into(),
                ])
                .with_hourglass(false),
            )
            .expect("speech command admission");
        host.frontend.input.feedback.draw_hidden = false;
        game.persistent.campaign_map_displayed = false;
        let snapshot = serde_json::to_vec(&save).unwrap();
        save.apply_to_with_game(&mut engine, &mut host, &mut game, &assets)
            .expect("restore live save");
        game.apply_post_load_sync(true);
        game.post_load_resolution_resync();
        let restored_hash = robin_engine::replay::state_hash(&engine);
        assert_ne!(restored_hash, marker_hash);
        assert!(!engine.is_fast_forward());
        let mut frame = MissionFrame::new(0);
        frame.bind_timeline(live.current_frame());
        // A live speech completion from before the load is invalid on the restored FIFO.
        frame.external_facts.sound_boundary =
            Some(robin_engine::engine::SoundBoundary::live(vec![
                robin_engine::sound::ResolvedExclamation {
                    actor_id: 57,
                    identifier: 77,
                    exclamation_id: 77,
                    duration_frames: 5,
                },
            ]));
        live.note_save_load_event(
            &crate::mission_replays::RecordingIndex::disabled(),
            crate::main_entry::SaveLoadEvent::LoadApplied {
                snapshot,
                identity,
                is_continue: true,
            },
            &mut frame,
            &engine,
        );
        assert!(
            frame
                .authoritative_input()
                .external_facts
                .sound_boundary
                .is_none()
        );
        assert_eq!(live.current_frame(), TimelineFrame::ZERO);
        live.lifecycle_mut()
            .begin_execution_trace(FrameContractStage::TimelineBegin);
        live.replay_mut().begin_recording(&mut frame, true);
        let after = live.advance_frame();
        frame.commit_timeline_after(after);
        live.finish_recording(&mut frame);
        drop(live);

        let data = robin_engine::replay::ReplayData::from_file(&path).expect("recorded replay");
        assert_eq!(
            data.save_marker_for_frame(0),
            Some(robin_engine::replay::ReplaySaveMarker {
                state_hash: marker_hash,
                timeline_frame: 0,
            })
        );
        assert_eq!(
            data.load_back_for_frame(5).cloned(),
            Some(robin_engine::replay::ReplayLoadBack {
                snapshot: None,
                to_frame: 0,
                is_continue: true,
            })
        );

        // ── Playback side: pin at frame 0, jump back at frame 5. ──
        let mut playback = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: Arc::new(crate::replay_service::ReplayService::default())
                    .recording(),
                recorder: None,
                player: Some(ReplayPlayer::new(data)),
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Headless,
            false,
            true,
        );
        let mut manager = robin_engine::engine_manager::EngineManager::new(marker_engine);
        let mut playback_host = Host::scratch(1024.0, 768.0);
        playback_host.frontend.input.feedback.draw_hidden = true;
        let mut playback_game = Game::default();
        playback_game.persistent.campaign_map_displayed = true;
        playback
            .apply_playback_timeline_events(
                &mut playback_host,
                &mut playback_game,
                &mut manager,
                &assets,
            )
            .expect("pin replay save");
        assert!(playback.replay.has_pinned_save(0));
        for _ in 0..5 {
            let ReplayStepAdmission::Recorded(recorded) = playback
                .replay
                .consume_frame_for_step(playback.current_frame)
                .expect("consume replay transaction")
            else {
                panic!("five replay transactions remain");
            };
            assert_eq!(recorded.timeline_before, playback.current_frame().number());
            playback.current_frame = TimelineFrame::from_wire(recorded.timeline_after);
        }
        // Diverge the playback engine, then let the load-back restore it.
        manager
            .engine
            .advance_frame(
                &assets,
                robin_engine::engine::SimulationFrameInput::new(vec![
                    PlayerCommand::SetAmountOfSpeaking { amount: 3 }.into(),
                ])
                .with_hourglass(false),
            )
            .expect("speech command admission");
        playback_host.frontend.input.feedback.draw_hidden = false;
        playback_game.persistent.campaign_map_displayed = false;
        playback_game.persistent.campaign_map_active = false;
        assert_ne!(
            robin_engine::replay::state_hash(&manager.engine),
            restored_hash
        );
        playback
            .apply_playback_timeline_events(
                &mut playback_host,
                &mut playback_game,
                &mut manager,
                &assets,
            )
            .expect("apply replay load-back");
        assert_eq!(
            robin_engine::replay::state_hash(&manager.engine),
            restored_hash
        );
        assert!(!manager.engine.is_fast_forward());
        assert!(playback_host.frontend.input.feedback.draw_hidden);
        assert!(playback_game.persistent.campaign_map_displayed);
        assert!(playback_game.persistent.campaign_map_active);
        assert!(playback_game.continue_requested);
        assert_eq!(
            manager
                .engine
                .ai_global()
                .primary_target_multiplicity_initialized,
            engine.ai_global().primary_target_multiplicity_initialized,
            "replay must restore the serialized save projection, not clone-only AI scratch"
        );

        let _ = std::fs::remove_file(&path);
    }

    #[test]
    fn mission_chunks_preserve_abandoned_gameplay_and_resume_across_process_owners() {
        use crate::replay_archive::MissionArchive;
        use crate::replay_recording::SharedReplayRecorder;
        use crate::save_file::{GameSaveFile, SaveProvenance};
        use robin_engine::engine::SimulationFrameInput;

        fn recording(
            path: &std::path::Path,
            engine: &Engine,
        ) -> (TimelineRuntime, Arc<crate::replay_service::ReplayService>) {
            let service = Arc::new(crate::replay_service::ReplayService::default());
            let archive = MissionArchive::create(path).unwrap();
            let writer = crate::game_session::replay_init::root_writer(
                archive.writer().unwrap(),
                service.recording().begin_recording(),
            );
            let recorder = ReplayRecorder::with_writer(
                writer,
                "chunks".into(),
                test_mission_assets("chunks"),
                0,
                Default::default(),
                engine.campaign(),
            )
            .unwrap();
            let recorder = SharedReplayRecorder::archived(recorder, archive);
            service
                .recording()
                .install_capture_recorder(Some(recorder.clone()));
            let mut runtime =
                timeline_for_trace_test_with_control(FrameContract::Headless, service.recording());
            runtime.replay = ReplayLifecycle::new(
                Some(recorder),
                None,
                service.recording(),
                runtime.replay.start_paused(),
            );
            (runtime, service)
        }

        fn save(
            engine: &Engine,
            host: &Host,
            game: &Game,
            service: &Arc<crate::replay_service::ReplayService>,
        ) -> GameSaveFile {
            let mut save = GameSaveFile::capture_with_game(
                engine,
                host,
                game,
                1,
                test_mission_assets("chunks"),
                "checkpoint".into(),
                SaveProvenance::new("Mission".into(), 0, "Player".into()).unwrap(),
            )
            .unwrap();
            service.recording().attach_save_boundary(&mut save).unwrap();
            assert!(save.header.replay.is_some());
            save
        }

        fn tick(
            runtime: &mut TimelineRuntime,
            engine: &mut Engine,
            assets: &LevelAssets,
            commands: Vec<PlayerCommand>,
        ) {
            let mut frame = MissionFrame::new(0);
            runtime.open_frame(&mut frame, engine);
            for command in commands {
                frame.stage_commands().push(command);
            }
            runtime.replay_mut().begin_recording(&mut frame, true);
            engine
                .advance_frame(
                    assets,
                    SimulationFrameInput::new(
                        frame.commands().iter().cloned().map(Into::into).collect(),
                    ),
                )
                .unwrap();
            frame.commit_timeline_after(runtime.advance_frame());
            runtime.finish_recording(&mut frame);
        }

        fn load(
            runtime: &mut TimelineRuntime,
            engine: &mut Engine,
            assets: &LevelAssets,
            host: &mut Host,
            game: &mut Game,
            save: &GameSaveFile,
        ) {
            let mut frame = MissionFrame::new(0);
            runtime.open_frame(&mut frame, engine);
            let bytes = serde_json::to_vec(save).unwrap();
            save.clone()
                .apply_to_with_game(engine, host, game, assets)
                .unwrap();
            runtime.note_save_load_event(
                &crate::mission_replays::RecordingIndex::disabled(),
                crate::main_entry::SaveLoadEvent::LoadApplied {
                    snapshot: bytes,
                    identity: save.replay_identity().unwrap(),
                    is_continue: false,
                },
                &mut frame,
                engine,
            );
            assert!(runtime.replay().is_recording());
            game.apply_post_load_sync(false);
            game.post_load_resolution_resync();
            runtime.replay_mut().begin_recording(&mut frame, true);
            engine
                .advance_frame(assets, SimulationFrameInput::default())
                .unwrap();
            frame.commit_timeline_after(runtime.advance_frame());
            runtime.finish_recording(&mut frame);
        }

        let directory = tempfile::tempdir().unwrap();
        let mission = directory.path().join("mission");
        let mut assets = LevelAssets::new();
        let mut engine = Engine::new_for_test_with_level_size(
            1024.0,
            768.0,
            Default::default(),
            &mut assets,
            4096.0,
            4096.0,
        )
        .unwrap();
        let initial = engine.clone();
        let mut host = Host::scratch(1024.0, 768.0);
        let mut game = Game::default();
        let (mut live, service) = recording(&mission, &engine);
        let mut pending = MissionFrame::new(0);
        live.open_frame(&mut pending, &engine);
        pending
            .stage_commands()
            .push(PlayerCommand::SetAmountOfSpeaking { amount: 1 });
        let first_save = save(&engine, &host, &game, &service);
        live.note_save_load_event(
            &crate::mission_replays::RecordingIndex::disabled(),
            crate::main_entry::SaveLoadEvent::SaveWritten {
                identity: first_save.replay_identity().unwrap(),
            },
            &mut pending,
            &engine,
        );
        assert_eq!(
            pending.commands().len(),
            1,
            "saving must leave queued gameplay input intact"
        );
        live.replay_mut().begin_recording(&mut pending, true);
        engine
            .advance_frame(
                &assets,
                SimulationFrameInput::new(vec![
                    PlayerCommand::SetAmountOfSpeaking { amount: 1 }.into(),
                ]),
            )
            .unwrap();
        pending.commit_timeline_after(live.advance_frame());
        live.finish_recording(&mut pending);
        let second_save = save(&engine, &host, &game, &service);
        tick(
            &mut live,
            &mut engine,
            &assets,
            vec![PlayerCommand::SetAmountOfSpeaking { amount: 3 }],
        );
        let root_bytes = std::fs::read(mission.join("00000000.rhrec.jsonl")).unwrap();
        load(
            &mut live,
            &mut engine,
            &assets,
            &mut host,
            &mut game,
            &first_save,
        );
        tick(&mut live, &mut engine, &assets, Vec::new());
        load(
            &mut live,
            &mut engine,
            &assets,
            &mut host,
            &mut game,
            &second_save,
        );
        let before_restart = service.exports().snapshot().unwrap().parse_sync().unwrap();
        assert_eq!(before_restart.frame_count(), 9);
        assert_eq!(before_restart.load_back_for_frame(4).unwrap().to_frame, 0);
        assert_eq!(before_restart.load_back_for_frame(7).unwrap().to_frame, 2);
        assert!(
            !before_restart.frame(3).unwrap().input.commands.is_empty(),
            "abandoned commands must remain recorded"
        );
        assert_eq!(
            std::fs::read(mission.join("00000000.rhrec.jsonl")).unwrap(),
            root_bytes
        );
        for corrupt_digest in [false, true] {
            let mut bad = first_save.clone();
            let link = bad.header.replay.as_mut().unwrap();
            if corrupt_digest {
                link.payload_digest[0] ^= 1;
            } else {
                link.marker = 1;
            }
            let error = live
                .replay
                .restore_archive(&serde_json::to_vec(&bad).unwrap())
                .unwrap_err()
                .to_string();
            assert!(
                error.contains(if corrupt_digest {
                    "payload does not match"
                } else {
                    "missing replay marker"
                }),
                "{error}"
            );
            assert_eq!(
                service
                    .exports()
                    .snapshot()
                    .unwrap()
                    .parse_sync()
                    .unwrap()
                    .frame_count(),
                9,
                "invalid references must leave the existing writer and history intact"
            );
        }
        assert!(
            MissionArchive::open(&mission).is_err(),
            "a second writer must not fork this mission"
        );
        assert!(
            MissionArchive::create(&mission).is_err(),
            "--record must never overwrite an existing mission"
        );
        live.replay_mut().seal();
        // Drop every process-owned recording handle. Only the save and mission
        // directory survive; the next recorder starts with an empty marker map.
        drop(live);
        drop(service);
        {
            let archive = MissionArchive::open(&mission).unwrap();
            let (prefix, parsed, root) = archive.assembled_replay().unwrap();
            assert_eq!(parsed.frame_count(), 9);
            assert_eq!(parsed.load_back_for_frame(7).unwrap().to_frame, 2);
            let stored: serde_json::Value =
                serde_json::from_slice(root_bytes.split(|byte| *byte == b'\n').next().unwrap())
                    .unwrap();
            assert_eq!(serde_json::to_value(&root).unwrap(), stored["recording"]);
            assert_eq!(
                root.total_frames, 0,
                "continuation needs the original header"
            );
            assert_eq!(
                prefix.split(|byte| *byte == b'\n').next().unwrap(),
                serde_json::to_vec(&root).unwrap(),
                "mirror prefix and continuation header must share the same source"
            );
        }
        let (mut resumed, service) = recording(&directory.path().join("provisional"), &initial);
        load(
            &mut resumed,
            &mut engine,
            &assets,
            &mut host,
            &mut game,
            &first_save,
        );
        let expected_hash = robin_engine::replay::state_hash(&engine);
        let snapshot = service.exports().snapshot().unwrap();
        let data = snapshot.parse_sync().unwrap();
        assert_eq!(data.frame_count(), 11);
        assert_eq!(data.load_back_for_frame(9).unwrap().to_frame, 0);
        assert_eq!(
            crate::replay_archive::load_directory(&mission)
                .unwrap()
                .frame_count(),
            11
        );
        assert_eq!(
            crate::replay_format::load_replay_spec(
                mission.join("00000001.rhrec.jsonl").to_str().unwrap()
            )
            .unwrap()
            .frame_count(),
            7
        );
        let (_, data) =
            crate::replay_format::decode_compact(&snapshot.compact_sync().unwrap()).unwrap();
        let seek_data = data.clone();
        let seek_initial = initial.clone();
        let mut player = ReplayPlayer::new(data);
        let mut manager = EngineManager::new(initial);
        let mut playback_host = Host::scratch(1024.0, 768.0);
        let mut playback_game = Game::default();
        let mut timeline = TimelineFrame::ZERO;
        let mut pinned = BTreeMap::new();
        let mut rewind = RewindBuffer::new();
        while !player.is_finished() {
            if let Some(adopted) = apply_replay_timeline_events_at_boundary(
                &player,
                timeline,
                &mut pinned,
                &mut rewind,
                &mut playback_host,
                &mut playback_game,
                &mut manager,
                &assets,
            )
            .unwrap()
            {
                timeline = adopted;
            }
            let frame = player.next_frame().clone();
            assert_eq!(frame.timeline_before, timeline.number());
            manager.engine.advance_frame(&assets, frame.input).unwrap();
            timeline = TimelineFrame::from_wire(frame.timeline_after);
        }
        assert_eq!(
            robin_engine::replay::state_hash(&manager.engine),
            expected_hash
        );
        let mut seek_runtime = TimelineRuntime::new(
            ReplayAndRollback {
                recording_control: service.recording(),
                recorder: None,
                player: Some(ReplayPlayer::new(seek_data)),
                rollback_checker: None,
                rewind_buffer: RewindBuffer::new(),
                start_paused: false,
            },
            FrameContract::Graphical,
            false,
            false,
        );
        let mut seek_manager = EngineManager::new(seek_initial.clone());
        let mut seek_host = Host::scratch(1024.0, 768.0);
        let mut seek_game = Game::default();
        let mut dev = Default::default();
        let mut policy = crate::http_server::StepModalPolicy {
            auto_dismiss: true,
            ..Default::default()
        };
        for _ in 0..2 {
            super::super::tick::run_forward_ticks_with_session_modals(
                super::super::tick::StepWorld {
                    manager: &mut seek_manager,
                    host: &mut seek_host,
                    assets: &assets,
                    dev: &mut dev,
                    game: &mut seek_game,
                },
                &mut seek_runtime,
                11,
                &mut policy,
                None,
            )
            .unwrap();
            assert_eq!(
                seek_runtime.replay().playback().unwrap().current_frame(),
                11
            );
            assert_eq!(
                robin_engine::replay::state_hash(&seek_manager.engine),
                expected_hash
            );
            seek_runtime
                .rewind_replay_to_start(&mut seek_manager, &mut seek_host, &mut seek_game, &assets)
                .unwrap();
            assert_eq!(seek_runtime.replay().playback().unwrap().current_frame(), 0);
            assert_eq!(
                robin_engine::replay::state_hash(&seek_manager.engine),
                robin_engine::replay::state_hash(&seek_initial)
            );
        }
        // A fresh multiplayer host must resolve the saved timeline before
        // publishing its first snapshot or accepting frame-stamped inputs.
        drop(seek_runtime);
        drop(resumed);
        drop(service);
        let (mut startup, _startup_service) =
            recording(&directory.path().join("startup"), &seek_initial);
        second_save
            .clone()
            .apply_to_with_game(&mut engine, &mut host, &mut game, &assets)
            .unwrap();
        startup.restore_bootstrap_replay(
            &crate::mission_replays::RecordingIndex::disabled(),
            crate::main_entry::SaveLoadEvent::LoadApplied {
                snapshot: serde_json::to_vec(&second_save).unwrap(),
                identity: second_save.replay_identity().unwrap(),
                is_continue: false,
            },
            &engine,
        );
        let saved_frame = second_save.header.replay.as_ref().unwrap().timeline_frame;
        assert!(saved_frame > 0);
        assert_eq!(startup.frame_number(), saved_frame);
        let (net, _incoming, outgoing, _, _) = robin_engine::multiplayer::NetChannels::new();
        net.publish_startup_snapshot(startup.frame_number(), &engine)
            .unwrap();
        assert_eq!(net.current_frame(), saved_frame);
        assert!(
            matches!(outgoing.try_recv().unwrap(), robin_engine::multiplayer::NetOutbound::InitialSnapshot { frame, .. } if frame == saved_frame)
        );
        assert!(
            matches!(outgoing.try_recv().unwrap(), robin_engine::multiplayer::NetOutbound::ReadyToSim { frame } if frame == saved_frame)
        );
    }

    #[test]
    fn network_corrections_round_trip_jsonl_compact_and_exact_playback() {
        use robin_engine::engine::SimulationFrameInput;
        use robin_engine::replay::{ReplaySnapshotKind, state_hash};
        let mut assets = LevelAssets::new();
        let initial = Engine::new_for_test(1024.0, 768.0, Default::default(), &mut assets).unwrap();
        let mut live = initial.clone();
        let service = Arc::new(crate::replay_service::ReplayService::default());
        let mut recorder = ReplayRecorder::with_writer(
            Box::new(service.recording().begin_recording()),
            "network".into(),
            test_mission_assets("network"),
            0,
            Default::default(),
            initial.campaign(),
        )
        .unwrap();
        let input = SimulationFrameInput::new(vec![
            PlayerCommand::SetAmountOfSpeaking { amount: 7 }.into(),
        ])
        .with_hourglass(false);
        recorder.write_frame(0, 0, 1, input.clone(), Vec::new(), Some(state_hash(&live)));
        live.advance_frame(&assets, input).unwrap();
        let mut expected = Vec::new();
        for (target, amount) in [(54, 9), (3, 2)] {
            live.advance_frame(
                &assets,
                SimulationFrameInput::new(vec![
                    PlayerCommand::SetAmountOfSpeaking { amount }.into(),
                ])
                .with_hourglass(false),
            )
            .unwrap();
            expected.push((target, state_hash(&live)));
            recorder.write_network_snapshot(
                live.encode_native_snapshot(),
                target,
                state_hash(&live),
            );
        }
        recorder.flush().unwrap();
        let jsonl = service.exports().snapshot().unwrap().parse_sync().unwrap();
        assert_eq!(jsonl.frame_count(), 3);
        let mut missing_hash = robin_engine::replay::ReplayFile::from(&jsonl);
        missing_hash.hashes.remove(&1);
        assert!(robin_engine::replay::ReplayData::try_from(missing_hash).is_err());
        let mut save_fixups = robin_engine::replay::ReplayFile::from(&jsonl);
        save_fixups.load_backs.get_mut(&1).unwrap().is_continue = true;
        assert!(robin_engine::replay::ReplayData::try_from(save_fixups).is_err());
        let bytes =
            crate::replay_format::encode_compact(&jsonl, robin_replay_format::ENGINE_VERSION_HASH)
                .unwrap();
        let (_, compact) = crate::replay_format::decode_compact(&bytes).unwrap();
        for data in [jsonl, compact] {
            assert!(
                data.rankability()
                    .unwrap()
                    .taints()
                    .iter()
                    .any(|taint| taint.kind
                        == robin_engine::replay_rankability::InputTaintKind::StateLoad)
            );
            let mut player = ReplayPlayer::new(data);
            let mut manager = EngineManager::new(initial.clone());
            let mut host = Host::scratch(1024.0, 768.0);
            let mut game = Game::default();
            let mut saves = BTreeMap::new();
            let mut rewind = RewindBuffer::new();
            let mut timeline = TimelineFrame::ZERO;
            while !player.is_finished() {
                let ordinal = player.current_frame();
                if ordinal > 0 {
                    let snapshot = player
                        .load_back_for_frame(ordinal)
                        .unwrap()
                        .snapshot
                        .as_ref()
                        .unwrap();
                    assert_eq!(snapshot.kind, ReplaySnapshotKind::NetworkEngine);
                }
                if let Some(adopted) = apply_replay_timeline_events_at_boundary(
                    &player,
                    timeline,
                    &mut saves,
                    &mut rewind,
                    &mut host,
                    &mut game,
                    &mut manager,
                    &assets,
                )
                .unwrap()
                {
                    timeline = adopted;
                }
                assert_eq!(
                    state_hash(&manager.engine),
                    player.hash_for_frame(ordinal).unwrap()
                );
                if ordinal > 0 {
                    let (target, hash) = expected[ordinal as usize - 1];
                    assert_eq!(timeline.number(), target);
                    assert_eq!(state_hash(&manager.engine), hash);
                }
                let frame = player.next_frame().clone();
                assert_eq!(frame.timeline_before, timeline.number());
                manager.engine.advance_frame(&assets, frame.input).unwrap();
                timeline = TimelineFrame::from_wire(frame.timeline_after);
            }
            assert_eq!(state_hash(&manager.engine), state_hash(&live));
        }
    }

    #[test]
    fn embedded_save_loads_replay_to_eof_without_the_original_save() {
        use crate::save_file::{GameSaveFile, SaveProvenance};
        use robin_engine::engine::SimulationFrameInput;

        // Foreign payloads remain playable with or without a terminal restart.
        for sealed in [false, true] {
            let mut assets = LevelAssets::new();
            let mut engine = Engine::new_for_test_with_level_size(
                1024.0,
                768.0,
                Default::default(),
                &mut assets,
                4096.0,
                4096.0,
            )
            .unwrap();
            // Populate canonical serialization input, not a synthetic script
            // bootstrap. Engine tests cover the actual SCB/native writes.
            let mut expected_globals = vec![0; 16];
            expected_globals[0] = 7;
            expected_globals[15] = 9;
            let mut fixture = serde_json::to_value(&engine).unwrap();
            fixture["scripts"]["globals"] = serde_json::json!(expected_globals);
            engine = serde_json::from_value(fixture).unwrap();
            let initial_engine = engine.clone();
            let mut host = Host::scratch(1024.0, 768.0);
            let mut game = Game::default();
            let service = Arc::new(crate::replay_service::ReplayService::default());
            let mut live =
                timeline_for_trace_test_with_control(FrameContract::Headless, service.recording());
            live.replay_mut().install_test_recorder(
                ReplayRecorder::with_writer(
                    Box::new(service.recording().begin_recording()),
                    "embedded".into(),
                    test_mission_assets("embedded"),
                    0,
                    Default::default(),
                    engine.campaign(),
                )
                .unwrap(),
            );

            // This command belongs to the frame before the load. A save
            // captured after it cannot be pinned at that frame's start.
            engine
                .advance_frame(
                    &assets,
                    SimulationFrameInput::new(vec![PlayerCommand::SetFastForward.into()])
                        .with_hourglass(false),
                )
                .unwrap();
            host.frontend.input.feedback.draw_hidden = true;
            game.persistent.campaign_map_displayed = true;
            let save = GameSaveFile::capture_with_game(
                &engine,
                &host,
                &game,
                1,
                test_mission_assets("embedded"),
                "embedded".into(),
                SaveProvenance::new("Test".into(), 0, "Player".into()).unwrap(),
            )
            .unwrap();
            let identity = save.replay_identity().unwrap();
            let payload = serde_json::to_vec(&save).unwrap();
            let mut first = MissionFrame::new(0);
            first.bind_timeline(live.current_frame());
            first.stage_commands().push(PlayerCommand::SetFastForward);
            first.restrict_hourglass(false);
            live.lifecycle_mut()
                .begin_execution_trace(FrameContractStage::TimelineBegin);
            live.replay_mut().begin_recording(&mut first, true);
            first.commit_timeline_after(live.current_frame());
            live.finish_recording(&mut first);
            let mut tick = MissionFrame::new(0);
            tick.bind_timeline(live.current_frame());
            live.lifecycle_mut()
                .begin_execution_trace(FrameContractStage::TimelineBegin);
            live.replay_mut().begin_recording(&mut tick, true);
            engine
                .advance_frame(&assets, SimulationFrameInput::new(Vec::new()))
                .unwrap();
            tick.commit_timeline_after(live.advance_frame());
            live.finish_recording(&mut tick);
            if sealed {
                live.replay_mut().seal();
            }

            // Load from its serialized form, before mutating away the live
            // state. The playback below has no save file or pinned marker.
            host.frontend.input.feedback.draw_hidden = false;
            game.persistent.campaign_map_displayed = false;
            let decoded: GameSaveFile = serde_json::from_slice(&payload).unwrap();
            decoded
                .apply_to_with_game(&mut engine, &mut host, &mut game, &assets)
                .unwrap();
            assert_eq!(engine.script_globals(), expected_globals);
            let mut restored = MissionFrame::new(0);
            restored.bind_timeline(live.current_frame());
            restored
                .stage_commands()
                .push(PlayerCommand::SetAmountOfSpeaking { amount: 3 });
            live.note_save_load_event(
                &crate::mission_replays::RecordingIndex::disabled(),
                crate::main_entry::SaveLoadEvent::LoadApplied {
                    identity,
                    is_continue: true,
                    snapshot: payload.clone(),
                },
                &mut restored,
                &engine,
            );
            assert!(live.replay().is_recording());
            assert!(restored.commands().is_empty());
            game.apply_post_load_sync(true);
            game.post_load_resolution_resync();
            let restored_hash = robin_engine::replay::state_hash(&engine);
            live.lifecycle_mut()
                .begin_execution_trace(FrameContractStage::TimelineBegin);
            live.replay_mut().begin_recording(&mut restored, true);
            restored.commit_timeline_after(live.advance_frame());
            engine
                .advance_frame(&assets, SimulationFrameInput::new(Vec::new()))
                .unwrap();
            live.finish_recording(&mut restored);
            let final_hash = robin_engine::replay::state_hash(&engine);

            let data = service.exports().snapshot().unwrap().parse_sync().unwrap();
            let load_ordinal = if sealed { 0 } else { 2 };
            assert_eq!(data.frame_count(), load_ordinal + 1);
            assert!(data.save_marker_for_frame(0).is_none());
            assert_eq!(
                data.load_back_for_frame(load_ordinal)
                    .cloned()
                    .unwrap()
                    .snapshot
                    .as_ref()
                    .unwrap()
                    .payload,
                payload
            );
            assert!(data.ranked_submission_verdict().is_err());

            if sealed {
                for corrupt_json in [false, true] {
                    let mut malformed = robin_engine::replay::ReplayFile::from(&data);
                    let snapshot = malformed
                        .load_backs
                        .get_mut(&0)
                        .unwrap()
                        .snapshot
                        .as_mut()
                        .unwrap();
                    if corrupt_json {
                        snapshot.payload = b"{}".to_vec();
                    } else {
                        let mut wrong_mission: GameSaveFile =
                            serde_json::from_slice(&snapshot.payload).unwrap();
                        wrong_mission.header.mission_assets = test_mission_assets("other");
                        snapshot.payload = serde_json::to_vec(&wrong_mission).unwrap();
                    }
                    let bad_player = ReplayPlayer::new(malformed.try_into().unwrap());
                    let mut untouched = EngineManager::new(initial_engine.clone());
                    let before = robin_engine::replay::state_hash(&untouched.engine);
                    let error = apply_replay_timeline_events_at_boundary(
                        &bad_player,
                        TimelineFrame::ZERO,
                        &mut BTreeMap::new(),
                        &mut RewindBuffer::new(),
                        &mut Host::scratch(1024.0, 768.0),
                        &mut Game::default(),
                        &mut untouched,
                        &assets,
                    )
                    .unwrap_err()
                    .to_string();
                    assert!(
                        error.contains(if corrupt_json {
                            "invalid embedded save"
                        } else {
                            "different mission assets"
                        }),
                        "{error}"
                    );
                    assert_eq!(robin_engine::replay::state_hash(&untouched.engine), before);
                }
            }

            // Exercise the real export and bounded local playback codec,
            // including the embedded save in the one compressed artifact.
            let compact = service
                .exports()
                .snapshot()
                .unwrap()
                .compact_sync()
                .unwrap();
            let (_, data) = robin_replay_format::decode_compact_bounded(
                &compact,
                &robin_replay_format::LOCAL_CUSTOM_REPLAY_ADMISSION_LIMITS,
            )
            .unwrap();
            let mut player = ReplayPlayer::new(data);
            let mut manager = EngineManager::new(initial_engine);
            let mut playback_host = Host::scratch(1024.0, 768.0);
            let mut playback_game = Game::default();
            let mut pinned = BTreeMap::new();
            let mut rewind = RewindBuffer::new();
            let mut timeline = TimelineFrame::ZERO;
            while !player.is_finished() {
                let ordinal = player.current_frame();
                if let Some(adopted) = apply_replay_timeline_events_at_boundary(
                    &player,
                    timeline,
                    &mut pinned,
                    &mut rewind,
                    &mut playback_host,
                    &mut playback_game,
                    &mut manager,
                    &assets,
                )
                .unwrap()
                {
                    timeline = adopted;
                }
                if ordinal == load_ordinal {
                    assert_eq!(manager.engine.script_globals(), expected_globals);
                    assert_eq!(
                        robin_engine::replay::state_hash(&manager.engine),
                        restored_hash
                    );
                    assert!(playback_host.frontend.input.feedback.draw_hidden);
                    assert!(playback_game.persistent.campaign_map_displayed);
                    assert!(playback_game.continue_requested);
                }
                let input = player.next_frame().clone();
                assert_eq!(input.timeline_before, timeline.number());
                manager.engine.advance_frame(&assets, input.input).unwrap();
                timeline = TimelineFrame::from_wire(input.timeline_after);
            }
            assert_eq!(
                robin_engine::replay::state_hash(&manager.engine),
                final_hash
            );
            assert_eq!(manager.engine.script_globals(), expected_globals);
            assert_eq!(
                serde_json::to_value(&playback_host.audio.sound).unwrap(),
                serde_json::to_value(&host.audio.sound).unwrap()
            );
        }
    }

    #[test]
    fn replay_save_marker_hash_mismatch_is_rejected_before_pinning() {
        assert_marker_rejection(1, 0, false);
        assert_marker_rejection(2, 0, true);
        assert_marker_rejection(5, 1, false);
    }

    fn assert_marker_rejection(players: u8, frame: u32, expect_nickname_hint: bool) {
        let mut assets = LevelAssets::new();
        let mut sim_config = robin_engine::engine::SimConfig {
            script_enabled: false,
            ..Default::default()
        };
        sim_config.coop.players = players;
        let engine = Engine::new_for_test_with_simulation(
            1024.0,
            768.0,
            robin_engine::campaign::Campaign::default(),
            &mut assets,
            0,
            sim_config,
        )
        .expect("fixture engine");
        let actual_hash = robin_engine::replay::state_hash(&engine);
        let data: robin_engine::replay::ReplayData = robin_engine::replay::ReplayFile {
            header: robin_engine::replay::ReplayHeader {
                mission_profiles: None,
                mission_id: "timeline".into(),
                mission_assets: test_mission_assets("timeline"),
                rng_seed: 0,
                sim_config,
                spellforge_package: None,
                version: robin_engine::replay::REPLAY_SCHEMA_VERSION,
                total_frames: frame + 1,
                rankability: robin_engine::replay_rankability::ReplayRankability::rankable(),
                campaign: bitcode::encode(&robin_engine::campaign::Campaign::default()),
            },
            frames: (0..=frame)
                .map(|ordinal| {
                    (
                        ordinal,
                        robin_engine::replay::ReplayFrame {
                            timeline_before: ordinal,
                            timeline_after: ordinal + 1,
                            input: robin_engine::engine::SimulationFrameInput::default(),
                            host_controls: Vec::new(),
                        },
                    )
                })
                .collect(),
            hashes: BTreeMap::new(),
            save_markers: BTreeMap::from([(
                frame,
                robin_engine::replay::ReplaySaveMarker {
                    state_hash: actual_hash ^ 1,
                    timeline_frame: frame,
                },
            )]),
            load_backs: BTreeMap::new(),
        }
        .try_into()
        .expect("valid replay fixture");
        let mut player = ReplayPlayer::new(data);
        player.seek_ordinal(ReplayFrameOrdinal::from_wire(frame));
        let mut pinned_saves = BTreeMap::new();
        let mut rewind_buffer = RewindBuffer::new();
        let mut host = Host::scratch(1024.0, 768.0);
        let mut game = Game::default();
        let mut manager = EngineManager::new(engine);

        let error = apply_replay_timeline_events_at_boundary(
            &player,
            TimelineFrame::from_wire(frame),
            &mut pinned_saves,
            &mut rewind_buffer,
            &mut host,
            &mut game,
            &mut manager,
            &assets,
        )
        .expect_err("mismatched marker must fail playback")
        .to_string();

        assert!(error.contains("save-marker desync"), "{error}");
        assert_eq!(
            error.contains("--mp-nickname"),
            expect_nickname_hint,
            "{error}"
        );
        assert!(pinned_saves.is_empty());

        apply_replay_timeline_events_with_hash_policy(
            &player,
            TimelineFrame::from_wire(frame),
            &mut pinned_saves,
            &mut rewind_buffer,
            &mut host,
            &mut game,
            &mut manager,
            &assets,
            false,
        )
        .expect("upgrade worker captures the actual marker state");
        assert!(pinned_saves.contains_key(&frame));
        assert_eq!(
            robin_engine::replay::state_hash(&manager.engine),
            actual_hash
        );
    }

    #[test]
    fn whole_state_discontinuity_reopens_the_current_frame_before_commit() {
        let (engine, _assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let mut manager = EngineManager::new(engine);
        let mut timeline = timeline_for_trace_test(FrameContract::Headless);
        timeline.adopt_frame(TimelineFrame::from_wire(crate::rewind::SNAPSHOT_INTERVAL));
        let mut frame = MissionFrame::new(0);

        timeline.open_frame(&mut frame, &manager.engine);
        // Save-load/replay adoption replaces the state after open_frame but
        // before this loop iteration's tick and history commit.
        timeline.reset_reconstruction_history(timeline.current_frame(), &manager.engine);
        timeline.lifecycle_mut().begin_simulation();
        timeline.lifecycle_mut().begin_bookkeeping();
        timeline.commit_simulation_history(
            &mut manager,
            &frame,
            FrameCommitPolicy {
                store_rewind_commands: true,
            },
        );

        assert_eq!(
            timeline.history().buffer().next_record_frame(),
            crate::rewind::SNAPSHOT_INTERVAL + 1
        );
        assert!(
            timeline
                .history()
                .buffer()
                .commands_for(crate::rewind::SNAPSHOT_INTERVAL)
                .is_some()
        );
    }

    #[test]
    fn lockstep_frame_and_engine_simulation_tick_are_independent_clocks() {
        let (engine, _assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let mut timeline = timeline_for_trace_test(FrameContract::Headless);

        assert_eq!(timeline.frame_number(), 0);
        assert_eq!(engine.simulation_tick().number(), 0);
        timeline.advance_frame();

        assert_eq!(timeline.frame_number(), 1);
        assert_eq!(engine.simulation_tick().number(), 0);
    }

    #[test]
    fn authoritative_frame_adoption_drops_only_stale_typed_inputs() {
        let mut timeline = timeline_for_trace_test(FrameContract::Headless);
        timeline.network.queue_input(
            TimelineFrame::from_wire(3),
            robin_engine::player_command::PlayerInput::host(PlayerCommand::QuitMissionRequested),
        );
        timeline.network.queue_input(
            TimelineFrame::from_wire(7),
            robin_engine::player_command::PlayerInput::host(PlayerCommand::QuitMissionRequested),
        );

        timeline.adopt_frame(TimelineFrame::from_wire(5));

        assert_eq!(timeline.frame_number(), 5);
        assert!(
            timeline
                .network
                .take_inputs(TimelineFrame::from_wire(3))
                .is_empty()
        );
        assert_eq!(
            timeline
                .network
                .take_inputs(TimelineFrame::from_wire(7))
                .len(),
            1
        );
    }

    #[test]
    fn host_waits_for_begin_and_the_synchronized_release_time() {
        let mut timeline = multiplayer_timeline(true);
        assert_eq!(
            timeline.multiplayer.admission,
            MultiplayerAdmission::HostWaitingForBegin
        );
        assert!(timeline.multiplayer.admission_paused(500));

        timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::BeginSim {
                frame: 0,
                start_epoch_ms: 1_000,
            }])
            .expect("valid multiplayer admission");

        assert!(timeline.multiplayer.admission_paused(999));
        assert!(!timeline.multiplayer.admission_paused(1_000));
        assert_eq!(
            timeline.multiplayer.admission,
            MultiplayerAdmission::Running
        );
    }

    #[test]
    fn joining_peer_requires_snapshot_then_begin_before_release() {
        let mut timeline = multiplayer_timeline(false);
        assert_eq!(
            timeline.multiplayer.admission,
            MultiplayerAdmission::PeerWaitingForSnapshot
        );

        timeline
            .apply_multiplayer_admission_events(&[
                MultiplayerAdmissionEvent::InitialSnapshotAdopted { frame: 37 },
                MultiplayerAdmissionEvent::BeginSim {
                    frame: 37,
                    start_epoch_ms: 2_000,
                },
            ])
            .expect("valid multiplayer admission");

        assert_eq!(
            timeline.multiplayer.admission,
            MultiplayerAdmission::WaitingForStart {
                frame: 37,
                start_epoch_ms: 2_000,
            }
        );
        assert!(timeline.multiplayer.admission_paused(1_999));
        assert!(!timeline.multiplayer.admission_paused(2_000));
    }

    #[test]
    fn both_driver_contracts_rearm_hash_publication_after_resynchronization() {
        for contract in [FrameContract::Graphical, FrameContract::Headless] {
            for from_network in [false, true] {
                let mut timeline = timeline_for_trace_test(contract);
                timeline.multiplayer.admission = MultiplayerAdmission::Running;
                timeline.adopt_frame(TimelineFrame::from_wire(25));
                timeline
                    .multiplayer
                    .timing
                    .sample_hash(timeline.current_frame.number(), || 1);
                if from_network {
                    timeline
                        .apply_multiplayer_admission_events(&[
                            MultiplayerAdmissionEvent::HostResynchronizing { frame: 25 },
                        ])
                        .expect("valid multiplayer admission");
                } else {
                    timeline.begin_synchronized_step_resync();
                }
                assert!(timeline.multiplayer.timing.take_publication().is_none());
                timeline
                    .multiplayer
                    .timing
                    .sample_hash(timeline.current_frame.number(), || 2);
                let sample = timeline.multiplayer.timing.take_publication().unwrap();
                assert_eq!((sample.frame, sample.hash), (25, 2));
                assert!(timeline.multiplayer.timing.take_publication().is_none());
            }
        }
    }

    #[test]
    fn host_resync_requires_explicit_adoption_and_matching_begin() {
        let mut timeline = multiplayer_timeline(true);
        timeline.multiplayer.admission = MultiplayerAdmission::Running;
        timeline.adopt_frame(TimelineFrame::from_wire(35));
        timeline.network.remember_local_hash(25, 7);
        timeline.network.admit_remote_hash(25, 7);
        timeline.begin_synchronized_step_resync();
        assert!(!timeline.network.has_local_hash(25));
        assert!(
            timeline
                .network
                .take_due_comparisons(timeline.current_frame)
                .is_empty()
        );
        assert!(timeline.multiplayer.admission_paused(99));
        timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::BeginSim {
                frame: 35,
                start_epoch_ms: 100,
            }])
            .expect("valid multiplayer admission");
        assert!(timeline.multiplayer.admission_paused(99));
        assert!(!timeline.multiplayer.admission_paused(100));
    }

    #[test]
    fn running_host_rejects_unsolicited_begin() {
        let mut timeline = multiplayer_timeline(true);
        timeline.multiplayer.admission = MultiplayerAdmission::Running;
        let error = timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::BeginSim {
                frame: 35,
                start_epoch_ms: 100,
            }])
            .expect_err("invalid remote ordering must fail");
        assert!(
            error
                .to_string()
                .contains("invalid multiplayer admission ordering")
        );
    }

    #[test]
    fn resynchronizing_host_rejects_wrong_snapshot_frame() {
        let mut timeline = multiplayer_timeline(true);
        timeline.multiplayer.admission = MultiplayerAdmission::Running;
        timeline.adopt_frame(TimelineFrame::from_wire(35));
        timeline.begin_synchronized_step_resync();
        let error = timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::BeginSim {
                frame: 36,
                start_epoch_ms: 100,
            }])
            .expect_err("invalid remote ordering must fail");
        assert!(
            error
                .to_string()
                .contains("invalid multiplayer admission ordering")
        );
    }

    #[test]
    fn delayed_hash_comparison_uses_exact_frame_and_invalidates_rollback_future() {
        let mut timeline = multiplayer_timeline(false);
        timeline.network.remember_local_hash(25, 10);
        timeline.network.remember_local_hash(50, 20);
        timeline.network.admit_remote_hash(25, 10);
        timeline.network.admit_remote_hash(50, 30);
        timeline.network.admit_remote_hash(100, 40);
        timeline.adopt_frame(TimelineFrame::from_wire(75));
        timeline.network.invalidate_after(25);
        assert_eq!(
            timeline
                .network
                .take_due_comparisons(timeline.current_frame),
            vec![(25, 10, Some(10)), (50, 30, None)]
        );
        assert!(
            timeline
                .network
                .take_due_comparisons(timeline.current_frame)
                .is_empty()
        );
        timeline.adopt_frame(TimelineFrame::from_wire(100));
        assert_eq!(
            timeline
                .network
                .take_due_comparisons(timeline.current_frame),
            vec![(100, 40, None)]
        );
    }

    #[test]
    fn retained_mp_hashes_are_bounded_and_reconnect_discards_prediction_generation() {
        let mut timeline = multiplayer_timeline(false);
        for frame in 0..300 {
            timeline
                .network
                .remember_local_hash(frame, u64::from(frame));
        }
        assert!(!timeline.network.has_local_hash(43));
        assert!(timeline.network.has_local_hash(44));
        timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::Disconnected])
            .expect("valid multiplayer admission");
        assert!((0..300).all(|frame| !timeline.network.has_local_hash(frame)));
    }

    #[test]
    fn delayed_hash_mismatch_is_not_discarded_when_peer_runs_ahead() {
        let mut timeline = multiplayer_timeline(false);
        timeline.network.remember_local_hash(25, 123);
        timeline.network.remember_local_hash(25, 999); // repeated paused boundary
        timeline.network.admit_remote_hash(25, 456);
        timeline.adopt_frame(TimelineFrame::from_wire(99));
        assert_eq!(
            timeline
                .network
                .take_due_comparisons(timeline.current_frame),
            vec![(25, 456, Some(123))]
        );
    }

    #[test]
    fn host_horizon_resync_event_rearms_only_its_exact_snapshot_barrier() {
        let mut timeline = multiplayer_timeline(true);
        timeline.multiplayer.admission = MultiplayerAdmission::Running;
        timeline
            .apply_multiplayer_admission_events(&[
                MultiplayerAdmissionEvent::HostResynchronizing { frame: 50 },
                MultiplayerAdmissionEvent::BeginSim {
                    frame: 50,
                    start_epoch_ms: 100,
                },
            ])
            .expect("valid multiplayer admission");
        assert!(timeline.multiplayer.admission_paused(99));
        assert!(!timeline.multiplayer.admission_paused(100));
    }

    #[test]
    fn host_can_rearm_a_released_barrier_before_its_future_start_time() {
        let mut timeline = multiplayer_timeline(true);
        timeline
            .apply_multiplayer_admission_events(&[
                MultiplayerAdmissionEvent::BeginSim {
                    frame: 0,
                    start_epoch_ms: 100,
                },
                MultiplayerAdmissionEvent::HostResynchronizing { frame: 0 },
                MultiplayerAdmissionEvent::BeginSim {
                    frame: 0,
                    start_epoch_ms: 200,
                },
            ])
            .expect("valid multiplayer admission");
        assert!(timeline.multiplayer.admission_paused(100));
        assert!(!timeline.multiplayer.admission_paused(200));
    }

    #[test]
    fn disconnect_returns_running_peer_to_snapshot_admission() {
        let mut timeline = multiplayer_timeline(false);
        timeline
            .apply_multiplayer_admission_events(&[
                MultiplayerAdmissionEvent::InitialSnapshotAdopted { frame: 0 },
                MultiplayerAdmissionEvent::BeginSim {
                    frame: 0,
                    start_epoch_ms: 10,
                },
            ])
            .expect("valid multiplayer admission");
        assert!(!timeline.multiplayer.admission_paused(10));

        timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::Disconnected])
            .expect("valid multiplayer admission");

        assert_eq!(
            timeline.multiplayer.admission,
            MultiplayerAdmission::PeerWaitingForSnapshot
        );
        assert!(timeline.multiplayer.admission_paused(11));
    }

    #[test]
    fn joining_peer_rejects_begin_before_snapshot() {
        let mut timeline = multiplayer_timeline(false);
        let error = timeline
            .apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::BeginSim {
                frame: 0,
                start_epoch_ms: 10,
            }])
            .expect_err("invalid remote ordering must fail");
        assert!(
            error
                .to_string()
                .contains("invalid multiplayer admission ordering")
        );
    }

    #[test]
    fn mission_control_round_trips_without_defaulting_process_state() {
        let control = MissionControl {
            manual_pause: true,
            step_forward_repeat_at_ms: Some(120),
            step_back_repeat_at_ms: Some(240),
            last_shadow_color: 0x1234,
            last_visual_ambiance: robin_engine::engine::Ambiance::Fog,
        };
        let encoded = serde_json::to_string(&control).expect("serialize mission control");
        let decoded: MissionControl =
            serde_json::from_str(&encoded).expect("deserialize mission control");
        assert_eq!(decoded, control);
    }

    #[test]
    fn mission_frame_snapshot_copies_data_but_cannot_restore_live_authority() {
        let mut frame = MissionFrame::new(777);
        frame.commands.push(PlayerCommand::QuitMissionRequested);
        frame.recorder_hash = Some(0x55aa);

        let encoded = serde_json::to_string(&frame).expect("serialize mission frame");
        let decoded: MissionFrameSnapshot =
            serde_json::from_str(&encoded).expect("deserialize mission frame snapshot");

        assert_eq!(decoded.started_at_ms, 777);
        assert_eq!(decoded.input.player_inputs().len(), 1);
        assert!(matches!(
            decoded.input.player_inputs()[0].command,
            PlayerCommand::QuitMissionRequested
        ));
        assert_eq!(decoded.recorder_hash, Some(0x55aa));
        assert!(decoded.modal_dismissals.is_empty());
        let error = serde_json::from_str::<MissionFrame>(&encoded).unwrap_err();
        assert!(error.to_string().contains("live mission frame authority"));
        assert!(!encoded.contains("recorder_state"));
        assert!(!encoded.contains("external_actions_applied"));
    }

    #[test]
    fn mission_frame_is_not_clone() {
        // Inference becomes ambiguous (a compile error) if Clone is ever added.
        trait AmbiguousIfClone<A> {
            fn marker() {}
        }
        impl<T: ?Sized> AmbiguousIfClone<()> for T {}
        impl<T: ?Sized + Clone> AmbiguousIfClone<u8> for T {}
        let _ = <MissionFrame as AmbiguousIfClone<_>>::marker;
    }

    #[test]
    fn mission_frame_execution_preserves_pause_and_post_initialize_outcome() {
        let mut frame = MissionFrame::new(0);
        frame.restrict_hourglass(false);
        frame.restrict_hourglass(true);
        assert!(!frame.authoritative_input().run_hourglass);
        assert!(frame.authoritative_input().simulation_body_allowed);
        frame.admit_simulation();
        assert!(frame.begin_post_initialize());
        frame.complete_post_initialize(false);
        assert!(!frame.authoritative_input().run_post_initialize);
    }

    #[test]
    fn mission_frame_host_only_transaction_has_no_simulation_authority() {
        let mut frame = MissionFrame::new(0);
        frame.host_controls_only();
        let input = frame.authoritative_input();
        assert!(!input.run_hourglass);
        assert!(!input.simulation_body_allowed);
        assert!(!frame.begin_post_initialize());
        frame.complete_post_initialize(false);
    }

    #[test]
    #[should_panic(expected = "frame execution policy changed after execution admission")]
    fn mission_frame_rejects_repeated_simulation_admission() {
        let mut frame = MissionFrame::new(0);
        frame.admit_simulation();
        frame.admit_simulation();
    }

    #[test]
    #[should_panic(expected = "frame execution policy changed after execution admission")]
    fn mission_frame_rejects_recorded_input_replacement_after_execution() {
        let mut frame = MissionFrame::new(0);
        frame.admit_simulation();
        frame.adopt_authoritative_input(Default::default());
    }

    #[test]
    #[should_panic(expected = "post-initialize phase admitted more than once")]
    fn mission_frame_rejects_repeated_post_initialize_admission() {
        let mut frame = MissionFrame::new(0);
        frame.begin_post_initialize();
        frame.begin_post_initialize();
    }

    #[test]
    #[should_panic(expected = "post-initialize phase admitted more than once")]
    fn mission_frame_rejects_post_initialize_after_completion() {
        let mut frame = MissionFrame::new(0);
        frame.begin_post_initialize();
        frame.complete_post_initialize(false);
        frame.begin_post_initialize();
    }

    #[test]
    #[should_panic(expected = "post-initialize phase admitted more than once")]
    fn mission_frame_inline_transaction_consumes_both_phases() {
        let mut frame = MissionFrame::new(0);
        frame.admit_inline_transaction();
        frame.begin_post_initialize();
    }

    #[test]
    #[should_panic(
        expected = "post-initialize phase completed without admission or more than once"
    )]
    fn mission_frame_rejects_post_initialize_completion_without_admission() {
        MissionFrame::new(0).complete_post_initialize(true);
    }

    #[test]
    #[should_panic(
        expected = "post-initialize phase completed without admission or more than once"
    )]
    fn mission_frame_rejects_repeated_post_initialize_completion() {
        let mut frame = MissionFrame::new(0);
        frame.begin_post_initialize();
        frame.complete_post_initialize(true);
        frame.complete_post_initialize(true);
    }

    #[test]
    #[should_panic(expected = "suppressed post-initialize phase reported initialization")]
    fn mission_frame_rejects_initialization_after_suppression() {
        let mut frame = MissionFrame::new(0);
        frame.host_controls_only();
        frame.begin_post_initialize();
        frame.complete_post_initialize(true);
    }

    #[test]
    fn mission_frame_preserves_recorded_transaction_gates() {
        let mut frame = MissionFrame::new(777);
        frame.adopt_authoritative_input(
            robin_engine::engine::SimulationFrameInput::no_hourglass()
                .with_simulation_body_allowed(false)
                .with_post_initialize(false),
        );

        let recorded = frame.authoritative_input();
        assert!(!recorded.run_hourglass);
        assert!(!recorded.simulation_body_allowed);
        assert!(!recorded.run_post_initialize);
    }

    #[test]
    fn restoration_discards_unconsumed_live_sound_boundary() {
        let mut timeline = timeline_for_trace_test(FrameContract::Graphical);
        timeline
            .lifecycle
            .queue_sound_boundary(robin_engine::engine::SoundBoundary::live(Vec::new()));
        timeline.lifecycle.note_state_restored();
        assert!(
            timeline
                .lifecycle
                .pending_external_facts
                .sound_boundary
                .is_none()
        );
    }

    #[test]
    #[should_panic(expected = "cannot cross more than one sound boundary")]
    fn timeline_rejects_a_second_pending_sound_boundary() {
        let mut timeline = timeline_for_trace_test(FrameContract::Graphical);
        timeline
            .lifecycle
            .queue_sound_boundary(robin_engine::engine::SoundBoundary::live(Vec::new()));
        timeline
            .lifecycle
            .queue_sound_boundary(robin_engine::engine::SoundBoundary::live(Vec::new()));
    }

    #[test]
    fn mission_frame_adapter_preserves_pre_and_post_command_batches() {
        use robin_engine::engine::{SimCommand, SimulationFrameInput};
        use robin_engine::player_command::PlayerId;

        let pre_name = String::from("Before hourglass");
        let post_name = String::from("After hourglass");
        let pre_name_ptr = pre_name.as_ptr();
        let post_name_ptr = post_name.as_ptr();
        let mut frame = MissionFrame::new(777);
        frame.adopt_authoritative_input(
            SimulationFrameInput::new(vec![
                SimCommand::new(
                    PlayerId(2),
                    PlayerCommand::RegisterPeasantName { name: pre_name },
                ),
                SimCommand::from(PlayerCommand::SetMenToBlazonConversionMode { on: true }),
            ])
            .with_post_commands(vec![
                SimCommand::new(
                    PlayerId(3),
                    PlayerCommand::RegisterPeasantName { name: post_name },
                ),
                SimCommand::from(PlayerCommand::QuitMissionRequested),
            ]),
        );

        // Adoption owns these inputs: retain their payload allocations rather
        // than cloning them again after the history/replay ownership boundary.
        for (batch, seat, expected, pointer) in [
            (
                frame.commands(),
                PlayerId(2),
                "Before hourglass",
                pre_name_ptr,
            ),
            (
                frame.post_commands(),
                PlayerId(3),
                "After hourglass",
                post_name_ptr,
            ),
        ] {
            assert_eq!(batch.len(), 2);
            assert_eq!(batch[0].player_id, seat);
            let PlayerCommand::RegisterPeasantName { name } = &batch[0].command else {
                panic!("first command lost its name payload");
            };
            assert_eq!(name, expected);
            assert_eq!(name.as_ptr(), pointer, "owned payload must be moved");
            assert_eq!(batch[1].player_id, PlayerId::HOST);
        }

        let recorded = frame.authoritative_input();
        let pre = recorded.player_inputs();
        let post = recorded.post_player_inputs();
        assert_eq!(pre.len(), 2);
        assert_eq!(pre[0].player_id, PlayerId(2));
        assert!(matches!(
            &pre[0].command,
            PlayerCommand::RegisterPeasantName { name } if name == "Before hourglass"
        ));
        assert!(matches!(
            pre[1].command,
            PlayerCommand::SetMenToBlazonConversionMode { on: true }
        ));
        assert_eq!(post.len(), 2);
        assert_eq!(post[0].player_id, PlayerId(3));
        assert!(matches!(
            &post[0].command,
            PlayerCommand::RegisterPeasantName { name } if name == "After hourglass"
        ));
        assert!(matches!(
            post[1].command,
            PlayerCommand::QuitMissionRequested
        ));
    }

    #[test]
    fn graphical_execution_trace_keeps_original_refresh_sound_post_initialize_tail() {
        let mut timeline = timeline_for_trace_test(FrameContract::Graphical);
        timeline
            .lifecycle_mut()
            .begin_execution_trace(FrameContractStage::NetworkIngress);
        for stage in [
            FrameContractStage::TimelineBegin,
            FrameContractStage::InputAndMenus,
            FrameContractStage::OperationAndSave,
            FrameContractStage::SecondNetworkDrain,
            FrameContractStage::PreTickCommands,
            FrameContractStage::Simulation,
            FrameContractStage::HostRpcAndTimelineCommit,
            FrameContractStage::ModalDrain,
            FrameContractStage::AppEffects,
            FrameContractStage::Audio,
            FrameContractStage::Presentation,
        ] {
            timeline.lifecycle.trace(stage);
        }
        let mut dispatched = false;
        timeline
            .lifecycle
            .cross_post_initialize(|| dispatched = true);
        timeline.lifecycle.trace(FrameContractStage::RecorderCommit);
        timeline.lifecycle.trace(FrameContractStage::Pacing);

        assert!(dispatched);
        let stages = timeline.lifecycle.execution_trace();
        assert_eq!(
            stages,
            &[
                FrameContractStage::NetworkIngress,
                FrameContractStage::TimelineBegin,
                FrameContractStage::InputAndMenus,
                FrameContractStage::OperationAndSave,
                FrameContractStage::SecondNetworkDrain,
                FrameContractStage::PreTickCommands,
                FrameContractStage::Simulation,
                FrameContractStage::HostRpcAndTimelineCommit,
                FrameContractStage::ModalDrain,
                FrameContractStage::AppEffects,
                FrameContractStage::Audio,
                FrameContractStage::Presentation,
                FrameContractStage::PostInitialize,
                FrameContractStage::RecorderCommit,
                FrameContractStage::Pacing,
            ]
        );
        let present = stages
            .iter()
            .position(|stage| *stage == FrameContractStage::Presentation)
            .expect("graphical contract requires presentation");
        let post_initialize = stages
            .iter()
            .position(|stage| *stage == FrameContractStage::PostInitialize)
            .expect("graphical contract requires PostInitialize");
        assert!(present < post_initialize);
    }

    #[test]
    fn headless_execution_trace_keeps_post_initialize_before_frame_zero_commit() {
        let mut timeline = timeline_for_trace_test(FrameContract::Headless);
        timeline
            .lifecycle_mut()
            .begin_execution_trace(FrameContractStage::TimelineBegin);
        for stage in [
            FrameContractStage::PreTickCommands,
            FrameContractStage::Simulation,
            FrameContractStage::HostRpcAndTimelineCommit,
            FrameContractStage::ModalDrain,
        ] {
            timeline.lifecycle.trace(stage);
        }
        let mut dispatched = false;
        timeline
            .lifecycle
            .cross_post_initialize(|| dispatched = true);
        let mut frame = MissionFrame::new(0);
        timeline.finish_recording(&mut frame);
        timeline.lifecycle.trace(FrameContractStage::Presentation);
        timeline.lifecycle.trace(FrameContractStage::Pacing);

        assert!(dispatched);
        let stages = timeline.lifecycle.execution_trace();
        assert_eq!(
            stages,
            &[
                FrameContractStage::TimelineBegin,
                FrameContractStage::PreTickCommands,
                FrameContractStage::Simulation,
                FrameContractStage::HostRpcAndTimelineCommit,
                FrameContractStage::ModalDrain,
                FrameContractStage::PostInitialize,
                FrameContractStage::RecorderCommit,
                FrameContractStage::Presentation,
                FrameContractStage::Pacing,
            ]
        );
        let post_initialize = stages
            .iter()
            .position(|stage| *stage == FrameContractStage::PostInitialize)
            .expect("headless contract requires PostInitialize");
        let commit = stages
            .iter()
            .position(|stage| *stage == FrameContractStage::RecorderCommit)
            .expect("headless contract requires recorder commit");
        assert!(post_initialize < commit);
    }

    #[test]
    fn early_restart_trace_stops_before_simulation() {
        let mut trace = FrameExecutionTrace::default();
        trace.begin(FrameContractStage::NetworkIngress);
        trace.emit(FrameContractStage::TimelineBegin);
        trace.emit(FrameContractStage::EarlyRestart);
        assert_eq!(
            trace.stages,
            [
                FrameContractStage::NetworkIngress,
                FrameContractStage::TimelineBegin,
                FrameContractStage::EarlyRestart,
            ]
        );
    }

    #[test]
    fn paused_or_rewind_trace_marks_the_skipped_tick_boundary() {
        let mut trace = FrameExecutionTrace::default();
        trace.begin(FrameContractStage::TimelineBegin);
        trace.emit(FrameContractStage::PreTickCommands);
        trace.emit(FrameContractStage::PausedOrRewind);
        trace.emit(FrameContractStage::Simulation);
        trace.emit(FrameContractStage::ModalDrain);
        trace.emit(FrameContractStage::RecorderCommit);
        let paused = trace
            .stages
            .iter()
            .position(|stage| *stage == FrameContractStage::PausedOrRewind)
            .expect("paused trace requires a skip marker");
        let simulation = trace
            .stages
            .iter()
            .position(|stage| *stage == FrameContractStage::Simulation)
            .expect("paused trace still crosses the simulation boundary");
        assert!(paused < simulation);
    }

    #[test]
    fn terminal_tick_trace_records_exit_before_pacing() {
        let mut trace = FrameExecutionTrace::default();
        trace.begin(FrameContractStage::TimelineBegin);
        trace.emit(FrameContractStage::PreTickCommands);
        trace.emit(FrameContractStage::Simulation);
        trace.emit(FrameContractStage::HostRpcAndTimelineCommit);
        trace.emit(FrameContractStage::ModalDrain);
        trace.emit(FrameContractStage::RecorderCommit);
        trace.emit(FrameContractStage::Exit);
        trace.emit(FrameContractStage::Pacing);
        assert_eq!(
            trace.stages[trace.stages.len() - 2..],
            [FrameContractStage::Exit, FrameContractStage::Pacing]
        );
    }

    #[test]
    fn recorder_frame_finalization_is_exactly_once_when_recording_is_open() {
        let mut frame = MissionFrame::new(0);
        frame.open_recording();
        assert!(frame.close_recording());
        assert_eq!(frame.recorder_state, RecorderFrameState::Finished);
    }

    #[test]
    fn recorder_frame_finalization_is_exactly_once_when_recording_is_skipped() {
        let mut frame = MissionFrame::new(0);
        assert!(!frame.close_recording());
        assert_eq!(frame.recorder_state, RecorderFrameState::Finished);
    }

    #[test]
    fn real_recorder_finalization_seam_emits_the_commit_stage() {
        let mut timeline = timeline_for_trace_test(FrameContract::Graphical);
        timeline
            .lifecycle_mut()
            .begin_execution_trace(FrameContractStage::ModalDrain);
        let mut frame = MissionFrame::new(0);

        timeline.finish_recording(&mut frame);

        assert_eq!(
            timeline.lifecycle.execution_trace(),
            [
                FrameContractStage::ModalDrain,
                FrameContractStage::RecorderCommit,
            ]
        );
        assert_eq!(frame.recorder_state, RecorderFrameState::Finished);
    }

    #[test]
    #[should_panic(expected = "recorder frame finalized more than once")]
    fn recorder_frame_rejects_a_second_finalization() {
        let mut frame = MissionFrame::new(0);
        assert!(!frame.close_recording());
        frame.close_recording();
    }

    #[test]
    #[should_panic(expected = "recorder frame began more than once")]
    fn recorder_frame_rejects_a_second_begin() {
        let mut frame = MissionFrame::new(0);
        frame.open_recording();
        frame.open_recording();
    }

    #[test]
    fn frame_clock_preserves_original_25_hz_and_slow_motion_cadence() {
        let mut clock = FrameClock::new();
        clock.begin(1_000);
        let normal = FramePacing {
            fast_forward_requested: false,
            headless: false,
            engine_fast_forward: false,
            slow_motion: false,
            host_deadline_ms: None,
        };
        assert_eq!(clock.plan(1_015, normal), 25);
        assert_eq!(
            clock.plan(
                1_015,
                FramePacing {
                    slow_motion: true,
                    ..normal
                }
            ),
            385
        );
    }

    #[test]
    fn fast_paths_and_host_deadline_override_local_pacing() {
        let mut clock = FrameClock::new();
        clock.begin(5_000);
        let normal = FramePacing {
            fast_forward_requested: false,
            headless: false,
            engine_fast_forward: false,
            slow_motion: false,
            host_deadline_ms: None,
        };
        assert_eq!(
            clock.plan(
                5_010,
                FramePacing {
                    headless: true,
                    ..normal
                }
            ),
            0
        );
        assert_eq!(
            clock.plan(
                5_010,
                FramePacing {
                    host_deadline_ms: Some(5_023),
                    ..normal
                }
            ),
            13
        );
    }

    #[test]
    fn multiplayer_clock_corrections_never_block_a_whole_second_of_ingress() {
        let mut clock = FrameClock::new();
        clock.begin(5_000);
        for deadline in [5_964, 6_308, 65_000] {
            assert_eq!(
                clock.plan(
                    5_000,
                    FramePacing {
                        fast_forward_requested: false,
                        headless: false,
                        engine_fast_forward: false,
                        slow_motion: false,
                        host_deadline_ms: Some(deadline),
                    }
                ),
                robin_engine::engine::FRAME_TIME_MS,
                "the next iteration must service control messages before continuing the wait"
            );
        }
    }

    #[test]
    fn explicit_frame_phases_advance_in_order() {
        let mut phase = MissionPhase::Input;
        transition_phase(&mut phase, MissionPhase::Input, MissionPhase::Simulation);
        transition_phase(
            &mut phase,
            MissionPhase::Simulation,
            MissionPhase::Bookkeeping,
        );
        transition_phase(
            &mut phase,
            MissionPhase::Bookkeeping,
            MissionPhase::Presentation,
        );
        assert_eq!(phase, MissionPhase::Presentation);
    }

    #[test]
    #[should_panic(expected = "invalid mission frame phase transition")]
    fn explicit_frame_phases_reject_out_of_order_work() {
        let mut phase = MissionPhase::Input;
        transition_phase(
            &mut phase,
            MissionPhase::Simulation,
            MissionPhase::Bookkeeping,
        );
    }
}

impl MissionFrame {
    pub(super) fn refresh_live_sound_boundary(
        &mut self,
        engine: &Engine,
        assets: &LevelAssets,
        resolves_live_sound: bool,
    ) {
        super::tick::refresh_live_sound_boundary(
            &mut self.external_facts.sound_boundary,
            engine,
            assets,
            resolves_live_sound,
        );
    }
}

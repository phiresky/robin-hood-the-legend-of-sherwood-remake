//! Multiplayer session helpers extracted from `game_session`:
//! transport setup, per-frame net input drain, and rollback on
//! late inputs.

use super::runtime::TimelineFrame;
use crate::host::Host;
use crate::rewind::RewindBuffer;
use robin_engine::engine::{
    Ambiance, Engine, LevelAssets, SnapshotGridComponent, SnapshotRestoreError,
};
use robin_engine::engine_manager as engine_manager_api;
use robin_engine::player_command::PlayerCommand;
use robin_engine::player_command::PlayerInput;
use robin_engine::sim_timeline::RestorePolicy;
use robin_engine::spellforge::SpellforgeRuntime;
use serde::{Deserialize, Serialize};
use std::sync::Arc;
use std::time::Duration;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) enum MultiplayerAdmissionEvent {
    Disconnected,
    InitialSnapshotAdopted { frame: u32 },
    HostResynchronizing { frame: u32 },
    BeginSim { frame: u32, start_epoch_ms: u64 },
}

fn canonicalize_player_input_order(inputs: &mut Vec<PlayerInput>) {
    inputs.sort_by_key(|input| input.player_id.0);
}

fn incompatible_snapshot(
    frame: u32,
    host: Ambiance,
    client: Ambiance,
    source: SnapshotRestoreError,
) -> SessionProtocolFailure {
    if host != client
        && matches!(
            source,
            SnapshotRestoreError::FastGridLengthMismatch {
                component: SnapshotGridComponent::Sectors,
                ..
            }
        )
    {
        SessionProtocolFailure::ShadowSectorMismatch {
            frame,
            host,
            client,
            source,
        }
    } else if frame == 0 {
        SessionProtocolFailure::InitialSnapshotIncompatible(source)
    } else {
        SessionProtocolFailure::SnapshotIncompatible { frame, source }
    }
}

/// Why an authoritative multiplayer mission session failed.
///
/// Not serde: carries the transport's `NetFatal` and source errors.
#[derive(Debug, thiserror::Error)]
pub(crate) enum MultiplayerSessionError {
    /// Stop this drain with the replacement snapshot still queued. The
    /// interactive mission owner rebuilds the destination before consuming it.
    #[error("reconnected campaign requires a new mission")]
    RebuildCampaignMission,
    /// The running session broke a protocol, transport or snapshot rule.
    #[error("multiplayer protocol failure: {0}")]
    Protocol(#[from] SessionProtocolFailure),
    /// The session could not be established before Engine construction.
    #[error(transparent)]
    Setup(#[from] SessionSetupFailure),
}

/// Payload of [`MultiplayerSessionError::Protocol`]. Each `Display` is the
/// text that followed "multiplayer protocol failure: " before these errors
/// were typed.
#[derive(Debug, thiserror::Error)]
pub(crate) enum SessionProtocolFailure {
    #[error("fatal multiplayer session error: transport worker closed its event channel")]
    TransportClosed,
    #[error("fatal multiplayer session error: {0}")]
    TransportFatal(#[source] robin_engine::multiplayer::NetFatal),
    #[error(
        "fatal multiplayer session error: Welcome/reconnect mission construction state changed"
    )]
    MissionConfigChanged,
    #[error(
        "fatal multiplayer session error: host offered distributed mod {} after gameplay admission",
        robin_engine::spellforge::hex_hash(.full_mod_sha256)
    )]
    LateContentOffer { full_mod_sha256: [u8; 32] },
    #[error(
        "fatal multiplayer session error: host sent distributed-mod chunk {} at offset {offset} after gameplay admission",
        robin_engine::spellforge::hex_hash(.full_mod_sha256)
    )]
    LateContentChunk {
        full_mod_sha256: [u8; 32],
        offset: u64,
    },
    /// A session invariant the host must uphold was violated.
    #[error("{0}")]
    Invariant(&'static str),
    /// An engine channel operation failed; the engine reports it as text.
    #[error("{context}: {detail}")]
    Channel {
        context: &'static str,
        detail: String,
    },
    /// The engine snapshot codec reports decode failures as text.
    #[error("multiplayer: failed to deserialize frame-0 host snapshot: {0}")]
    InitialSnapshotDecode(String),
    #[error("multiplayer: failed to deserialize host snapshot at frame {frame}: {detail}")]
    SnapshotDecode { frame: u32, detail: String },
    #[error("multiplayer: failed to attach frame-0 Spellforge runtime: {0}")]
    InitialSpellforgeAttach(String),
    #[error("multiplayer: failed to attach Spellforge runtime at frame {frame}: {detail}")]
    SpellforgeAttach { frame: u32, detail: String },
    #[error(
        "multiplayer: rejected incompatible frame-0 host snapshot: {0}. Host and client must use matching game data and mission mods; check for local overlays replacing the selected level"
    )]
    InitialSnapshotIncompatible(#[source] robin_engine::engine::SnapshotRestoreError),
    #[error("multiplayer: rejected incompatible host snapshot at frame {frame}: {source}")]
    SnapshotIncompatible {
        frame: u32,
        #[source]
        source: robin_engine::engine::SnapshotRestoreError,
    },
    #[error(
        "multiplayer: incompatible shadow sectors at frame {frame}. The host started with {host:?} ambience and the client with {client:?}. Match the mission files and ambience mods on both machines. {source}"
    )]
    ShadowSectorMismatch {
        frame: u32,
        host: Ambiance,
        client: Ambiance,
        #[source]
        source: SnapshotRestoreError,
    },
    #[error("multiplayer snapshot transition payload is invalid: {0}")]
    TransitionPayload(#[source] serde_json::Error),
    /// anyhow keeps its context chain only in the alternate format.
    #[error("multiplayer snapshot transition current schema is invalid: {0:#}")]
    TransitionSchema(anyhow::Error),
    #[error("multiplayer campaign snapshot is invalid: {0}")]
    CampaignSnapshotDecode(String),
    #[error("multiplayer campaign snapshot cannot be adopted: {0}")]
    CampaignSnapshotAdopt(#[source] robin_engine::engine::SnapshotRestoreError),
    /// The host transport reports a rejected commit as text.
    #[error("{0}")]
    TransitionCommit(String),
    #[error("invalid multiplayer admission ordering: state {state:?}, event {event:?}")]
    AdmissionOrdering {
        state: super::runtime::MultiplayerAdmission,
        event: MultiplayerAdmissionEvent,
    },
}

/// Why a multiplayer session could not be established. Each `Display` is
/// the exact text the setup path reported before these errors were typed.
#[cfg_attr(
    not(all(feature = "multiplayer", not(target_arch = "wasm32"))),
    allow(
        dead_code,
        reason = "browser builds never host and builds without multiplayer only refuse"
    )
)]
#[derive(Debug, thiserror::Error)]
pub(crate) enum SessionSetupFailure {
    /// The launch requests an impossible multiplayer combination.
    #[error("{0}")]
    InvalidLaunch(std::borrow::Cow<'static, str>),
    /// This build or platform cannot provide the requested role.
    #[cfg_attr(
        all(feature = "multiplayer", not(target_arch = "wasm32")),
        allow(
            dead_code,
            reason = "only browser builds and builds without multiplayer refuse a role"
        )
    )]
    #[error("{0}")]
    Unavailable(&'static str),
    /// The multiplayer transport refused the operation.
    #[error(transparent)]
    Multiplayer(#[from] crate::multiplayer::MultiplayerError),
    #[error("multiplayer: {context}: {source}")]
    Transport {
        context: &'static str,
        #[source]
        source: crate::multiplayer::MultiplayerError,
    },
    /// Starting or connecting the transport failed.
    #[error("multiplayer: {context}: {source}")]
    Io {
        context: std::borrow::Cow<'static, str>,
        #[source]
        source: std::io::Error,
    },
    /// A local collaborator (application context, engine channels,
    /// distributed-mod admission) reported its failure as text.
    #[error("multiplayer: {context}: {detail}")]
    Local {
        context: &'static str,
        detail: String,
    },
    /// The engine channel refused the session identity; it reports text.
    #[error("multiplayer: {0}")]
    SessionIdentity(String),
    /// The launch's preparation file system is unavailable.
    #[error("{0}")]
    Preparation(String),
    /// Offered or preflighted host content does not match.
    #[error("multiplayer: {0}")]
    Content(std::borrow::Cow<'static, str>),
    #[error("multiplayer: {0}")]
    WelcomeTimeout(&'static str),
    #[error("multiplayer: authoritative Welcome is not available")]
    WelcomeUnavailable,
    #[error("multiplayer: host mission `{host}` does not match requested mission `{requested}`")]
    MissionMismatch { host: String, requested: String },
    #[error(
        "multiplayer: host requires voice pack `{0}` for deterministic speech timing, but that validated pack is not installed"
    )]
    MissingVoicePack(String),
}

fn require_protocol(condition: bool, message: &'static str) -> Result<(), MultiplayerSessionError> {
    if condition {
        Ok(())
    } else {
        Err(SessionProtocolFailure::Invariant(message).into())
    }
}

/// An engine channel call failed with text `detail`.
fn channel_failure(context: &'static str, detail: String) -> MultiplayerSessionError {
    SessionProtocolFailure::Channel { context, detail }.into()
}

/// Stop prediction immediately; the existing transport recovery supplies a
/// fresh host snapshot and readiness barrier before gameplay resumes.
pub(super) fn reconnect_desynced_client(
    host: &mut Host,
    timeline: &mut super::runtime::TimelineRuntime,
    reason: String,
) -> Result<(), MultiplayerSessionError> {
    let seat = host.transport.local_seat();
    require_protocol(
        seat != robin_engine::player_command::PlayerId::HOST,
        "authoritative host cannot recover from a client hash mismatch",
    )?;
    let net = host
        .transport
        .net()
        .expect("hash comparison requires a session");
    net.reconnect_for_snapshot(seat, reason)
        .map_err(|error| channel_failure("failed to request desync snapshot recovery", error))?;
    net.set_gameplay_input_enabled(false);
    host.transport.await_authoritative_snapshot();
    timeline.network_mut().abandon_prediction();
    timeline.apply_multiplayer_admission_events(&[MultiplayerAdmissionEvent::Disconnected])?;
    Ok(())
}

pub(crate) struct NetDrainResult {
    /// Inputs scheduled for the current frame. The caller applies these
    /// and records them in the per-frame command log.
    pub inputs: Vec<PlayerInput>,
    /// True when multiplayer adopted or rewound simulation state. Any
    /// short-horizon diagnostic history captured before that point
    /// belongs to the previous timeline and must be discarded.
    pub rewrote_sim_state: bool,
    /// Admission events in exact wire-drain order. Snapshot events are only
    /// emitted after decode and adoption have succeeded.
    pub(super) admission_events: Vec<MultiplayerAdmissionEvent>,
    /// Network-owned pause sources after admission and host-clock scheduling.
    pub(super) pause_simulation: bool,
    /// Latest host clock phase sample observed this drain:
    /// `(host_frame, ms_until_next_frame)`.
    pub latest_host_clock_sample: Option<(u32, u32)>,
    /// Rollback diagnostic from this drain, if a late input rewrote
    /// the local timeline.
    pub rollback: Option<MultiplayerRollbackTelemetry>,
    /// Authoritative wire cursor adopted during this drain. The timeline
    /// owner applies this after all events have been processed.
    pub(super) adopted_frame: Option<u32>,
}

#[derive(Clone, Debug)]
pub(crate) struct MultiplayerRollbackTelemetry {
    pub(super) path: &'static str,
    pub(super) earliest_frame: u32,
    pub(super) target_frame: u32,
    pub(super) late_input_count: usize,
    pub(super) replayed_frames: u32,
    /// Whole rollback, including the restore and every replayed frame.
    pub(super) total: Duration,
    pub(super) restore: Duration,
    /// Every replayed frame together; the four fields below split it.
    pub(super) replay: Duration,
    pub(super) replay_remember: Duration,
    pub(super) replay_command_lookup: Duration,
    pub(super) replay_apply: Duration,
    pub(super) replay_tick: Duration,
}

/// Engine replay timings arrive as raw microsecond counts.
// TODO: switch `robin_engine::sim_timeline::ReplayFrameTiming` to `Duration`
// fields as well; it is outside this module's ownership.
fn duration_from_micros(micros: u128) -> Duration {
    Duration::from_micros(
        u64::try_from(micros).expect("replay frame timing exceeds the u64 microsecond range"),
    )
}

/// Attach the host snapshot's exact embedded Spellforge package before the
/// normal immutable-asset compatibility preflight runs.
///
/// Peers deliberately do not need a second local copy of a custom-mission
/// archive: the versioned package bytes are authoritative engine state and
/// are already covered by the snapshot hash. The gameplay setting remains a
/// local opt-out, so a peer that disabled Spellforge rejects the session
/// instead of silently executing downloaded mission code.
fn attach_snapshot_spellforge_runtime(
    snapshot: &Engine,
    assets: &mut Arc<LevelAssets>,
    spellforge_enabled: impl FnOnce() -> Result<bool, String>,
) -> Result<(), String> {
    let Some(package) = snapshot.spellforge_package() else {
        return Ok(());
    };
    if assets.attachments.spellforge_runtime.is_some() {
        return Ok(());
    }
    if !spellforge_enabled()? {
        return Err(format!(
            "host snapshot requires Spellforge package {}, but Spellforge missions are disabled in Gameplay settings",
            robin_engine::spellforge::hex_hash(&package.sha256)
        ));
    }

    let runtime: Arc<dyn SpellforgeRuntime> = Arc::new(
        robin_spellforge::SpellforgeRuntime51::new(package.as_ref().clone())
            .map_err(|error| format!("host package validation failed: {error}"))?,
    );
    runtime.set_name_bindings(assets.scripts.names.as_ref().clone());
    Arc::make_mut(assets).attachments.spellforge_runtime = Some(runtime);
    Ok(())
}

/// Drain pending wire events from the multiplayer transport into current
/// frame inputs and apply any required network state corrections.
///
/// Also folds `AssignedLocalSeat` events (late seat-assignment
/// races) into `host.transport.local_seat()` and logs other diagnostic events.
/// Native and browser disconnects remain synchronized only while their real
/// transport reconnect loops are active. Both abandon the old prediction
/// future and wait for an authoritative replacement snapshot.
pub(super) fn drain_net_inputs(
    host: &mut Host,
    manager: &mut engine_manager_api::EngineManager,
    current_frame: u32,
    network: &mut super::runtime::reconciliation::NetworkReconciliation,
    assets: &mut Arc<LevelAssets>,
    rewind_buffer: &mut RewindBuffer,
) -> Result<NetDrainResult, MultiplayerSessionError> {
    if host.transport.net().is_none() {
        // Not in a session — drain anything sitting in pending and
        // return.  Pending should be empty in single-player but is
        // safe to flush.
        return Ok(NetDrainResult {
            inputs: network.take_inputs(TimelineFrame::from_wire(current_frame)),
            rewrote_sim_state: false,
            admission_events: Vec::new(),
            pause_simulation: false,
            latest_host_clock_sample: None,
            rollback: None,
            adopted_frame: None,
        });
    }

    // 1. Drain transport into "future" and "late" buckets.
    let mut drain = NetDrain {
        host,
        manager,
        network,
        assets,
        rewind_buffer,
        late_inputs: Vec::new(),
        rewrote_sim_state: false,
        admission_events: Vec::new(),
        latest_host_clock_sample: None,
        rollback_telemetry: None,
        effective_frame: current_frame,
    };
    loop {
        let event = match drain
            .host
            .transport
            .net()
            .expect("session channel remains installed during event drain")
            .try_recv_event()
        {
            Ok(event) => event,
            Err(std::sync::mpsc::TryRecvError::Empty) => break,
            Err(std::sync::mpsc::TryRecvError::Disconnected) => {
                return Err(SessionProtocolFailure::TransportClosed.into());
            }
        };
        drain.handle_event(event)?;
    }

    // 2. Late-input rollback.  Splice every late input into the
    //    rewind buffer's command log at its target frame, then
    //    reconstruct the engine state at `sim_frame` once.  Multiple
    //    splices share one rewind because `rewind_to` replays from
    //    snapshot through the entire log.
    if !drain.late_inputs.is_empty() {
        drain.rollback_late_inputs()?;
    }

    // 3. Return inputs scheduled for this frame.  The caller applies
    //    them to the live engine and folds them into `frame_cmds` so
    //    the recorder + rewind buffer capture them.
    let NetDrain {
        network,
        rewrote_sim_state,
        admission_events,
        latest_host_clock_sample,
        rollback_telemetry,
        effective_frame,
        ..
    } = drain;
    let mut due_inputs = network.take_inputs(TimelineFrame::from_wire(effective_frame));
    canonicalize_player_input_order(&mut due_inputs);

    Ok(NetDrainResult {
        inputs: due_inputs,
        rewrote_sim_state,
        admission_events,
        pause_simulation: false,
        latest_host_clock_sample,
        rollback: rollback_telemetry,
        adopted_frame: (effective_frame != current_frame).then_some(effective_frame),
    })
}

/// One [`drain_net_inputs`] pass inside an admitted session: the borrowed
/// simulation owners plus the accumulators its phases share. Every method
/// runs statements in the order the single inline function ran them; an
/// `Err` return ends the drain at the same point.
///
/// Not serde: a call-scoped bundle of borrowed process resources.
struct NetDrain<'a> {
    host: &'a mut Host,
    manager: &'a mut engine_manager_api::EngineManager,
    network: &'a mut super::runtime::reconciliation::NetworkReconciliation,
    assets: &'a mut Arc<LevelAssets>,
    rewind_buffer: &'a mut RewindBuffer,
    late_inputs: Vec<(u32, PlayerInput)>,
    rewrote_sim_state: bool,
    admission_events: Vec<MultiplayerAdmissionEvent>,
    latest_host_clock_sample: Option<(u32, u32)>,
    rollback_telemetry: Option<MultiplayerRollbackTelemetry>,
    /// Local timeline cursor; snapshot adoption and `BeginSim` move it.
    effective_frame: u32,
}

impl NetDrain<'_> {
    /// Phase 1: fold one drained transport event.
    fn handle_event(
        &mut self,
        event: crate::multiplayer::NetEvent,
    ) -> Result<(), MultiplayerSessionError> {
        use crate::multiplayer::NetEvent;

        match event {
            NetEvent::Latency { from, nonce, reply } => {
                if reply {
                    if self.host.frontend.pending_pings.get(&from.0) == Some(&nonce) {
                        let now = crate::window::process_uptime_ms();
                        self.host
                            .frontend
                            .peer_rtt
                            .insert(from.0, (now.wrapping_sub(nonce), now));
                        self.host.frontend.pending_pings.remove(&from.0);
                    }
                } else if let Some(net) = self.host.transport.net() {
                    if let Err(error) =
                        net.outgoing
                            .send(robin_engine::multiplayer::NetOutbound::Latency {
                                to: from,
                                nonce,
                                reply: true,
                            })
                    {
                        tracing::warn!(%error, "latency reply failed");
                    }
                }
            }
            NetEvent::Input {
                server_frame,
                origin_frame,
                target_frame,
                input,
            } => {
                if self.host.transport.local_seat() == robin_engine::player_command::PlayerId::HOST
                    && self.host.transport.reconnecting()
                {
                    // The replacement snapshot is already published. Events
                    // queued before the outbound disconnect must not mutate
                    // it through either a late rollback or a future command.
                    tracing::warn!(
                        target_frame,
                        origin_frame,
                        "multiplayer: discarded input from abandoned host prediction during snapshot resynchronization"
                    );
                    return Ok(());
                }
                match &input.command {
                    PlayerCommand::ConnectSeat { nickname, .. } => self
                        .host
                        .frontend
                        .diagnostics_mut()
                        .queue_console_output(format!("{nickname} connected")),
                    PlayerCommand::DisconnectSeat { player_id } => {
                        let name = self
                            .manager
                            .engine
                            .seat(*player_id)
                            .map(|s| s.nickname.clone())
                            .unwrap_or_else(|| format!("Player {}", player_id.0 + 1));
                        self.host
                            .frontend
                            .diagnostics_mut()
                            .queue_console_output(format!("{name} disconnected"));
                    }
                    _ => {}
                }
                let effective_frame = self.effective_frame;
                if target_frame >= effective_frame {
                    self.network
                        .queue_input(TimelineFrame::from_wire(target_frame), input);
                } else {
                    tracing::info!(
                        local_frame = effective_frame,
                        server_frame,
                        origin_frame,
                        target_frame,
                        late_by = effective_frame.saturating_sub(target_frame),
                        local_minus_server = effective_frame as i64 - server_frame as i64,
                        local_minus_origin = effective_frame as i64 - origin_frame as i64,
                        "multiplayer late input received"
                    );
                    self.late_inputs.push((target_frame, input));
                }
            }
            NetEvent::AssignedLocalSeat(seat) => {
                tracing::info!(?seat, "multiplayer: local seat assigned (late)");
                self.host.transport.confirm_local_seat(seat);
            }
            NetEvent::Note(s) => self.host.frontend.diagnostics_mut().queue_console_output(s),
            NetEvent::Disconnected => {
                self.host
                    .frontend
                    .diagnostics_mut()
                    .queue_console_output("Disconnected; reconnecting…".into());
                tracing::warn!(
                    "multiplayer: peer disconnected — transport will auto-reconnect; \
                     simulation is held until an authoritative snapshot arrives"
                );
                self.host.transport.on_stream_disconnect();
                self.admission_events
                    .push(MultiplayerAdmissionEvent::Disconnected);
                // Everything derived from the disconnected process's future
                // is invalid. Events already drained from that generation
                // occur before Disconnected and are removed here; events from
                // the replacement stream arrive afterward.
                self.late_inputs.clear();
                self.network.abandon_prediction();
                *self.rewind_buffer = RewindBuffer::new();
                self.latest_host_clock_sample = None;
                self.rewrote_sim_state = true;
            }
            NetEvent::Reconnected => {
                self.host
                    .frontend
                    .diagnostics_mut()
                    .queue_console_output("Reconnected; synchronizing game…".into());
                tracing::info!("multiplayer: transport reconnected; awaiting host snapshot");
                self.host
                    .transport
                    .net()
                    .expect("reconnected transport retains channels")
                    .resend_pending_modal_proposals()
                    .map_err(|error| {
                        channel_failure("failed to recover modal acknowledgements", error)
                    })?;
            }
            NetEvent::MissionConfig {
                mission_id,
                rng_seed,
                sim_config,
                speech_timing_locale,
            } => {
                let transport = &mut self.host.transport;
                if transport.mission_sim_config() != Some(sim_config)
                    || transport.speech_timing_locale() != speech_timing_locale.as_deref()
                {
                    return Err(SessionProtocolFailure::MissionConfigChanged.into());
                }
                let changed_map = transport.mission_id() != Some(mission_id.as_str());
                if (changed_map || transport.mission_seed() != Some(rng_seed))
                    && !transport.accept_reconnect_mission(mission_id, rng_seed)
                {
                    return Err(SessionProtocolFailure::MissionConfigChanged.into());
                }
                if changed_map {
                    let net = transport
                        .net()
                        .expect("reconnect retains admitted channels");
                    net.set_gameplay_input_enabled(false);
                    net.reset_campaign_modal_journal().map_err(|error| {
                        channel_failure("failed to retire old mission modals", error)
                    })?;
                    return Err(MultiplayerSessionError::RebuildCampaignMission);
                }
            }
            NetEvent::ContentOffer(offer) => {
                return Err(SessionProtocolFailure::LateContentOffer {
                    full_mod_sha256: offer.full_mod_sha256,
                }
                .into());
            }
            NetEvent::ContentChunk(robin_engine::multiplayer::ContentChunk {
                full_mod_sha256,
                offset,
                ..
            }) => {
                return Err(SessionProtocolFailure::LateContentChunk {
                    full_mod_sha256,
                    offset,
                }
                .into());
            }
            NetEvent::Fatal(fatal) => {
                return Err(SessionProtocolFailure::TransportFatal(fatal).into());
            }
            NetEvent::InitialSnapshot {
                frame,
                engine_bytes,
            } => self.on_initial_snapshot(frame, engine_bytes)?,
            NetEvent::PeerStateHash(robin_engine::multiplayer::StateHashReport {
                frame,
                hash,
                clock_frame,
                ms_until_next_frame,
            }) => {
                if let Some(hash) = hash {
                    self.network.admit_remote_hash(frame, hash);
                }
                if let (Some(clock_frame), Some(ms_until_next_frame)) =
                    (clock_frame, ms_until_next_frame)
                {
                    self.latest_host_clock_sample = Some((clock_frame, ms_until_next_frame));
                }
            }
            NetEvent::BeginSim {
                frame,
                start_epoch_ms,
            } => {
                if self.host.transport.has_snapshot_transition() {
                    // A reconnect can carry a cached start barrier after the
                    // transition prepare. Only its matching commit may release
                    // the prepared payload; this old mission must stay paused.
                    tracing::debug!(frame, "ignoring cached BeginSim during snapshot transition");
                    return Ok(());
                }
                self.host.transport.begin_simulation();
                tracing::info!(
                    frame,
                    start_epoch_ms,
                    "multiplayer: begin-sim barrier released"
                );
                if self.effective_frame != frame {
                    self.effective_frame = frame;
                    let adopted = TimelineFrame::from_wire(frame);
                    self.network.adopt_snapshot(adopted, false);
                    self.rewind_buffer.clear_recent_checkpoints();
                    self.rewrote_sim_state = true;
                }
                self.admission_events
                    .push(MultiplayerAdmissionEvent::BeginSim {
                        frame,
                        start_epoch_ms,
                    });
            }
            NetEvent::PrepareSnapshotTransition { id, payload } => {
                self.on_prepare_snapshot_transition(id, payload)?;
            }
            NetEvent::CommitSnapshotTransition { id } => {
                self.host
                    .transport
                    .commit_snapshot_transition(id)
                    .map_err(SessionProtocolFailure::TransitionCommit)?;
            }
            event @ (NetEvent::ModalProposal { .. }
            | NetEvent::ModalDecision { .. }
            | NetEvent::ModalProgress(_)) => {
                self.host
                    .transport
                    .net()
                    .expect("admitted session retains its channels")
                    .defer_modal_event(event)
                    .map_err(|error| {
                        channel_failure("fatal multiplayer modal routing error", error)
                    })?;
            }
        }
        Ok(())
    }

    /// Phase 1, `InitialSnapshot`: adopt (or confirm) the host's engine
    /// snapshot. Returning `Ok` early matches the inline loop's `continue`.
    fn on_initial_snapshot(
        &mut self,
        frame: u32,
        engine_bytes: Vec<u8>,
    ) -> Result<(), MultiplayerSessionError> {
        let effective_frame = self.effective_frame;
        let replacing_prediction_future = self.host.transport.reconnecting();
        if frame < effective_frame && !replacing_prediction_future {
            tracing::debug!(
                frame,
                local_timeline_frame = effective_frame,
                "multiplayer: ignoring stale host engine snapshot"
            );
            return Ok(());
        }
        // Frame-0 fast path: if local init already matches the
        // host, avoid replacing the just-loaded engine. If it
        // differs, adopt the host snapshot before simulation
        // begins; decoded snapshots now reattach LevelAssets
        // cleanly, so this is the same path as mid-mission
        // rejoin without advancing the frame cursor.
        if frame == 0 && effective_frame == 0 {
            return self.on_frame_zero_snapshot(frame, &engine_bytes, replacing_prediction_future);
        }

        // Mid-mission rejoin (frame > 0): atomically adopt the host's
        // snapshot after attaching immutable script/grid/sprite data
        // once from the locally loaded LevelAssets.
        match Engine::decode_native_snapshot(&engine_bytes) {
            Ok(snapshot) => {
                let host = &*self.host;
                if let Err(error) =
                    attach_snapshot_spellforge_runtime(&snapshot, self.assets, || {
                        host.application_context().with_active_profile(|profile| {
                            profile.gameplay_config.enable_spellforge_missions
                        })
                    })
                {
                    return Err(SessionProtocolFailure::SpellforgeAttach {
                        frame,
                        detail: error,
                    }
                    .into());
                }
                let host_ambiance = snapshot.initial_mission_ambiance();
                match Engine::adopt_authoritative_snapshot(snapshot, self.assets.as_ref()) {
                    Ok(adopted_engine) => {
                        self.manager.engine = adopted_engine;
                        self.admission_events
                            .push(MultiplayerAdmissionEvent::InitialSnapshotAdopted { frame });
                        let adopted_hash = robin_engine::replay::state_hash(&self.manager.engine);
                        tracing::info!(
                            frame,
                            local_timeline_frame = effective_frame,
                            bytes = engine_bytes.len(),
                            adopted_hash = format!("{adopted_hash:016x}"),
                            "multiplayer: adopting host's engine snapshot"
                        );
                        self.effective_frame = frame;
                        if let Some(net) = self.host.transport.net() {
                            net.send_ready_to_sim(frame).map_err(|error| {
                                channel_failure(
                                    "fatal multiplayer readiness publication failure",
                                    error,
                                )
                            })?;
                        }
                        *self.rewind_buffer = RewindBuffer::new();
                        self.rewind_buffer
                            .seed_initial_anchor(frame, &self.manager.engine);
                        self.network.adopt_snapshot(
                            TimelineFrame::from_wire(frame),
                            replacing_prediction_future,
                        );
                        self.rewrote_sim_state = true;
                    }
                    Err(error) => {
                        return Err(incompatible_snapshot(
                            frame,
                            host_ambiance,
                            self.manager.engine.initial_mission_ambiance(),
                            error,
                        )
                        .into());
                    }
                }
            }
            Err(e) => {
                return Err(SessionProtocolFailure::SnapshotDecode { frame, detail: e }.into());
            }
        }
        Ok(())
    }

    /// Frame-0 branch of [`Self::on_initial_snapshot`].
    fn on_frame_zero_snapshot(
        &mut self,
        frame: u32,
        engine_bytes: &[u8],
        replacing_prediction_future: bool,
    ) -> Result<(), MultiplayerSessionError> {
        let local_hash = robin_engine::replay::state_hash(&self.manager.engine);
        match Engine::decode_native_snapshot(engine_bytes) {
            Ok(snapshot) => {
                let snap_hash = robin_engine::replay::state_hash(&snapshot);
                if local_hash == snap_hash {
                    self.admission_events
                        .push(MultiplayerAdmissionEvent::InitialSnapshotAdopted { frame });
                    tracing::info!(
                        hash = format!("{local_hash:016x}"),
                        "multiplayer: skipping frame-0 snapshot adopt; \
                         local engine already matches host"
                    );
                    if let Some(net) = self.host.transport.net() {
                        net.send_ready_to_sim(frame).map_err(|error| {
                            channel_failure(
                                "fatal multiplayer readiness publication failure",
                                error,
                            )
                        })?;
                    }
                    if replacing_prediction_future {
                        *self.rewind_buffer = RewindBuffer::new();
                        self.rewind_buffer
                            .seed_initial_anchor(frame, &self.manager.engine);
                        self.network.abandon_prediction();
                        self.rewrote_sim_state = true;
                    }
                } else {
                    let host = &*self.host;
                    if let Err(error) =
                        attach_snapshot_spellforge_runtime(&snapshot, self.assets, || {
                            host.application_context().with_active_profile(|profile| {
                                profile.gameplay_config.enable_spellforge_missions
                            })
                        })
                    {
                        return Err(SessionProtocolFailure::InitialSpellforgeAttach(error).into());
                    }
                    let host_ambiance = snapshot.initial_mission_ambiance();
                    match Engine::adopt_authoritative_snapshot(snapshot, self.assets.as_ref()) {
                        Ok(adopted) => {
                            self.manager.engine = adopted;
                            self.admission_events
                                .push(MultiplayerAdmissionEvent::InitialSnapshotAdopted { frame });
                            let adopted_hash =
                                robin_engine::replay::state_hash(&self.manager.engine);
                            tracing::info!(
                                local = format!("{local_hash:016x}"),
                                snap = format!("{snap_hash:016x}"),
                                adopted = format!("{adopted_hash:016x}"),
                                "multiplayer: adopted frame-0 host snapshot after \
                                 local init diverged"
                            );
                            *self.rewind_buffer = RewindBuffer::new();
                            self.rewind_buffer
                                .seed_initial_anchor(frame, &self.manager.engine);
                            self.network.adopt_snapshot(
                                TimelineFrame::from_wire(frame),
                                replacing_prediction_future,
                            );
                            self.rewrote_sim_state = true;
                            if let Some(net) = self.host.transport.net() {
                                net.send_ready_to_sim(frame).map_err(|error| {
                                    channel_failure(
                                        "fatal multiplayer readiness publication failure",
                                        error,
                                    )
                                })?;
                            }
                        }
                        Err(error) => {
                            return Err(incompatible_snapshot(
                                frame,
                                host_ambiance,
                                self.manager.engine.initial_mission_ambiance(),
                                error,
                            )
                            .into());
                        }
                    }
                }
            }
            Err(e) => {
                return Err(SessionProtocolFailure::InitialSnapshotDecode(e).into());
            }
        }
        Ok(())
    }

    /// Phase 1, `PrepareSnapshotTransition`: validate the exact transition
    /// payload, park it on the transport and acknowledge it.
    fn on_prepare_snapshot_transition(
        &mut self,
        id: robin_engine::multiplayer::SnapshotTransitionId,
        payload: robin_engine::multiplayer::SnapshotTransitionPayload,
    ) -> Result<(), MultiplayerSessionError> {
        let host = &mut *self.host;
        let assets = &*self.assets;
        require_protocol(
            host.transport.local_seat() != robin_engine::player_command::PlayerId::HOST,
            "authoritative host received its own snapshot transition prepare",
        )?;
        require_protocol(
            id.session_id
                == host
                    .transport
                    .net()
                    .expect("admitted session retains its channels")
                    .session_id()
                    .map_err(|error| {
                        channel_failure("snapshot transition is missing session identity", error)
                    })?,
            "snapshot transition prepare belongs to another session",
        )?;
        require_protocol(
            !host.transport.has_snapshot_transition(),
            "received a second snapshot transition while one is pending",
        )?;
        let payload = match payload {
            robin_engine::multiplayer::SnapshotTransitionPayload::Save {
                mission_id,
                save_bytes,
            } => {
                let save: crate::save_file::GameSaveFile = serde_json::from_slice(&save_bytes)
                    .map_err(SessionProtocolFailure::TransitionPayload)?;
                save.validate_current_schema()
                    .map_err(SessionProtocolFailure::TransitionSchema)?;
                require_protocol(
                    save.header.mission_id == mission_id,
                    "snapshot transition wire mission differs from its exact payload",
                )?;
                // Do not consult the active mission's profile graph at
                // this network boundary. Once every peer commits, the
                // session exits, drops its old mount, restores the
                // exact descriptor, and only then validates/rebuilds
                // the saved profile before constructing an Engine.
                // Typed decoding preserves the received values. Property maps
                // have no canonical wire order, so re-encoding is not a valid
                // identity check for the immutable payload just validated.
                crate::host::PendingSnapshotTransitionPayload::Save {
                    load: crate::host::SnapshotSave::Remote(Box::new(save)),
                }
            }
            robin_engine::multiplayer::SnapshotTransitionPayload::CampaignExit {
                exit_code,
                engine_bytes,
            } => {
                require_protocol(
                    matches!(
                        exit_code,
                        robin_engine::game_operation::GameCode::LevelInterrupted
                            | robin_engine::game_operation::GameCode::LevelSucceeded
                            | robin_engine::game_operation::GameCode::LevelFailed
                    ),
                    "campaign transition requires a mission exit",
                )?;
                let decoded = Engine::decode_native_snapshot(&engine_bytes)
                    .map_err(SessionProtocolFailure::CampaignSnapshotDecode)?;
                let received_hash = robin_engine::replay::state_hash(&decoded);
                let adopted = Engine::adopt_authoritative_snapshot(decoded, assets)
                    .map_err(SessionProtocolFailure::CampaignSnapshotAdopt)?;
                require_protocol(
                    robin_engine::replay::state_hash(&adopted) == received_hash,
                    "campaign transition state changed during level attachment",
                )?;
                crate::host::PendingSnapshotTransitionPayload::CampaignExit {
                    exit_code,
                    engine: Some(Box::new(adopted)),
                }
            }
        };
        host.transport
            .prepare_snapshot_transition(crate::host::PendingSnapshotTransition::new(id, payload));
        host.transport
            .net()
            .expect("prepared transition retains session")
            .acknowledge_snapshot_transition(id)
            .map_err(|error| {
                channel_failure(
                    "failed to acknowledge multiplayer snapshot transition",
                    error,
                )
            })?;
        Ok(())
    }

    /// Phase 2: late-input rollback over the collected `late_inputs`.
    fn rollback_late_inputs(&mut self) -> Result<(), MultiplayerSessionError> {
        let effective_frame = self.effective_frame;
        let host = &mut *self.host;
        let manager = &mut *self.manager;
        let network = &mut *self.network;
        let assets = &*self.assets;
        let rewind_buffer = &mut *self.rewind_buffer;
        let mut late_inputs = std::mem::take(&mut self.late_inputs);
        let mut indexed: Vec<(usize, (u32, PlayerInput))> =
            late_inputs.drain(..).enumerate().collect();
        indexed.sort_by(|(a_idx, (a_frame, a_input)), (b_idx, (b_frame, b_input))| {
            a_frame
                .cmp(b_frame)
                .then_with(|| a_input.player_id.0.cmp(&b_input.player_id.0))
                .then_with(|| a_idx.cmp(b_idx))
        });
        late_inputs.extend(indexed.into_iter().map(|(_, input)| input));

        let mut needs_rewind = false;
        let local_is_peer =
            host.transport.local_seat() != robin_engine::player_command::PlayerId::HOST;
        let mut local_reconnect_reason = None;
        let mut host_reconnect_reason = None;
        let mut earliest = u32::MAX;
        let mut late_input_count = 0usize;
        for (frame, input) in late_inputs {
            if rewind_buffer.splice_late_input(frame, input.clone()) {
                needs_rewind = true;
                earliest = earliest.min(frame);
                late_input_count += 1;
            } else {
                let reason = format!(
                    "input for frame {frame} arrived after rollback horizon {} at local frame {effective_frame}",
                    rewind_buffer.oldest_cmd_frame()
                );
                tracing::error!(
                    target_frame = frame,
                    oldest = rewind_buffer.oldest_cmd_frame(),
                    effective_frame,
                    player_id = input.player_id.0,
                    "multiplayer: late input below rewind horizon — requiring a full snapshot reconnect"
                );
                if local_is_peer {
                    local_reconnect_reason.get_or_insert(reason);
                } else {
                    assert_ne!(
                        input.player_id,
                        robin_engine::player_command::PlayerId::HOST,
                        "host-authored input fell below the authoritative host rollback horizon"
                    );
                    // The server already broadcast this input before the game
                    // loop discovered that its target predates the host's
                    // horizon. Defer the reconnect request until any other
                    // viable late inputs in this batch have been reconstructed
                    // and the replacement snapshot cache is current.
                    host_reconnect_reason.get_or_insert(reason);
                }
            }
        }
        if let Some(reason) = local_reconnect_reason {
            host.transport
                .net()
                .expect("admitted session retains its channels")
                .reconnect_for_snapshot(host.transport.local_seat(), reason.clone())
                .map_err(|error| {
                    channel_failure("failed to request multiplayer snapshot reconnect", error)
                })?;
            host.transport.await_authoritative_snapshot();
            network.discard_pending_inputs();
            self.admission_events
                .push(MultiplayerAdmissionEvent::Disconnected);
            tracing::warn!(
                %reason,
                "multiplayer: client suspended until complete disconnect/reconnect and host snapshot adoption"
            );
            // Any successful splices above belong to the abandoned local
            // future. The reconnect snapshot replaces both engine state and
            // reconstruction history before simulation is released again.
            needs_rewind = false;
        }
        if needs_rewind {
            let rollback_start = web_time::Instant::now();
            let mut reconstructed_stories = Vec::new();
            let resolves_live_sound = host.audio.resolves_live_sound;
            let mut corrected = if let Some((new_engine, mut telemetry)) =
                rewind_from_recent_timeline_history(
                    effective_frame,
                    assets,
                    rewind_buffer,
                    earliest,
                    late_input_count,
                    resolves_live_sound,
                    &mut reconstructed_stories,
                ) {
                telemetry.total = rollback_start.elapsed();
                tracing::info!(
                    path = telemetry.path,
                    earliest_frame = telemetry.earliest_frame,
                    target_frame = telemetry.target_frame,
                    replayed_frames = telemetry.replayed_frames,
                    late_inputs = telemetry.late_input_count,
                    total_us = telemetry.total.as_micros(),
                    restore_us = telemetry.restore.as_micros(),
                    replay_us = telemetry.replay.as_micros(),
                    replay_remember_us = telemetry.replay_remember.as_micros(),
                    replay_command_lookup_us = telemetry.replay_command_lookup.as_micros(),
                    replay_apply_us = telemetry.replay_apply.as_micros(),
                    replay_tick_us = telemetry.replay_tick.as_micros(),
                    "multiplayer rollback timing"
                );
                self.rollback_telemetry = Some(telemetry);
                new_engine
            } else if let Some(new_engine) = {
                reconstructed_stories.clear();
                rewind_buffer.rewind_to_corrected_observe(
                    assets,
                    effective_frame,
                    |engine, frame| {
                        super::tick::reconstruct_network_sound_boundary(
                            engine,
                            assets,
                            frame,
                            resolves_live_sound,
                        )
                    },
                    |frame, output| {
                        collect_reconstructed_stories(frame, output, &mut reconstructed_stories);
                    },
                )
            } {
                let telemetry = MultiplayerRollbackTelemetry {
                    path: "rewind-buffer",
                    earliest_frame: earliest,
                    target_frame: effective_frame,
                    late_input_count,
                    replayed_frames: effective_frame.saturating_sub(earliest),
                    total: rollback_start.elapsed(),
                    restore: Duration::ZERO,
                    replay: Duration::ZERO,
                    replay_remember: Duration::ZERO,
                    replay_command_lookup: Duration::ZERO,
                    replay_apply: Duration::ZERO,
                    replay_tick: Duration::ZERO,
                };
                tracing::info!(
                    path = telemetry.path,
                    earliest_frame = telemetry.earliest_frame,
                    target_frame = telemetry.target_frame,
                    replayed_frames = telemetry.replayed_frames,
                    late_inputs = telemetry.late_input_count,
                    total_us = telemetry.total.as_micros(),
                    "multiplayer rollback timing"
                );
                rewind_buffer.truncate_recent_after(earliest);
                self.rollback_telemetry = Some(telemetry);
                new_engine
            } else {
                let reason = format!(
                    "multiplayer rollback failed: accepted {late_input_count} late input(s) from frame {earliest}, but retained history cannot reconstruct frame {effective_frame}"
                );
                if !local_is_peer {
                    return Err(channel_failure("authoritative rollback failed", reason));
                }
                // Late commands can invalidate facts sampled from a client's
                // abandoned prediction. Keep the live engine untouched and
                // recover from the host instead of crashing during replay.
                host.transport
                    .net()
                    .expect("rollback retains its session")
                    .reconnect_for_snapshot(host.transport.local_seat(), reason.clone())
                    .map_err(|error| {
                        channel_failure("failed to request rollback recovery", error)
                    })?;
                host.transport.await_authoritative_snapshot();
                network.discard_pending_inputs();
                self.admission_events
                    .push(MultiplayerAdmissionEvent::Disconnected);
                tracing::warn!(%reason, "multiplayer: waiting for authoritative rollback recovery");
                return Ok(());
            };

            // The input journal replays ApplyQuitMissionUpdates, but the
            // debriefing applies eligibility afterwards, outside that journal.
            // Re-evaluate only a previously settled attempt, using its corrected
            // results. Do not reopen the UI or repeat profile persistence.
            if manager.engine.mission_achievement_promotion_attempted()
                && !corrected.mission_achievement_promotion_attempted()
                && corrected.mission_achievement_results().is_some()
                && manager.engine.campaign().latest_mission_attempt_key()
                    == corrected.campaign().latest_mission_attempt_key()
            {
                let context = host
                    .session_achievement_eligibility()
                    .map_err(|detail| {
                        channel_failure("missing rollback achievement policy", detail)
                    })?
                    .promotion_context(true);
                corrected
                    .promote_mission_achievement_results(
                        Default::default(),
                        context,
                        &assets.profile_manager,
                    )
                    .map_err(|detail| {
                        channel_failure("rollback achievement promotion failed", detail)
                    })?;
                rewind_buffer.checkpoint_recent(effective_frame, &corrected);
            }
            manager.engine = corrected;
            self.rewrote_sim_state = true;
            if !local_is_peer {
                let admission = host
                    .transport
                    .net()
                    .expect("rollback retains the authoritative session")
                    .modal_effect_admission();
                let recovered = admission
                    .reconcile_frames(earliest, effective_frame, &reconstructed_stories)
                    .map_err(|error| {
                        channel_failure("story rollback reconciliation failed", error)
                    })?;
                // Identities are already reserved by reconciliation. This queue
                // is only the session's next presentation projection.
                host.effects.modals.extend(recovered);
            }
        }
        if let Some(reason) = host_reconnect_reason
            && !host.transport.reconnecting()
        {
            // An earlier ingress batch may already have reset the barrier.
            // Queued obsolete inputs from that abandoned prediction must not
            // start another generation while replacement peers are joining.
            self.admission_events
                .push(MultiplayerAdmissionEvent::HostResynchronizing {
                    frame: effective_frame,
                });
            host.transport
                .net()
                .expect("admitted session retains its channels")
                .set_initial_snapshot(effective_frame, &manager.engine);
            host.transport
                .net()
                .expect("admitted session retains its channels")
                .reconnect_all_for_snapshot(reason)
                .map_err(|error| {
                    channel_failure("failed to require multiplayer snapshot reconnect", error)
                })?;
            // ReconnectAll resets host readiness as well as peer readiness.
            // Publish this exact held boundary into the replacement barrier.
            host.transport
                .net()
                .expect("admitted session retains its channels")
                .send_ready_to_sim(effective_frame)
                .map_err(|error| {
                    channel_failure("fatal multiplayer readiness publication failure", error)
                })?;
            host.transport.await_authoritative_snapshot();
            network.discard_pending_inputs();
        }
        Ok(())
    }
}

/// Drain one deterministic multiplayer ingress boundary and fold its
/// process-side effects into the timeline owner. The caller remains
/// responsible for applying returned inputs and recording them in its own
/// frame, so graphical and true-headless drivers keep their distinct input
/// contracts without duplicating admission state.
pub(super) fn drain_mission_network(
    timeline: &mut super::runtime::TimelineRuntime,
    host: &mut Host,
    manager: &mut engine_manager_api::EngineManager,
    assets: &mut Arc<LevelAssets>,
    checkpoint_always: bool,
    now_epoch_ms: u64,
) -> Result<NetDrainResult, MultiplayerSessionError> {
    let current_frame = timeline.frame_number();
    if let Some(net) = host.transport.net() {
        net.publish_frame(current_frame);
    }
    let mut drain = timeline.drain_network_inputs(host, manager, assets)?;
    if let Some(rollback) = drain.rollback.clone() {
        timeline
            .network_mut()
            .invalidate_after(rollback.earliest_frame);
        timeline.multiplayer_mut().record_rollback(rollback);
    } else if drain.rewrote_sim_state {
        timeline.network_mut().clear_local_hashes();
    }
    timeline.apply_multiplayer_admission_events(&drain.admission_events)?;
    if let Some(frame) = drain.adopted_frame {
        timeline.adopt_frame(super::runtime::TimelineFrame::from_wire(frame));
    }

    let local_is_peer = host.transport.net().is_some()
        && host.transport.local_seat() != robin_engine::player_command::PlayerId::HOST;
    if local_is_peer {
        for event in &drain.admission_events {
            if let MultiplayerAdmissionEvent::BeginSim {
                frame,
                start_epoch_ms,
            } = event
            {
                timeline
                    .multiplayer_mut()
                    .timing_mut()
                    .accept_start_schedule(
                        *frame,
                        *start_epoch_ms,
                        now_epoch_ms,
                        crate::window::process_uptime_ms(),
                    );
            }
        }
    }
    if local_is_peer
        && let Some((clock_frame, ms_until_next_frame)) = drain.latest_host_clock_sample
    {
        let local_frame = timeline.frame_number();
        timeline.multiplayer_mut().accept_host_frame_schedule(
            clock_frame,
            ms_until_next_frame,
            local_frame,
        );
    }

    let admission_pause = timeline.multiplayer_mut().admission_paused(now_epoch_ms);
    let mut clock_pause = false;
    if local_is_peer && !admission_pause {
        if let Some(deadline_ms) = timeline
            .multiplayer()
            .timing()
            .deadline_ms(timeline.frame_number())
        {
            let now_ms = crate::window::process_uptime_ms();
            let until_frame_ms = deadline_ms - i64::from(now_ms);
            let prediction_limit_reached = timeline
                .multiplayer()
                .timing()
                .prediction_limit_reached(timeline.frame_number());
            if until_frame_ms > 0 || prediction_limit_reached {
                clock_pause = true;
                if timeline
                    .multiplayer_mut()
                    .timing_mut()
                    .clock_ahead_log_due(now_ms)
                {
                    tracing::info!(
                        scheduled_frame = timeline.multiplayer().timing().schedule_frame(),
                        local_frame = timeline.frame_number(),
                        until_frame_ms,
                        prediction_limit_reached,
                        "multiplayer: waiting for host frame schedule"
                    );
                }
            }
        } else {
            clock_pause = true;
        }
    }
    drain.pause_simulation = admission_pause || host.transport.reconnecting() || clock_pause;
    if let Some(net) = host.transport.net() {
        // Publish an adopted snapshot's cursor before permitting its first input.
        net.publish_frame(timeline.frame_number());
        net.service_modal_session(
            host.transport.local_seat() == robin_engine::player_command::PlayerId::HOST,
        )
        .map_err(|error| channel_failure("modal session control failed", error))?;
        if host.transport.local_seat() != robin_engine::player_command::PlayerId::HOST {
            let announced = net
                .take_ready_story_announcements(timeline.frame_number())
                .map_err(|error| channel_failure("story modal admission failed", error))?;
            for kind in announced {
                tracing::info!(
                    ?kind,
                    local_frame = timeline.frame_number(),
                    "multiplayer: opening host-announced story modal"
                );
                host.effects.modals.push(kind);
            }
        }
        let story_pending = net.story_barrier_pending();
        if local_is_peer && story_pending {
            let frame = timeline.frame_number();
            timeline
                .multiplayer_mut()
                .timing_mut()
                .hold_story_clock(frame, crate::window::process_uptime_ms());
        }
        drain.pause_simulation |= story_pending;
        net.set_gameplay_input_enabled(!admission_pause && !host.transport.reconnecting());
    }

    if host.transport.net().is_some() && (checkpoint_always || drain.rewrote_sim_state) {
        let frame = timeline.frame_number();
        timeline
            .history_mut()
            .checkpoint_recent(frame, &manager.engine);
    }
    Ok(drain)
}

fn collect_reconstructed_stories(
    frame: u32,
    output: &robin_engine::engine::SimulationFrameOutput,
    collected: &mut Vec<(u32, Vec<robin_engine::player_command::ModalKind>)>,
) {
    let kinds: Vec<_> = [&output.events, &output.post_boundary_events]
        .into_iter()
        .chain(output.post_initialize_events.iter())
        .flat_map(|effects| effects.modals.iter())
        .filter(|kind| robin_engine::multiplayer::is_shared_story_modal(kind))
        .cloned()
        .collect();
    if !kinds.is_empty() {
        collected.push((frame, kinds));
    }
}

fn rewind_from_recent_timeline_history(
    target_frame: u32,
    assets: &LevelAssets,
    rewind_buffer: &mut RewindBuffer,
    start_frame: u32,
    late_input_count: usize,
    resolves_live_sound: bool,
    reconstructed_stories: &mut Vec<(u32, Vec<robin_engine::player_command::ModalKind>)>,
) -> Option<(Engine, MultiplayerRollbackTelemetry)> {
    let restore_start = web_time::Instant::now();
    let mut snapshot = rewind_buffer.restore_recent(assets, start_frame, RestorePolicy::Exact)?;
    let restore = restore_start.elapsed();

    // Rebuild corrected checkpoints transactionally. A missing command (or
    // any future fallible replay input) must leave the last known-good recent
    // history available to a fallback path rather than publishing a partial
    // reconstruction.
    let mut corrected_history = rewind_buffer.recent_checkpoints().clone();
    corrected_history.truncate_after(start_frame);
    let mut corrected_frames = Vec::new();
    let mut replay_remember = Duration::ZERO;
    let mut replay_command_lookup = Duration::ZERO;
    let mut replay_apply = Duration::ZERO;
    let mut replay_tick = Duration::ZERO;
    let replay_start = web_time::Instant::now();
    while snapshot.frame < target_frame {
        let remember_start = web_time::Instant::now();
        corrected_history.remember(snapshot.clone());
        replay_remember += remember_start.elapsed();
        let command_lookup_start = web_time::Instant::now();
        let boundary = snapshot.frame;
        let (replayed_frame, corrected) =
            rewind_buffer.reconstruct_frame(&mut snapshot, assets, |engine, frame| {
                super::tick::reconstruct_network_sound_boundary(
                    engine,
                    assets,
                    frame,
                    resolves_live_sound,
                )
            })?;
        corrected_frames.push(corrected);
        replay_command_lookup +=
            command_lookup_start
                .elapsed()
                .saturating_sub(duration_from_micros(
                    replayed_frame.timing.apply_us + replayed_frame.timing.tick_us,
                ));
        replay_apply += duration_from_micros(replayed_frame.timing.apply_us);
        replay_tick += duration_from_micros(replayed_frame.timing.tick_us);
        collect_reconstructed_stories(boundary, &replayed_frame.output, reconstructed_stories);
    }
    let remember_start = web_time::Instant::now();
    corrected_history.remember(snapshot.clone());
    replay_remember += remember_start.elapsed();
    let replay = replay_start.elapsed();
    rewind_buffer.publish_reconstructed_frames(corrected_frames);
    rewind_buffer.replace_recent_checkpoints(corrected_history);

    Some((
        snapshot.engine,
        MultiplayerRollbackTelemetry {
            path: "recent-timeline-history",
            earliest_frame: start_frame,
            target_frame,
            late_input_count,
            replayed_frames: target_frame.saturating_sub(start_frame),
            total: Duration::ZERO,
            restore,
            replay,
            replay_remember,
            replay_command_lookup,
            replay_apply,
            replay_tick,
        },
    ))
}

/// Initialise the multiplayer transport based on `--server` /
/// `--connect` / `--mp-nickname` CLI flags.  Populates
/// [`Host::net`] and [`Host::local_seat`] when active; no-op when
/// neither flag was given.
///
/// On `--server`: starts the listener thread with this process at
/// seat 0 ([`PlayerId::HOST`]).
/// On `--connect`: dials the server, blocks briefly waiting for
/// the assigned-seat handshake, then sets `host.transport.local_seat()` so
/// outgoing inputs are stamped correctly.
///
/// Network failures abort multiplayer startup so the caller can return
/// to the main menu instead of silently launching a different local game.
pub(super) async fn setup_multiplayer_session(
    host: &mut Host,
    args: &crate::main_entry::MissionRequest,
    authoritative_mission_id: &str,
    authoritative_rng_seed: u64,
    authoritative_sim_config: robin_engine::engine::SimConfig,
    campaign: &crate::multiplayer::MultiplayerCampaignSession,
) -> Result<(), MultiplayerSessionError> {
    // Welcome and the host's installed session must carry the lobby roster.
    // Level preparation uses these session values as its final authority.
    let authoritative_sim_config = super::setup::launch_sim_config(authoritative_sim_config, args)
        .map_err(|error| {
            MultiplayerSessionError::Setup(SessionSetupFailure::InvalidLaunch(
                error.to_string().into(),
            ))
        })?;
    session_setup::establish(
        host,
        args,
        authoritative_mission_id,
        authoritative_rng_seed,
        authoritative_sim_config,
        campaign,
    )
    .await
    .map_err(MultiplayerSessionError::Setup)?;
    if let Some(net) = host.transport.net() {
        if host.transport.local_seat() == robin_engine::player_command::PlayerId::HOST {
            host.effects
                .bind_modal_session(net.modal_effect_admission());
        } else {
            host.effects.bind_remote_modal_session();
        }
    }
    Ok(())
}

// Transport bring-up behind `setup_multiplayer_session`; without the feature
// the stand-in only rejects multiplayer requests.
#[cfg(feature = "multiplayer")]
#[path = "multiplayer/session_setup.rs"]
mod session_setup;
#[cfg(not(feature = "multiplayer"))]
#[path = "multiplayer/session_setup_disabled.rs"]
mod session_setup;

#[cfg(any(test, all(feature = "multiplayer", not(target_arch = "wasm32"))))]
fn resolve_publication_preference(cli_override: Option<bool>, saved: bool) -> bool {
    cli_override.unwrap_or(saved)
}

#[cfg(any(test, feature = "multiplayer"))]
fn validate_multiplayer_launch_args(
    args: &crate::main_entry::MissionRequest,
) -> Result<(), SessionSetupFailure> {
    if args.multiplayer.server && args.multiplayer.connect.is_some() {
        return Err(SessionSetupFailure::InvalidLaunch(
            "multiplayer host and client modes are mutually exclusive".into(),
        ));
    }
    if let Some(expected) = args.multiplayer.expected_players
        && !(1..=crate::multiplayer::MAX_MULTIPLAYER_PLAYERS).contains(&expected)
    {
        return Err(SessionSetupFailure::InvalidLaunch(
            format!(
                "multiplayer expected player count must be between 1 and {}",
                crate::multiplayer::MAX_MULTIPLAYER_PLAYERS
            )
            .into(),
        ));
    }
    let multiplayer = args.multiplayer.server || args.multiplayer.connect.is_some();
    let replay = args.replay.is_some() || args.replay_data.is_some();
    if multiplayer && replay {
        return Err(SessionSetupFailure::InvalidLaunch(
            "multiplayer cannot be combined with replay playback; Welcome mission/seed/SimConfig must be the sole frame-0 authority"
                .into(),
        ));
    }
    Ok(())
}

#[cfg(any(feature = "multiplayer", test))]
fn validate_preflighted_content(
    expected_bytes: Option<&[u8]>,
    offered: Option<&robin_engine::multiplayer::DistributedModOffer>,
) -> Result<(), SessionSetupFailure> {
    let content = |message: String| SessionSetupFailure::Content(message.into());
    match (expected_bytes, offered) {
        (Some(expected_bytes), Some(offered)) => {
            let expected = crate::distributed_mod::DistributedModPackage::decode(expected_bytes)
                .map_err(|error| {
                    content(format!("prepared full-mod package is invalid: {error}"))
                })?;
            let expected_offer = crate::distributed_mod::make_distributed_mod_offer(
                &expected,
                expected_bytes.len() as u64,
                offered.host_endpoint_id.clone(),
            )
            .map_err(|error| content(format!("derive prepared content offer: {error}")))?;
            if offered != &expected_offer {
                return Err(content(format!(
                    "host content changed after preflight from {} to {}",
                    robin_engine::spellforge::hex_hash(&expected_offer.full_mod_sha256),
                    robin_engine::spellforge::hex_hash(&offered.full_mod_sha256)
                )));
            }
            Ok(())
        }
        (Some(expected_bytes), None) => {
            let expected = crate::distributed_mod::DistributedModPackage::decode(expected_bytes)
                .map_err(|error| {
                    content(format!("prepared full-mod package is invalid: {error}"))
                })?;
            Err(content(format!(
                "host omitted preflighted content {} on reconnect",
                robin_engine::spellforge::hex_hash(&expected.package.manifest.full_mod_sha256)
            )))
        }
        (None, Some(offered)) => Err(content(format!(
            "host introduced un-preflighted content {}",
            robin_engine::spellforge::hex_hash(&offered.full_mod_sha256)
        ))),
        (None, None) => Ok(()),
    }
}

#[cfg(test)]
mod story_regression;

#[cfg(test)]
mod tests {
    use super::{
        MultiplayerAdmissionEvent, MultiplayerSessionError, attach_snapshot_spellforge_runtime,
        drain_net_inputs, resolve_publication_preference, rewind_from_recent_timeline_history,
        validate_multiplayer_launch_args, validate_preflighted_content,
    };
    use crate::host::Host;
    use crate::multiplayer::{NetChannels, NetEvent, NetOutbound};
    use crate::rewind::RewindBuffer;
    use robin_engine::campaign::Campaign;
    use robin_engine::engine::{
        Ambiance, Engine, LevelAssets, SnapshotGridComponent, SnapshotRestoreError,
    };
    use robin_engine::engine_manager::EngineManager;
    use robin_engine::player_command::{PlayerCommand, PlayerId, PlayerInput};
    use robin_engine::sim_timeline::RestorePolicy;

    use robin_engine::spellforge::{
        SPELLFORGE_CONTRACT_VERSION, SpellforgePackage, SpellforgeRuntime, SpellforgeScriptMode,
    };

    fn spellforge_package(source: &str) -> SpellforgePackage {
        let mut package = SpellforgePackage {
            contract_version: SPELLFORGE_CONTRACT_VERSION,
            vm_abi: robin_spellforge::spellforge_vm_abi().to_owned(),
            script_mode: SpellforgeScriptMode::Replace,
            entrypoint: "mission.lua".to_owned(),
            files: std::collections::BTreeMap::from([(
                "mission.lua".to_owned(),
                source.as_bytes().to_vec(),
            )]),
            sha256: [0; 32],
        };
        package.sha256 = robin_spellforge::compute_package_sha256(&package);
        package
    }

    fn distributed_package_and_offer() -> (Vec<u8>, robin_engine::multiplayer::DistributedModOffer)
    {
        use std::io::{Cursor, Write};

        let mut rhm = Vec::new();
        rhm.extend_from_slice(b"DUTY");
        rhm.extend_from_slice(&0u32.to_le_bytes());
        rhm.extend_from_slice(&2u32.to_le_bytes());
        rhm.extend_from_slice(b"FOOT");
        rhm.extend_from_slice(&0u32.to_le_bytes());
        rhm.extend_from_slice(&4u32.to_le_bytes());
        rhm.extend_from_slice(&0u32.to_le_bytes());
        rhm.extend_from_slice(&5u32.to_le_bytes());
        rhm.extend_from_slice(&7u16.to_le_bytes());
        rhm.extend_from_slice(b"TestMap");
        rhm.extend_from_slice(&0u32.to_le_bytes());
        let mut zip = zip::ZipWriter::new(Cursor::new(Vec::new()));
        zip.start_file(
            "Data/Levels/TestMission.rhm",
            zip::write::SimpleFileOptions::default(),
        )
        .unwrap();
        zip.write_all(&rhm).unwrap();
        zip.start_file(
            "Data/Levels/TestMap.rhp",
            zip::write::SimpleFileOptions::default(),
        )
        .unwrap();
        zip.write_all(b"map-art-audio-text-fixture").unwrap();
        let archive = zip.finish().unwrap().into_inner();
        let package = crate::distributed_mod::DistributedModPackage::build(
            "test-mod".into(),
            "Test Mod".into(),
            "Test Author".into(),
            "1".into(),
            "https://example.invalid/test".into(),
            "CC0-1.0".into(),
            "TestMission".into(),
            "Data/Levels/TestMission.rhm".into(),
            "TestMap".into(),
            false,
            archive,
            None,
        )
        .unwrap();
        let encoded = package.package.encode().unwrap();
        let offer = crate::distributed_mod::make_distributed_mod_offer(
            &package,
            encoded.len() as u64,
            "authenticated-host-key".into(),
        )
        .unwrap();
        (encoded, offer)
    }

    fn network_drain_fixture() -> (
        Host,
        EngineManager,
        std::sync::Arc<LevelAssets>,
        std::sync::mpsc::Sender<NetEvent>,
        std::sync::mpsc::Receiver<NetOutbound>,
    ) {
        let (engine, assets) = robin_engine::test_support::fresh_engine_sized(1024.0, 768.0);
        let manager = EngineManager::new(engine);
        let (channels, incoming, outgoing, _, _) = NetChannels::new();
        let mut host = Host::default();
        host.transport = crate::host::HostTransport::test_session(channels, PlayerId(1));
        (
            host,
            manager,
            std::sync::Arc::new(assets),
            incoming,
            outgoing,
        )
    }

    #[test]
    fn peer_local_story_effects_wait_for_host_but_other_effects_survive() {
        use robin_engine::engine::HostEffects;
        use robin_engine::player_command::ModalKind;
        let (mut host, _, _, _, _) = network_drain_fixture();
        let mut effects = HostEffects::default();
        effects.extend_popup_texts([42]);
        effects.extend_dialogues([9]);
        effects.set_draw_hidden = Some(true);
        host.apply_side_effects(effects);
        assert!(host.frontend.input.feedback.draw_hidden);
        assert!(
            host.effects.modals.is_empty(),
            "predicted story UI must await host announcement"
        );
        // Single-player still consumes simulation-originated story requests.
        let mut solo = Host::default();
        let mut effects = HostEffects::default();
        effects.extend_popup_texts([42]);
        solo.apply_side_effects(effects);
        assert_eq!(solo.effects.modals, [ModalKind::PopupText { text_id: 42 }]);
    }

    /// The unprepared launch a raw CLI configuration describes.
    fn launch_from_cli(cli: crate::main_entry::CliArgs) -> crate::main_entry::MissionRequest {
        crate::main_entry::MissionRequest::from(crate::main_entry::LaunchConfig {
            cli,
            ..Default::default()
        })
    }

    #[test]
    fn multiplayer_rejects_replay_before_engine_construction() {
        let args = launch_from_cli(crate::main_entry::CliArgs {
            connect: Some("127.0.0.1:7878".to_string()),
            replay: Some("session.rhrec.jsonl".to_string()),
            ..Default::default()
        });
        assert!(validate_multiplayer_launch_args(&args).is_err());

        let multiplayer_only = launch_from_cli(crate::main_entry::CliArgs {
            connect: Some("127.0.0.1:7878".to_string()),
            ..Default::default()
        });
        assert!(validate_multiplayer_launch_args(&multiplayer_only).is_ok());

        let peer_recording = launch_from_cli(crate::main_entry::CliArgs {
            connect: Some("127.0.0.1:7878".to_string()),
            record: Some("peer-canonical-replay.rhrec.jsonl".to_string()),
            ..Default::default()
        });
        assert!(validate_multiplayer_launch_args(&peer_recording).is_ok());
    }

    #[test]
    fn browser_publication_cli_override_precedes_saved_preference() {
        assert!(resolve_publication_preference(None, true));
        assert!(!resolve_publication_preference(None, false));
        assert!(resolve_publication_preference(Some(true), false));
        assert!(!resolve_publication_preference(Some(false), true));
    }

    #[test]
    fn multiplayer_launch_rejects_ambiguous_mode_and_player_count() {
        let both = launch_from_cli(crate::main_entry::CliArgs {
            server: true,
            connect: Some("host".to_string()),
            ..Default::default()
        });
        assert!(validate_multiplayer_launch_args(&both).is_err());

        let too_many = launch_from_cli(crate::main_entry::CliArgs {
            server: true,
            mp_expected_players: Some(6),
            ..Default::default()
        });
        assert!(validate_multiplayer_launch_args(&too_many).is_err());
    }

    #[test]
    fn lobby_preflight_requires_the_exact_reconnect_offer_without_downgrade() {
        let (encoded, offer) = distributed_package_and_offer();
        assert!(validate_preflighted_content(Some(&encoded), Some(&offer)).is_ok());
        assert!(validate_preflighted_content(None, None).is_ok());
        assert!(validate_preflighted_content(Some(&encoded), None).is_err());
        assert!(validate_preflighted_content(None, Some(&offer)).is_err());

        let mut metadata_changed = offer.clone();
        metadata_changed.title.push_str(" impersonated");
        assert!(
            validate_preflighted_content(Some(&encoded), Some(&metadata_changed)).is_err(),
            "matching package hashes do not excuse changed consent metadata"
        );
    }

    #[test]
    fn host_snapshot_supplies_exact_spellforge_runtime_to_peer() {
        let package = spellforge_package("function Initialize() return 0 end");
        let runtime: std::sync::Arc<dyn SpellforgeRuntime> = std::sync::Arc::new(
            robin_spellforge::SpellforgeRuntime51::new(package.clone()).unwrap(),
        );
        let mut host_assets = LevelAssets::new();
        host_assets.attachments.spellforge_runtime = Some(runtime);
        let snapshot = Engine::new_for_test(1024.0, 768.0, Campaign::default(), &mut host_assets)
            .expect("Spellforge host snapshot");

        let mut peer_assets = std::sync::Arc::new(LevelAssets::new());
        attach_snapshot_spellforge_runtime(&snapshot, &mut peer_assets, || Ok(true)).unwrap();

        let attached = peer_assets
            .attachments
            .spellforge_runtime
            .as_ref()
            .expect("peer runtime attached");
        assert_eq!(attached.package(), &package);
        let adopted = Engine::adopt_authoritative_snapshot(snapshot, peer_assets.as_ref())
            .expect("snapshot package matches the peer runtime reconstructed from it");
        assert_eq!(adopted.spellforge_package().as_deref(), Some(&package));
    }

    #[test]
    fn peer_gameplay_opt_out_rejects_spellforge_snapshot() {
        let package = spellforge_package("function Initialize() return 0 end");
        let runtime: std::sync::Arc<dyn SpellforgeRuntime> = std::sync::Arc::new(
            robin_spellforge::SpellforgeRuntime51::new(package.clone()).unwrap(),
        );
        let mut host_assets = LevelAssets::new();
        host_assets.attachments.spellforge_runtime = Some(runtime);
        let snapshot = Engine::new_for_test(1024.0, 768.0, Campaign::default(), &mut host_assets)
            .expect("Spellforge host snapshot");

        let mut peer_assets = std::sync::Arc::new(LevelAssets::new());
        let error = attach_snapshot_spellforge_runtime(&snapshot, &mut peer_assets, || Ok(false))
            .expect_err("disabled Spellforge must reject host package");
        assert!(error.contains("disabled in Gameplay settings"));
        assert!(peer_assets.attachments.spellforge_runtime.is_none());
    }

    fn transition_engine_with_property_maps(engine: &Engine) -> Engine {
        use robin_engine::element::SendMessageCommand;
        use robin_engine::sequence::{Sequence, SequenceElement, SequenceManager};
        let mut sequences = SequenceManager::new();
        for index in 0..16 {
            let mut sequence = Sequence::new();
            sequence.append_element(SequenceElement::new_send_message(
                1,
                None,
                SendMessageCommand::new(7, index, index + 1),
            ));
            sequences.insert_sequence(sequence);
        }
        let mut state = serde_json::to_value(engine).unwrap();
        state["orders"]["sequence_manager"] = serde_json::to_value(sequences).unwrap();
        serde_json::from_value(state).unwrap()
    }

    #[test]
    fn snapshot_transition_accepts_property_maps_without_requiring_wire_order() {
        use crate::host::{PendingSnapshotTransitionPayload, SnapshotSave};
        use robin_engine::game_operation::GameCode;
        use robin_engine::multiplayer::{
            MultiplayerSessionId, SnapshotTransitionId, SnapshotTransitionPayload,
        };
        for campaign_exit in [false, true] {
            let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
            let session_id = MultiplayerSessionId([41; 32]);
            host.transport
                .net()
                .unwrap()
                .install_session_id(session_id)
                .unwrap();
            let id = SnapshotTransitionId {
                session_id,
                sequence: 1,
            };
            let engine = transition_engine_with_property_maps(&manager.engine);
            let hash = robin_engine::replay::state_hash(&engine);
            let payload = if campaign_exit {
                SnapshotTransitionPayload::CampaignExit {
                    exit_code: GameCode::LevelSucceeded,
                    engine_bytes: engine.encode_native_snapshot(),
                }
            } else {
                let save =
                    crate::save_file::GameSaveFile::capture(&engine, &host, 1, "Checkpoint".into());
                SnapshotTransitionPayload::Save {
                    mission_id: 1,
                    save_bytes: serde_json::to_vec(&save).unwrap(),
                }
            };
            incoming
                .send(NetEvent::PrepareSnapshotTransition { id, payload })
                .unwrap();
            let mut network =
                super::super::runtime::reconciliation::NetworkReconciliation::default();
            let mut rewind = RewindBuffer::new();
            let _result = drain_net_inputs(
                &mut host,
                &mut manager,
                0,
                &mut network,
                &mut assets,
                &mut rewind,
            )
            .expect("valid state does not require canonical map serialization");
            assert!(host.transport.reconnecting());
            assert!(
                matches!(outgoing.try_recv().unwrap(), NetOutbound::SnapshotTransitionReady { id: ack } if ack == id)
            );
            assert!(
                host.transport
                    .take_committed_snapshot_transition()
                    .is_none()
            );
            incoming
                .send(NetEvent::CommitSnapshotTransition { id })
                .unwrap();
            drain_net_inputs(
                &mut host,
                &mut manager,
                0,
                &mut network,
                &mut assets,
                &mut rewind,
            )
            .unwrap();
            let committed = host.transport.take_committed_snapshot_transition().unwrap();
            let restored = match committed.into_payload() {
                PendingSnapshotTransitionPayload::CampaignExit {
                    engine: Some(engine),
                    ..
                } => *engine,
                PendingSnapshotTransitionPayload::Save {
                    load: SnapshotSave::Remote(save),
                } => save.engine,
                _ => panic!("expected the validated remote payload"),
            };
            assert_eq!(robin_engine::replay::state_hash(&restored), hash);
            assert!(
                host.transport
                    .take_committed_snapshot_transition()
                    .is_none()
            );
        }
    }

    #[test]
    fn snapshot_transition_keeps_its_hold_when_cached_begin_arrives() {
        use crate::host::{PendingSnapshotTransition, PendingSnapshotTransitionPayload};
        use robin_engine::game_operation::GameCode;
        use robin_engine::multiplayer::{MultiplayerSessionId, SnapshotTransitionId};
        let (mut host, mut manager, mut assets, incoming, _) = network_drain_fixture();
        let id = SnapshotTransitionId {
            session_id: MultiplayerSessionId([42; 32]),
            sequence: 1,
        };
        host.transport
            .prepare_snapshot_transition(PendingSnapshotTransition::new(
                id,
                PendingSnapshotTransitionPayload::CampaignExit {
                    exit_code: GameCode::LevelSucceeded,
                    engine: None,
                },
            ));
        incoming
            .send(NetEvent::BeginSim {
                frame: 17,
                start_epoch_ms: 0,
            })
            .unwrap();
        incoming
            .send(NetEvent::CommitSnapshotTransition { id })
            .unwrap();
        let result = drain_net_inputs(
            &mut host,
            &mut manager,
            0,
            &mut super::super::runtime::reconciliation::NetworkReconciliation::default(),
            &mut assets,
            &mut RewindBuffer::new(),
        )
        .unwrap();
        assert!(host.transport.reconnecting());
        assert!(result.admission_events.is_empty());
        assert_eq!(result.adopted_frame, None);
        assert_eq!(
            host.transport
                .take_committed_snapshot_transition()
                .unwrap()
                .id(),
            id
        );
    }

    #[test]
    fn snapshot_is_adopted_before_ready_is_announced() {
        let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
        let mut snapshot = manager.engine.clone();
        snapshot
            .advance_frame(
                &assets,
                robin_engine::engine::SimulationFrameInput::new(vec![
                    PlayerCommand::SetAmountOfSpeaking { amount: 9 }.into(),
                    PlayerCommand::SetUnbindingEnabled { enabled: false }.into(),
                ])
                .with_hourglass(false),
            )
            .expect("snapshot command admission");
        let engine_bytes = snapshot.encode_native_snapshot();
        incoming
            .send(NetEvent::InitialSnapshot {
                frame: 0,
                engine_bytes,
            })
            .expect("queue snapshot");
        let mut rewind = RewindBuffer::new();
        let mut pending = super::super::runtime::reconciliation::NetworkReconciliation::default();
        let drain = drain_net_inputs(
            &mut host,
            &mut manager,
            0,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");

        assert!(drain.rewrote_sim_state);
        assert_eq!(manager.engine.sim_config().amount_of_speaking, 9);
        assert!(!manager.engine.sim_config().enable_unbinding);
        assert_eq!(
            drain.admission_events,
            [MultiplayerAdmissionEvent::InitialSnapshotAdopted { frame: 0 }]
        );
        assert!(matches!(
            outgoing.recv().expect("ReadyToSim after adoption"),
            NetOutbound::ReadyToSim { frame: 0 }
        ));
    }

    #[test]
    fn mid_mission_snapshot_seeds_history_between_sparse_boundaries() {
        let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
        let engine_bytes = manager.engine.encode_native_snapshot();
        incoming
            .send(NetEvent::InitialSnapshot {
                frame: 32,
                engine_bytes,
            })
            .expect("queue mid-mission snapshot");
        let mut rewind = RewindBuffer::new();
        let mut pending = super::super::runtime::reconciliation::NetworkReconciliation::default();

        let drain = drain_net_inputs(
            &mut host,
            &mut manager,
            31,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");
        assert_eq!(drain.adopted_frame, Some(32));
        assert!(matches!(
            outgoing.recv().expect("ReadyToSim after adoption"),
            NetOutbound::ReadyToSim { frame: 32 }
        ));

        rewind.begin_frame(32, &manager.engine);
        rewind.end_frame_input(robin_engine::engine::SimulationFrameInput::default());
        assert!(rewind.frame_for(32).is_some());
        assert_eq!(rewind.oldest_cmd_frame(), 32);
    }

    #[test]
    fn reconnect_adopts_older_host_snapshot_and_discards_prediction_future() {
        let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
        host.transport.await_authoritative_snapshot();
        let engine_bytes = manager.engine.encode_native_snapshot();
        incoming
            .send(NetEvent::InitialSnapshot {
                frame: 30,
                engine_bytes,
            })
            .expect("queue reconnect snapshot");
        let mut rewind = RewindBuffer::new();
        let mut pending = super::super::runtime::reconciliation::NetworkReconciliation::default();
        pending.admit_remote_hash(36, 0x0BAD_5EED);
        pending.queue_input(
            super::TimelineFrame::from_wire(36),
            PlayerInput::new(PlayerId(2), PlayerCommand::CrouchDown),
        );

        let drain = drain_net_inputs(
            &mut host,
            &mut manager,
            35,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");

        assert_eq!(drain.adopted_frame, Some(30));
        assert!(drain.rewrote_sim_state);
        assert!(
            host.transport.reconnecting(),
            "controls stay disabled until the ready barrier releases"
        );
        assert!(
            pending.pending_frame_count() == 0,
            "old predicted inputs must not cross sessions"
        );
        assert!(
            pending
                .take_due_comparisons(robin_engine::replay::TimelineFrame::from_wire(100))
                .is_empty(),
            "old peer hashes must not cross sessions"
        );
        assert_eq!(rewind.oldest_reachable_frame(), Some(30));
        assert!(
            rewind
                .restore_recent(&assets, 30, RestorePolicy::Exact)
                .is_some()
        );
        assert!(matches!(
            outgoing
                .recv()
                .expect("ReadyToSim after reconnect adoption"),
            NetOutbound::ReadyToSim { frame: 30 }
        ));
        incoming
            .send(NetEvent::BeginSim {
                frame: 30,
                start_epoch_ms: 123,
            })
            .unwrap();
        let _ = drain_net_inputs(
            &mut host,
            &mut manager,
            30,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");
        assert!(!host.transport.reconnecting());
    }

    #[test]
    fn reconnect_campaign_handoff_keeps_snapshot_queued_for_destination_assets() {
        let (mut host, mut manager, mut assets, _, _) = network_drain_fixture();
        let (channels, incoming, _outgoing, _, _) = NetChannels::new();
        let session = robin_engine::multiplayer::MultiplayerSessionId([42; 32]);
        channels.install_session_id(session).unwrap();
        let kind = robin_engine::player_command::ModalKind::SherwoodReport;
        channels
            .modal_effect_admission()
            .admit(std::slice::from_ref(&kind))
            .unwrap();
        channels.open_modal_instance(&kind).unwrap();
        let mut config = robin_engine::engine::SimConfig::default();
        config.coop.campaign = true;
        host.transport = Default::default();
        host.transport
            .install_session(channels, PlayerId(1), "S01_Not_VL".into(), 7, config, None);
        let welcome = || NetEvent::MissionConfig {
            mission_id: "Sherwood".into(),
            rng_seed: 42,
            sim_config: config,
            speech_timing_locale: None,
        };
        let mut drain = |host: &mut Host| {
            drain_net_inputs(
                host,
                &mut manager,
                123,
                &mut super::super::runtime::reconciliation::NetworkReconciliation::default(),
                &mut assets,
                &mut RewindBuffer::new(),
            )
        };
        incoming.send(welcome()).unwrap();
        assert!(matches!(
            drain(&mut host),
            Err(MultiplayerSessionError::Protocol(_))
        ));
        for event in [
            NetEvent::Disconnected,
            NetEvent::AssignedLocalSeat(PlayerId(1)),
            welcome(),
            NetEvent::Reconnected,
            NetEvent::InitialSnapshot {
                frame: 0,
                engine_bytes: vec![1, 2, 3],
            },
        ] {
            incoming.send(event).unwrap();
        }
        assert!(matches!(
            drain(&mut host),
            Err(MultiplayerSessionError::RebuildCampaignMission)
        ));
        assert!(host.transport.reconnecting());
        let retained = host.transport.net().unwrap();
        assert_eq!(retained.session_id().unwrap(), session);
        assert!(retained.current_modal_instance(&kind).is_err());
        assert_eq!(host.transport.mission_id(), Some("Sherwood"));
        assert_eq!(host.transport.mission_seed(), Some(42));
        assert!(matches!(
            host.transport.net().unwrap().try_recv_event(),
            Ok(NetEvent::Reconnected)
        ));
        assert!(matches!(
            host.transport.net().unwrap().try_recv_event(),
            Ok(NetEvent::InitialSnapshot { frame: 0, .. })
        ));
        let mut campaign = Campaign::new();
        let mut profiles = robin_engine::profiles::ProfileManager::new();
        assert!(
            super::super::reconnect_mission_start(&mut campaign, &profiles, &host.transport)
                .is_err()
        );
        let index = campaign
            .force_next_mission_by_name(&mut profiles, "Sherwood", "Sherwood", true)
            .unwrap();
        let start =
            super::super::reconnect_mission_start(&mut campaign, &profiles, &host.transport)
                .unwrap();
        assert_eq!(start.mission_idx, index);
        assert_eq!(campaign.current_mission_idx, Some(index));
        assert_eq!(start.rng_seed, 42);
    }

    #[test]
    fn reconnect_can_replace_unset_seed_once_without_rebuilding_the_same_level() {
        let (mut host, mut manager, mut assets, _, _) = network_drain_fixture();
        let (channels, incoming, _outgoing, _, _) = NetChannels::new();
        let config = robin_engine::engine::SimConfig::default();
        host.transport = Default::default();
        host.transport
            .install_session(channels, PlayerId(1), "S01_Not_VL".into(), 0, config, None);
        let welcome = |rng_seed| NetEvent::MissionConfig {
            mission_id: "S01_Not_VL".into(),
            rng_seed,
            sim_config: config,
            speech_timing_locale: None,
        };
        incoming.send(NetEvent::Disconnected).unwrap();
        incoming.send(NetEvent::Reconnected).unwrap();
        incoming.send(welcome(42)).unwrap();
        let mut drain = |host: &mut Host| {
            drain_net_inputs(
                host,
                &mut manager,
                123,
                &mut super::super::runtime::reconciliation::NetworkReconciliation::default(),
                &mut assets,
                &mut RewindBuffer::new(),
            )
        };
        drain(&mut host).unwrap();
        assert_eq!(host.transport.mission_seed(), Some(42));
        assert!(host.transport.reconnecting());
        incoming.send(welcome(43)).unwrap();
        assert!(matches!(
            drain(&mut host),
            Err(MultiplayerSessionError::Protocol(_))
        ));
    }

    #[test]
    fn closed_worker_fails_the_mission_drain_instead_of_waiting_for_reconnect() {
        let (mut host, mut manager, mut assets, incoming, _outgoing) = network_drain_fixture();
        drop(incoming);
        let error = drain_net_inputs(
            &mut host,
            &mut manager,
            0,
            &mut super::super::runtime::reconciliation::NetworkReconciliation::default(),
            &mut assets,
            &mut RewindBuffer::new(),
        )
        .err()
        .expect("remote fault must fail the drain");
        assert!(
            error
                .to_string()
                .contains("transport worker closed its event channel")
        );
        assert!(matches!(error, MultiplayerSessionError::Protocol(_)));
    }

    #[test]
    fn fatal_transport_event_fails_the_mission_drain_loudly() {
        let (mut host, mut manager, mut assets, incoming, _outgoing) = network_drain_fixture();
        incoming
            .send(NetEvent::Fatal(robin_engine::multiplayer::NetFatal::new(
                crate::multiplayer::MultiplayerError::LocalState("test transport failure".into()),
            )))
            .expect("queue fatal event");
        let mut rewind = RewindBuffer::new();
        let mut pending = super::super::runtime::reconciliation::NetworkReconciliation::default();
        let error = drain_net_inputs(
            &mut host,
            &mut manager,
            0,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .err()
        .expect("remote fault must fail the drain");
        assert!(error.to_string().contains("test transport failure"));
        assert!(matches!(error, MultiplayerSessionError::Protocol(_)));
    }

    #[test]
    fn malformed_remote_snapshots_fail_without_changing_the_engine() {
        for frame in [0, 1] {
            let (mut host, mut manager, mut assets, incoming, _outgoing) = network_drain_fixture();
            let before = manager.engine.encode_native_snapshot();
            incoming
                .send(NetEvent::InitialSnapshot {
                    frame,
                    engine_bytes: vec![0, 1, 2],
                })
                .unwrap();
            let result = drain_net_inputs(
                &mut host,
                &mut manager,
                0,
                &mut super::super::runtime::reconciliation::NetworkReconciliation::default(),
                &mut assets,
                &mut RewindBuffer::new(),
            );
            assert!(matches!(result, Err(MultiplayerSessionError::Protocol(_))));
            assert_eq!(before, manager.engine.encode_native_snapshot());
        }
    }

    fn rewind_with_horizon(manager: &EngineManager, start: u32, end: u32) -> RewindBuffer {
        let mut rewind = RewindBuffer::new();
        // Model a snapshot-adopted history: an arbitrary start frame needs
        // an anchor before its inputs can form a replayable journal.
        rewind.seed_initial_anchor(start, &manager.engine);
        for frame in start..end {
            rewind.begin_frame(frame, &manager.engine);
            rewind.end_frame_input(robin_engine::engine::SimulationFrameInput::default());
        }
        assert_eq!(rewind.oldest_cmd_frame(), start);
        rewind
    }

    #[test]
    fn client_too_old_input_requests_a_complete_snapshot_reconnect() {
        let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
        let mut rewind = rewind_with_horizon(&manager, 25, 35);
        incoming
            .send(NetEvent::Input {
                server_frame: 35,
                origin_frame: 23,
                target_frame: 24,
                input: PlayerInput::new(PlayerId(2), PlayerCommand::CrouchDown),
            })
            .expect("queue stale input");
        let mut pending = super::super::runtime::reconciliation::NetworkReconciliation::default();

        let drain = drain_net_inputs(
            &mut host,
            &mut manager,
            35,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");

        assert!(host.transport.reconnecting());
        assert!(pending.pending_frame_count() == 0);
        assert_eq!(
            drain.admission_events,
            [MultiplayerAdmissionEvent::Disconnected]
        );
        assert!(drain.inputs.is_empty());
        assert!(matches!(
            outgoing.try_recv().expect("reconnect request"),
            NetOutbound::ReconnectForSnapshot {
                player_id: PlayerId(1),
                reason,
            } if reason.contains("rollback horizon")
        ));
    }

    #[test]
    fn host_too_old_peer_input_reconnects_every_predicting_client() {
        let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
        host.transport.test_local_seat(PlayerId::HOST);
        let mut rewind = rewind_with_horizon(&manager, 25, 35);
        incoming
            .send(NetEvent::Input {
                server_frame: 35,
                origin_frame: 23,
                target_frame: 24,
                input: PlayerInput::new(PlayerId(2), PlayerCommand::CrouchDown),
            })
            .expect("queue stale peer input");
        let mut pending = super::super::runtime::reconciliation::NetworkReconciliation::default();

        let drain = drain_net_inputs(
            &mut host,
            &mut manager,
            35,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");

        assert!(host.transport.reconnecting());
        assert_eq!(
            drain.admission_events,
            [MultiplayerAdmissionEvent::HostResynchronizing { frame: 35 }]
        );
        assert!(drain.inputs.is_empty());
        assert!(matches!(
            outgoing.try_recv().expect("reconnect-all request"),
            NetOutbound::ReconnectAllForSnapshot { reason }
                if reason.contains("rollback horizon")
        ));
        assert!(matches!(
            outgoing.try_recv().expect("replacement host readiness"),
            NetOutbound::ReadyToSim { frame: 35 }
        ));
        incoming
            .send(NetEvent::Input {
                server_frame: 35,
                origin_frame: 23,
                target_frame: 24,
                input: PlayerInput::new(PlayerId(2), PlayerCommand::CrouchDown),
            })
            .expect("second obsolete input queued before disconnect");
        let repeated = drain_net_inputs(
            &mut host,
            &mut manager,
            35,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");
        assert!(repeated.admission_events.is_empty());
        assert!(
            outgoing.try_recv().is_err(),
            "already pending replacement must not reset again"
        );
        let published_hash = robin_engine::replay::state_hash(&manager.engine);
        for target_frame in [30, 35, 40] {
            incoming
                .send(NetEvent::Input {
                    server_frame: 35,
                    origin_frame: target_frame,
                    target_frame,
                    input: PlayerInput::new(PlayerId(2), PlayerCommand::CrouchDown),
                })
                .expect("in-flight viable input during replacement");
        }
        let frozen = drain_net_inputs(
            &mut host,
            &mut manager,
            35,
            &mut pending,
            &mut assets,
            &mut rewind,
        )
        .expect("network drain succeeds");
        assert!(frozen.inputs.is_empty());
        assert!(frozen.rollback.is_none());
        assert!(pending.pending_frame_count() == 0);
        assert_eq!(
            robin_engine::replay::state_hash(&manager.engine),
            published_hash
        );
    }

    #[test]
    fn rollback_rebuilds_stale_speech_facts_and_retains_replayable_history() {
        use robin_engine::engine::{ExternalFacts, SimulationFrameInput, SoundBoundary};
        for dense_checkpoint in [false, true] {
            let (mut host, mut manager, mut assets, incoming, outgoing) = network_drain_fixture();
            let mut rewind = RewindBuffer::new();
            for frame in 0..2 {
                rewind.begin_frame(frame, &manager.engine);
                let input = if frame == 1 {
                    SimulationFrameInput::default().with_external_facts(
                        ExternalFacts::default().with_sound_boundary(SoundBoundary::live(vec![
                            robin_engine::sound::ResolvedExclamation {
                                actor_id: 74,
                                exclamation_id: 8,
                                identifier: 8,
                                duration_frames: 1,
                            },
                        ])),
                    )
                } else {
                    SimulationFrameInput::default()
                };
                if frame == 1 {
                    rewind.end_paused_input(frame, input.clone().with_hourglass(false));
                }
                rewind.end_frame_input(input);
            }
            assert!(
                rewind.rewind_to(&assets, 2).is_none(),
                "ordinary rewind must not reinterpret recorded speech facts"
            );
            if !dense_checkpoint {
                rewind.clear_recent_checkpoints();
            }
            incoming
                .send(NetEvent::Input {
                    server_frame: 2,
                    origin_frame: 0,
                    target_frame: 0,
                    input: PlayerInput::new(PlayerId::HOST, PlayerCommand::CrouchDown),
                })
                .unwrap();
            let mut pending =
                super::super::runtime::reconciliation::NetworkReconciliation::default();
            let drain = drain_net_inputs(
                &mut host,
                &mut manager,
                2,
                &mut pending,
                &mut assets,
                &mut rewind,
            )
            .expect("peer can recover from rejected predicted history");
            assert!(!host.transport.reconnecting());
            assert!(drain.rollback.is_some());
            assert!(drain.admission_events.is_empty());
            assert!(outgoing.try_recv().is_err());
            assert!(
                rewind.paused_inputs_for(1)[0]
                    .external_facts
                    .sound_boundary
                    .is_none()
            );
            assert!(
                rewind
                    .frame_for(1)
                    .unwrap()
                    .external_facts
                    .sound_boundary
                    .is_none()
            );
            let replayed = rewind
                .rewind_to(&assets, 2)
                .expect("corrected history supports strict replay without another correction");
            assert_eq!(
                replayed.encode_native_snapshot(),
                manager.engine.encode_native_snapshot()
            );
        }
    }

    #[test]
    fn incompatible_shadow_grid_explains_the_host_and_client_settings() {
        use super::{SessionProtocolFailure, incompatible_snapshot};
        let source = SnapshotRestoreError::FastGridLengthMismatch {
            component: SnapshotGridComponent::Sectors,
            snapshot_len: 324,
            level_len: 346,
        };
        let report =
            incompatible_snapshot(0, Ambiance::Day, Ambiance::Night, source.clone()).to_string();
        for detail in ["Day", "Night", "324", "346", "ambience mods"] {
            assert!(report.contains(detail), "{report}");
        }
        assert!(matches!(
            incompatible_snapshot(25, Ambiance::Day, Ambiance::Day, source),
            SessionProtocolFailure::SnapshotIncompatible { frame: 25, .. }
        ));
    }

    #[test]
    fn late_input_preserves_debriefing_achievement_promotion() {
        use crate::session_achievement::{SessionAchievementEligibility, SessionExecutionMode};
        use robin_engine::engine::SimulationFrameInput;
        use robin_engine::game_operation::GameCode;
        use robin_engine::replay::state_hash;
        use std::sync::Arc;

        for (dense, audio) in [(true, true), (true, false), (false, true), (false, false)] {
            let (mut host, mut manager, mut assets, incoming, _outgoing) = network_drain_fixture();
            host.audio.resolves_live_sound = audio;
            let eligibility = SessionAchievementEligibility::from_launch(
                &crate::main_entry::MissionRequest::default(),
                SessionExecutionMode::Interactive,
            );
            host.bind_session_achievement_eligibility(eligibility)
                .unwrap();
            let level = Arc::make_mut(&mut assets);
            Arc::make_mut(&mut level.profile_manager)
                .missions
                .push(Default::default());
            let mut campaign = Campaign::default();
            campaign.missions.push(robin_engine::mission::Mission {
                profile_idx: Some(0),
                ..Default::default()
            });
            campaign.current_mission_idx = Some(0);
            manager.engine = Engine::new_for_test(800.0, 600.0, campaign, level).unwrap();

            let update = PlayerInput::new(
                PlayerId::HOST,
                PlayerCommand::ApplyQuitMissionUpdates {
                    exit_code: GameCode::LevelSucceeded,
                    difficulty: Default::default(),
                    completed_at_unix_seconds: Some(1),
                    campaign_run_nonce: Some(42),
                },
            );
            let input = SimulationFrameInput::new(vec![update.into()]).with_hourglass(false);
            let mut rewind = RewindBuffer::new();
            rewind.begin_frame(0, &manager.engine);
            manager
                .engine
                .advance_frame(&assets, input.clone())
                .unwrap();
            rewind.end_frame_input(input);
            let raw = state_hash(&manager.engine);
            manager
                .engine
                .promote_mission_achievement_results(
                    Default::default(),
                    eligibility.promotion_context(true),
                    &assets.profile_manager,
                )
                .unwrap()
                .unwrap();
            let settled = state_hash(&manager.engine);
            assert_ne!(raw, settled);
            if !dense {
                rewind.clear_recent_checkpoints();
            }
            incoming
                .send(NetEvent::Input {
                    server_frame: 1,
                    origin_frame: 0,
                    target_frame: 0,
                    input: PlayerInput::new(
                        PlayerId::HOST,
                        PlayerCommand::PerformOrientation {
                            mouse_map: robin_engine::coordinates::MapPoint::new(278., 323.),
                        },
                    ),
                })
                .unwrap();
            let drain = drain_net_inputs(
                &mut host,
                &mut manager,
                1,
                &mut Default::default(),
                &mut assets,
                &mut rewind,
            )
            .unwrap();
            assert!(drain.rollback.is_some());
            assert_eq!(state_hash(&manager.engine), settled);
            let retained = rewind
                .restore_recent(&assets, 1, RestorePolicy::Exact)
                .unwrap();
            assert_eq!(state_hash(&retained.engine), settled);
        }
    }

    #[test]
    fn late_terminal_command_stops_predicted_hourglasses_after_mission_exit() {
        use robin_engine::engine::SimulationFrameInput;
        for dense_checkpoint in [false, true] {
            let (_, mut manager, mut assets, _, _) = network_drain_fixture();
            use robin_engine::element::{ActorPc, Entity, PcData};
            std::sync::Arc::make_mut(&mut std::sync::Arc::make_mut(&mut assets).profile_manager)
                .characters
                .push(Default::default());
            manager.engine.test_add_entity(Entity::Pc(ActorPc {
                element: Default::default(),
                actor: Default::default(),
                human: Default::default(),
                pc: PcData {
                    life_points: 100,
                    forbidden_expressions: vec![(14, 75)],
                    ..Default::default()
                },
            }));
            manager.engine.test_set_mission_flags(false, false, true);
            let mut expected = manager.engine.clone();
            let quit = PlayerInput::new(PlayerId::HOST, PlayerCommand::QuitMissionRequested);
            let mut rewind = RewindBuffer::new();
            for frame in 0..3 {
                rewind.begin_frame(frame, &manager.engine);
                let input = SimulationFrameInput {
                    simulation_body_allowed: false,
                    ..Default::default()
                };
                manager
                    .engine
                    .advance_frame(&assets, input.clone())
                    .unwrap();
                rewind.end_frame_input(input);
                let authoritative = if frame == 0 {
                    SimulationFrameInput::new(vec![quit.clone().into()])
                } else {
                    SimulationFrameInput::default().with_hourglass(false)
                };
                expected.advance_frame(&assets, authoritative).unwrap();
            }
            assert!(rewind.splice_late_input(0, quit));
            let corrected = if dense_checkpoint {
                rewind_from_recent_timeline_history(
                    3,
                    &assets,
                    &mut rewind,
                    0,
                    1,
                    true,
                    &mut Vec::new(),
                )
                .unwrap()
                .0
            } else {
                rewind.clear_recent_checkpoints();
                rewind
                    .rewind_to_corrected_observe(
                        &assets,
                        3,
                        |engine, frame| {
                            super::super::tick::reconstruct_live_sound_boundary(
                                engine, &assets, frame,
                            )
                        },
                        |_, _| {},
                    )
                    .unwrap()
            };
            let restored =
                Engine::decode_native_snapshot(&corrected.encode_native_snapshot()).unwrap();
            assert_eq!(
                restored.mission().terminal_outcome,
                Some(robin_engine::game_operation::GameCode::LevelSucceeded)
            );
            assert_eq!(
                robin_engine::replay::state_hash(&corrected),
                robin_engine::replay::state_hash(&expected)
            );
        }
    }

    #[test]
    fn late_speech_command_resolves_at_previously_silent_boundary() {
        check_late_speech(true);
    }

    #[test]
    fn late_speech_command_stays_pending_without_audio() {
        check_late_speech(false);
    }

    fn check_late_speech(resolves_live_sound: bool) {
        use robin_engine::engine::{
            SimulationFrameInput, SpeechTimingCatalog, SpeechTimingGroup, SpeechTimingVariant,
        };
        use std::sync::Arc;
        for dense_checkpoint in [false, true] {
            let (_, mut manager, mut assets, _, _) = network_drain_fixture();
            let pc = crate::host::test_support::add_pc_with_status(
                &mut manager.engine,
                10.0,
                10.0,
                robin_engine::element::Posture::Upright,
                true,
                100,
            );
            let assets_mut = Arc::make_mut(&mut assets);
            Arc::make_mut(&mut assets_mut.profile_manager).characters =
                vec![robin_engine::profiles::CharacterProfile {
                    exclamation_id: 0x5742_0000,
                    ..Default::default()
                }];
            assets_mut
                .audio
                .publish_timing(
                    Default::default(),
                    Arc::new(SpeechTimingCatalog {
                        groups: [(
                            0x5742_000e,
                            SpeechTimingGroup {
                                gaps: 0,
                                variants: vec![SpeechTimingVariant {
                                    sample_identity: "fixture.wav".into(),
                                    duration_frames: Some(25),
                                }],
                            },
                        )]
                        .into_iter()
                        .collect(),
                    }),
                    Default::default(),
                )
                .unwrap();
            let mut rewind = RewindBuffer::new();
            for frame in 0..2 {
                rewind.begin_frame(frame, &manager.engine);
                // Keep the synthetic PC out of world ticking; speech commands and
                // sound boundary admission still run through the production engine.
                let mut input = SimulationFrameInput::default();
                input.simulation_body_allowed = false;
                manager
                    .engine
                    .advance_frame(&assets, input.clone())
                    .unwrap();
                rewind.end_frame_input(input);
            }
            assert!(rewind.splice_late_input(
                0,
                PlayerInput::new(
                    PlayerId::HOST,
                    PlayerCommand::HeroSpeak {
                        pc_id: pc,
                        expression: 14
                    }
                )
            ));
            if !dense_checkpoint {
                rewind.clear_recent_checkpoints();
            }
            let corrected = if dense_checkpoint {
                rewind_from_recent_timeline_history(
                    2,
                    &assets,
                    &mut rewind,
                    0,
                    1,
                    resolves_live_sound,
                    &mut Vec::new(),
                )
                .unwrap()
                .0
            } else {
                rewind
                    .rewind_to_corrected_observe(
                        &assets,
                        2,
                        |engine, frame| {
                            super::super::tick::reconstruct_network_sound_boundary(
                                engine,
                                &assets,
                                frame,
                                resolves_live_sound,
                            )
                        },
                        |_, _| {},
                    )
                    .unwrap()
            };
            if resolves_live_sound {
                let speech = rewind
                    .frame_for(1)
                    .unwrap()
                    .external_facts
                    .sound_boundary
                    .as_ref()
                    .expect("late speech gains a boundary even when prediction was silent");
                assert_eq!(speech.resolutions.len(), 1);
                assert_eq!(speech.resolutions[0].actor_id, pc.index());
                assert_eq!(speech.resolutions[0].duration_frames, 25);
                assert!(corrected.sound_sim().pending_exclamations.is_empty());
            } else {
                assert!(
                    rewind
                        .frame_for(1)
                        .unwrap()
                        .external_facts
                        .sound_boundary
                        .is_none()
                );
                assert_eq!(corrected.sound_sim().pending_exclamations.len(), 1);
            }
            let replayed = rewind.rewind_to(&assets, 2).unwrap();
            assert_eq!(
                replayed.encode_native_snapshot(),
                corrected.encode_native_snapshot()
            );
        }
    }

    #[test]
    fn failed_history_rebuild_does_not_publish_partial_facts_or_checkpoints() {
        use robin_engine::engine::{ExternalFacts, SimulationFrameInput, SoundBoundary};
        for dense_checkpoint in [false, true] {
            let (_host, manager, assets, _incoming, _outgoing) = network_drain_fixture();
            let mut rewind = RewindBuffer::new();
            for frame in 0..2 {
                rewind.begin_frame(frame, &manager.engine);
                rewind.end_frame_input(SimulationFrameInput::default().with_external_facts(
                    ExternalFacts::default().with_sound_boundary(SoundBoundary::live(Vec::new())),
                ));
            }
            for frame in 1..=3 {
                rewind.checkpoint_recent(frame, &manager.engine);
            }
            let before = serde_json::to_value(rewind.frame_for(1)).unwrap();
            // Frame 2 is missing. Frame 1's empty live sound boundary would be
            // removed on success, but neither tier may publish a partial rebuild.
            if dense_checkpoint {
                assert!(
                    rewind_from_recent_timeline_history(
                        3,
                        &assets,
                        &mut rewind,
                        1,
                        1,
                        true,
                        &mut Vec::new()
                    )
                    .is_none()
                );
            } else {
                rewind.begin_session();
                assert!(
                    rewind
                        .rewind_to_corrected_observe(
                            &assets,
                            3,
                            |engine, frame| super::super::tick::reconstruct_live_sound_boundary(
                                engine, &assets, frame
                            ),
                            |_, _| {}
                        )
                        .is_none()
                );
            }
            assert_eq!(serde_json::to_value(rewind.frame_for(1)).unwrap(), before);
            for frame in 2..=3 {
                assert!(
                    rewind
                        .restore_recent(&assets, frame, RestorePolicy::Exact)
                        .is_some()
                );
            }
        }
    }
}

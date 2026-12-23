//! Game-flow callbacks, save/load plumbing, and mission-launch helpers.

use crate::app_effect::{AppEffect, AppEffectExecutionError, AppEffectQueue};
use crate::autosave::{AutosaveCoordinator, AutosavePollResult, AutosaveReason};
use crate::host::ApplicationContext;
use crate::leaderboard_mission_end::{
    MissionEndLeaderboardBackground, MissionEndLeaderboardController,
};
use crate::renderer::Renderer;
use crate::save_file::special_slots;
use crate::savegame::{SaveGameManager, SlotHandle};
use crate::sound::{Jingle as SoundJingle, SoundMode as AudioSoundMode};
use robin_assets::picture::Picture;
use robin_engine::campaign as engine_campaign;
use robin_engine::campaign::Campaign;
use robin_engine::engine as engine_api;
use robin_engine::profiles as engine_profiles;
use robin_engine::profiles::{MissionLocation, ProfileManager};

use super::launch::LaunchConfig;
use crate::game_session::MissionError;

mod executor;
mod load_owner;
mod profile;
pub use load_owner::PreparedLoad;

/// Real implementation of [`GameCallbacks`](crate::game::GameCallbacks)
/// for the pure-Rust path.  Owns the [`SaveGameManager`] and serves as
/// the integration point between the Game state machine and persistent
/// storage.
///
/// Non-save callbacks enqueue host effects or drive the game-flow state machine.
///
/// ### Save/load semantics
///
/// The callback trait passes the `Campaign` but not the `Engine`, so
/// `request_save` / `request_load` only queue an intent here.
/// The actual file I/O — which needs live engine access — is performed
/// by [`crate::game_session::perform_pending_save_load`] before the next
/// engine tick, using [`crate::save_file::GameSaveFile`].
pub(crate) struct RustCallbacks {
    pub(crate) multiplayer_campaign: crate::multiplayer::MultiplayerCampaignSession,
    application_context: ApplicationContext,
    /// Save-slot metadata manager, persists slot list as `saves.json`.
    pub save_manager: SaveGameManager,
    autosave: AutosaveCoordinator,
    profile_clock_credits: profile::ProfileClockCredits,
    /// Pending save/load request queued by the state machine, handled
    /// before the next engine tick in `game_session`.
    pending: Option<OperationRequest>,
    /// Startup restore already applied before initial snapshot publication.
    /// Its replay/UI receipt is delivered once at the first frame boundary.
    bootstrap_restore: Option<OperationOutcome>,
    /// Ordered game-flow effects awaiting the host executor. A FIFO is
    /// required because one transition can request Menu and then Mission
    /// sound in the same frame; neither request may overwrite the other.
    pub app_effects: AppEffectQueue,
    /// Application-lifetime presentation mailbox, distinct from operation I/O.
    /// Kept across mission teardown because autosaves finish asynchronously.
    pub(crate) autosave_notices: AutosaveNotices,

    /// Consented leaderboard authorization/uploads survive mission teardown and
    /// are cooperatively polled by the next session frame.
    leaderboard_background: MissionEndLeaderboardBackground,
}

#[derive(Debug, Clone, Copy, serde::Serialize, serde::Deserialize)]
pub(crate) struct PendingMultiplayerCampaignExit {
    pub not_before_frame: u32,
    pub mission_id: u32,
}

/// Exact prepared ownership passed through the outer mission reload loop.
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct PendingLevelLoad {
    load: PreparedLoad,
}
impl PendingLevelLoad {
    pub(crate) fn new(load: PreparedLoad) -> Self {
        Self { load }
    }
    pub(crate) fn save(&self) -> &crate::save_file::GameSaveFile {
        self.load.save()
    }
    pub(crate) fn mission_id(&self) -> u32 {
        self.load.mission_id()
    }
    pub(crate) fn into_load(self) -> PreparedLoad {
        self.load
    }
    pub(crate) fn validate_slot(&self, manager: &SaveGameManager) -> anyhow::Result<()> {
        self.load.validate_slot(manager)
    }
}

/// Slot-type-dependent post-load state the frame loop must apply once
/// the engine has been loaded. Thread the slot type through so we can
/// replay the continue / campaign-map fix-ups without the save-I/O layer
/// needing a `&mut Game` handle.
#[derive(Debug, Clone, Copy, serde::Serialize, serde::Deserialize)]
pub struct PostLoadSync {
    /// True when the loaded slot is the Continue auto-save.
    pub is_continue: bool,
}

/// Which banner to show after a save/load succeeds.
#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub enum SaveBannerKind {
    Saved,
    Loaded,
    Autosaved,
    AutosaveFailed,
    SaveFailed,
}

/// Pending save/load intent set by the state machine and consumed
/// outside the callback boundary by `game_session`.
#[derive(Clone, serde::Serialize, serde::Deserialize)]
pub enum SaveLoadRequest {
    /// Persist the current engine state to the caller-provided slot.
    /// `None` slot = write the Continue auto-save.
    Save {
        slot: Option<SlotHandle>,
        mission_id: u32,
    },
    /// Load a save and apply it to the engine.
    /// `None` slot = load the Continue auto-save.
    ///
    /// `mission_id` records the mission expected by the request producer.
    /// Apply-time validation derives the active mission from the live Engine,
    /// validates the decoded header against its campaign, and routes a valid
    /// cross-mission payload through the session reload boundary.
    Load {
        slot: Option<SlotHandle>,
        mission_id: u32,
    },
    /// Exact payload and local/committed authority already admitted together.
    ApplyLoad(PreparedLoad),
    /// Write the Restart auto-save (pre-restart snapshot), called once
    /// per mission right after level init finishes. The live campaign
    /// supplies the required mission ID when the request is processed.
    Restart,
    /// Apply the Restart auto-save to the engine, restoring the
    /// pristine post-level-init state without reloading the level.
    /// Called when the op code transitions to a level-restart
    /// (typically from a script command).
    LoadRestart,
    /// Write the Continue auto-save (quit / end-of-mission flow).
    Continue { mission_id: u32 },
    /// Write the QuickSave auto-save (F5 hotkey).
    /// Rotates the previous QuickSave to ExQuickSave and then writes
    /// the fresh snapshot.
    QuickSave { mission_id: u32 },
    /// Load the QuickSave auto-save (F12 hotkey).
    ///
    /// `use_backup` selects the previous (ExQuickSave) slot when `Shift`
    /// is held at keypress time. Without Shift, loads the newest
    /// QuickSave.
    QuickLoad { use_backup: bool },
    /// Write the Sherwood checkpoint save (transition out of Sherwood map).
    Sherwood { mission_id: u32 },
}

#[derive(Clone, serde::Serialize, serde::Deserialize)]
struct OperationRequest {
    action: SaveLoadRequest,
}

/// Which replay-timeline-relevant effect a flushed save/load request had.
///
/// Consumed by `TimelineRuntime::note_save_load_event`, which turns saves
/// into replay save markers and same-session loads into linear load-back
/// records.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub(crate) enum SaveLoadEvent {
    /// A save payload capturing the current engine state was written.
    SaveWritten {
        identity: crate::save_file::ReplaySaveIdentity,
    },
    /// A save payload was applied to the live engine, replacing its state.
    LoadApplied {
        /// Required decoded save before post-load fixups, including marker-backed loads.
        snapshot: Vec<u8>,
        /// Identity computed from the decoded payload before post-load fixups
        /// mutate the live engine.
        identity: crate::save_file::ReplaySaveIdentity,
        /// Whether the decoded payload came from the Continue auto-save.
        is_continue: bool,
    },
}

/// Explicit presentation reducer for asynchronous completion results. The
/// existing policy is latest autosave completion wins; a manual-operation
/// banner takes this frame without consuming the pending autosave notice.
#[derive(Debug, Default, serde::Serialize, serde::Deserialize)]
pub(crate) struct AutosaveNotices {
    pending: Option<SaveBannerKind>,
}

impl AutosaveNotices {
    pub(crate) fn observe(&mut self, results: impl IntoIterator<Item = AutosavePollResult>) {
        for result in results {
            self.pending = Some(match result {
                AutosavePollResult::Saved { .. } => SaveBannerKind::Autosaved,
                AutosavePollResult::Failed { .. } => SaveBannerKind::AutosaveFailed,
            });
        }
    }

    pub(crate) fn enqueue_failed(&mut self) {
        self.pending = Some(SaveBannerKind::AutosaveFailed);
    }

    pub(crate) fn enqueue_save_failed(&mut self, details: String) {
        tracing::error!("Save operation failed: {details}");
        self.pending = Some(SaveBannerKind::SaveFailed);
    }

    pub(crate) fn select_banner(
        &mut self,
        manual: Option<SaveBannerKind>,
    ) -> Option<SaveBannerKind> {
        manual.or_else(|| self.pending.take())
    }
}

/// One executor result consumed by the frame that requested the operation.
/// Restore synchronization and frontend cleanup cannot leak through mutable
/// callback flags into a later frame. Autosave notices remain independently
/// queued because autosaves do not run through this executor.
#[derive(Debug, serde::Serialize, serde::Deserialize)]
pub(crate) struct OperationOutcome {
    pub completion: OperationCompletion,
    /// The state-affecting event that actually completed, if any.
    pub event: Option<SaveLoadEvent>,
    pub banner: Option<SaveBannerKind>,
    pub load_error: Option<String>,
}

#[derive(Debug, serde::Serialize, serde::Deserialize)]
pub(crate) enum OperationCompletion {
    NotPending,
    Handled,
    Restored {
        sync: PostLoadSync,
        reset_input: bool,
    },
    RestartRequested,
    Transition(PendingLevelLoad),
}

impl OperationOutcome {
    pub(super) fn load_failed(error: impl std::fmt::Display) -> Self {
        Self {
            load_error: Some(format!("The saved game could not be loaded.\n\n{error}")),
            ..Self::NO_EVENT
        }
    }

    pub(crate) fn processed(&self) -> bool {
        !matches!(self.completion, OperationCompletion::NotPending)
    }
    pub(crate) fn restore(&self) -> Option<PostLoadSync> {
        match self.completion {
            OperationCompletion::Restored { sync, .. } => Some(sync),
            _ => None,
        }
    }
    pub(crate) fn reset_input(&self) -> bool {
        matches!(
            self.completion,
            OperationCompletion::Restored {
                reset_input: true,
                ..
            }
        )
    }
    pub(crate) fn restart_requested(&self) -> bool {
        matches!(self.completion, OperationCompletion::RestartRequested)
    }
    #[cfg(all(test, not(target_arch = "wasm32")))]
    pub(crate) fn transition(&self) -> Option<&PendingLevelLoad> {
        match &self.completion {
            OperationCompletion::Transition(load) => Some(load),
            _ => None,
        }
    }
    pub(crate) fn take_transition(&mut self) -> Option<PendingLevelLoad> {
        if !matches!(self.completion, OperationCompletion::Transition(_)) {
            return None;
        }
        let OperationCompletion::Transition(load) =
            std::mem::replace(&mut self.completion, OperationCompletion::Handled)
        else {
            unreachable!("transition checked above")
        };
        Some(load)
    }
    const NOT_PENDING: Self = Self {
        completion: OperationCompletion::NotPending,
        event: None,
        banner: None,
        load_error: None,
    };
    const NO_EVENT: Self = Self {
        completion: OperationCompletion::Handled,
        event: None,
        banner: None,
        load_error: None,
    };
}

impl RustCallbacks {
    /// A host iteration has one operation slot. The last request before the
    /// flush replaces an earlier request, preserving the existing UI/script
    /// precedence; these are choices, not a FIFO of disk writes.
    pub(crate) fn queue_operation(&mut self, request: SaveLoadRequest) {
        self.pending = Some(OperationRequest { action: request });
    }

    pub(crate) fn pending_request(&self) -> Option<&SaveLoadRequest> {
        self.pending.as_ref().map(|request| &request.action)
    }

    pub(crate) fn clear_operation(&mut self) {
        self.pending = None;
        self.bootstrap_restore = None;
    }

    pub(crate) fn take_initial_request(&mut self) -> Option<SaveLoadRequest> {
        self.pending.take().map(|request| {
            assert!(
                !matches!(&request.action, SaveLoadRequest::ApplyLoad(load) if load.is_committed()),
                "initial menu load cannot consume a committed in-session transition"
            );
            request.action
        })
    }

    /// Consume replay restoration before publishing the startup network frame.
    /// The remaining receipt still drives first-frame presentation refreshes.
    pub(crate) fn take_bootstrap_replay_event(&mut self) -> Option<SaveLoadEvent> {
        self.bootstrap_restore.as_mut()?.event.take()
    }

    pub fn new(
        application_context: ApplicationContext,
    ) -> Result<Self, crate::save_recovery::SaveStoreOpenError> {
        let save_manager = crate::save_recovery::try_open(&application_context)?;
        Ok(Self::with_save_manager(application_context, save_manager))
    }

    pub(crate) fn for_replay(application_context: ApplicationContext) -> Self {
        Self::with_save_manager(application_context, SaveGameManager::disabled())
    }

    pub(crate) async fn new_for_window(
        application_context: ApplicationContext,
        window: &mut crate::window::GameWindow,
    ) -> Result<Option<Self>, MissionError> {
        // TODO(10/F11): leaf returns String (save-store recovery dialog).
        match crate::save_recovery::open_for_launch(&application_context, window)
            .await
            .map_err(MissionError::save)?
        {
            crate::save_recovery::OpenedSaveStore::Ready(manager) => {
                Ok(Some(Self::with_save_manager(application_context, manager)))
            }
            crate::save_recovery::OpenedSaveStore::Cancelled
            | crate::save_recovery::OpenedSaveStore::ExitRequested => Ok(None),
        }
    }

    fn with_save_manager(
        application_context: ApplicationContext,
        save_manager: SaveGameManager,
    ) -> Self {
        Self {
            multiplayer_campaign: crate::multiplayer::MultiplayerCampaignSession::default(),
            application_context,
            save_manager,
            autosave: AutosaveCoordinator::default(),
            profile_clock_credits: profile::ProfileClockCredits::default(),
            pending: None,
            bootstrap_restore: None,
            app_effects: AppEffectQueue::default(),
            leaderboard_background: MissionEndLeaderboardBackground::default(),
            autosave_notices: AutosaveNotices::default(),
        }
    }

    pub(crate) fn detach_leaderboard_submission(
        &mut self,
        controller: MissionEndLeaderboardController,
    ) {
        self.leaderboard_background.adopt(controller);
    }

    pub(crate) fn poll_leaderboard_submissions(&mut self) {
        self.leaderboard_background.poll(&self.application_context);
        self.application_context.poll_leaderboard_receipts();
    }

    pub(crate) fn application_context(&self) -> ApplicationContext {
        self.application_context.clone()
    }

    pub(crate) fn autosave_enabled(&self) -> bool {
        self.application_context
            .with_active_profile(|profile| profile.gameplay_config.autosave_enabled)
            .unwrap_or_else(|error| panic!("autosave requires an active profile: {error}"))
    }

    pub(crate) fn plan_autosave(
        &mut self,
        enabled_and_allowed: bool,
        snapshot_available: bool,
        mission_id: u32,
        frame: u64,
        backgrounded: bool,
        terminal_transition: bool,
    ) -> Option<AutosaveReason> {
        self.autosave.plan(
            enabled_and_allowed,
            snapshot_available,
            mission_id,
            frame,
            backgrounded,
            terminal_transition,
        )
    }

    pub(crate) fn enqueue_autosave(
        &mut self,
        request: crate::autosave::AutosaveRequest<'_>,
        thumbnail: Option<crate::save_file::Thumbnail>,
        reason: AutosaveReason,
    ) -> Result<(), MissionError> {
        self.autosave
            .enqueue(&self.save_manager, request, thumbnail, reason)
            .map_err(|error| MissionError::save(format!("{error:#}")))
    }

    #[cfg(target_arch = "wasm32")]
    pub(crate) fn enqueue_initial_autosave_with_thumbnail(
        &mut self,
        host: &crate::host::Host,
        game: &crate::game::Game,
        engine: &engine_api::Engine,
        mission_id: u32,
        profiles: &engine_profiles::ProfileManager,
        thumbnail: std::pin::Pin<
            Box<dyn std::future::Future<Output = Option<crate::save_file::Thumbnail>>>,
        >,
    ) -> Result<(), MissionError> {
        self.autosave
            .enqueue_initial_with_thumbnail(
                &self.save_manager,
                crate::autosave::AutosaveRequest {
                    host,
                    game,
                    engine,
                    mission_id,
                    profiles,
                },
                thumbnail,
            )
            .map_err(|error| MissionError::save(format!("{error:#}")))
    }

    pub(crate) fn poll_autosaves(&mut self) -> Vec<AutosavePollResult> {
        if let Err(error) = self.save_manager.poll_background() {
            self.autosave_notices
                .enqueue_save_failed(format!("{error:#}"));
        }
        self.autosave.poll(&mut self.save_manager)
    }

    /// Retire every accepted filesystem operation before returning to a menu,
    /// changing profiles, or reporting session completion. Always drain both
    /// owners even when one reports failure.
    pub(crate) fn finish_save_operations(
        &mut self,
    ) -> Result<(), crate::game_session::MissionError> {
        let mut errors = Vec::new();
        if let Err(error) = self.save_manager.finish_background() {
            let error = format!("{error:#}");
            self.autosave_notices.enqueue_save_failed(error.clone());
            errors.push(error);
        }
        for result in self.autosave.shutdown_and_poll(&mut self.save_manager) {
            if let AutosavePollResult::Failed {
                filename, error, ..
            } = result
            {
                self.autosave_notices.enqueue_failed();
                errors.push(format!(
                    "autosave {filename} failed during retirement: {error}"
                ));
            }
        }
        if errors.is_empty() {
            Ok(())
        } else {
            Err(crate::game_session::MissionError::save(errors.join("; ")))
        }
    }
}

impl Drop for RustCallbacks {
    fn drop(&mut self) {
        let results = self.autosave.shutdown_and_poll(&mut self.save_manager);
        for result in results {
            match result {
                AutosavePollResult::Saved { filename, reason } => {
                    tracing::info!(filename, ?reason, "Autosave completed during shutdown");
                }
                AutosavePollResult::Failed {
                    filename,
                    reason,
                    error,
                } => {
                    tracing::error!(
                        filename,
                        ?reason,
                        "Autosave failed during shutdown: {error}"
                    );
                }
            }
        }
    }
}

impl SaveLoadRequest {
    /// Whether this request writes a save payload and should get a fresh
    /// thumbnail from a rendered frame.
    pub(crate) fn writes_save_payload(&self) -> bool {
        matches!(
            self,
            SaveLoadRequest::Save { .. }
                | SaveLoadRequest::Restart
                | SaveLoadRequest::Continue { .. }
                | SaveLoadRequest::QuickSave { .. }
                | SaveLoadRequest::Sherwood { .. }
        )
    }
}

impl crate::game::GameCallbacks for RustCallbacks {
    fn request_save(&mut self, campaign: &Campaign, profiles: &engine_profiles::ProfileManager) {
        let mission_id = current_mission_id(campaign, profiles);
        self.queue_operation(SaveLoadRequest::Save {
            slot: None,
            mission_id,
        });
    }
    fn request_load(&mut self, mission_id: u32) {
        self.queue_operation(SaveLoadRequest::Load {
            slot: None,
            mission_id,
        });
    }
    fn request_restart_snapshot(&mut self, write: bool) {
        self.queue_operation(if write {
            SaveLoadRequest::Restart
        } else {
            SaveLoadRequest::LoadRestart
        });
    }
    fn request_continue_save(&mut self, mission_id: u32) {
        self.queue_operation(SaveLoadRequest::Continue { mission_id });
    }
    fn save_profiles(&mut self) {
        self.application_context
            .save_player_profiles()
            .unwrap_or_else(|error| panic!("save_profiles lost its ApplicationContext: {error}"))
            .log_persistence_error("save_profiles failed");
    }
    fn synchronize_profile_with_campaign(
        &mut self,
        campaign: &Campaign,
        profiles: &engine_profiles::ProfileManager,
    ) {
        let mission_secs = if campaign.latest_mission_attempt().is_some_and(|attempt| {
            attempt.kind() == robin_engine::campaign_history::MissionAttemptKind::HistoryReplay
        }) {
            0
        } else {
            self.get_current_playing_time(campaign)
        };
        profile::synchronize_metrics(
            &self.application_context,
            &mut self.profile_clock_credits,
            campaign,
            profiles,
            mission_secs,
        );
    }
    fn save_game_file_exists(&self) -> bool {
        self.save_manager
            .find_by_filename(special_slots::CONTINUE)
            .map(|idx| self.save_manager.slot_file_exists(idx))
            .unwrap_or(false)
    }
    fn save_game_mission_id(&self) -> u32 {
        let idx = self
            .save_manager
            .find_by_filename(special_slots::CONTINUE)
            .expect("save_game_mission_id: Continue slot must exist after file-exists check");
        required_mission_id(
            self.save_manager.slot_mission_id(idx),
            "save_game_mission_id: Continue slot must have a cached mission ID",
        )
    }
    fn emit_app_effect(&mut self, effect: AppEffect) {
        self.app_effects.push(effect);
    }
    fn send_script_message(&mut self, target: u32, message: u32) {
        tracing::debug!("Script message: target={} msg={}", target, message);
    }
    fn get_current_playing_time(&self, campaign: &Campaign) -> u32 {
        // Returns deterministic simulation seconds. Downstream consumers
        // (debriefing mission-length, profile `play_time` sync) all see
        // the campaign-owned counter.
        campaign
            .get_value(engine_campaign::CampaignValue::MissionLength)
            .max(0) as u32
    }
}

/// Require a real mission ID from state that has already been established.
///
/// The original game directly
/// dereference the campaign's current mission/profile when comparing or
/// writing saves; zero is not substituted for missing required state.
pub(crate) fn required_mission_id(mission_id: Option<u32>, context: &str) -> u32 {
    let mission_id = mission_id.unwrap_or_else(|| panic!("{context}"));
    assert_ne!(mission_id, 0, "{context}: mission ID zero is invalid");
    mission_id
}

/// Resolve the required mission profile ID of the campaign's current mission.
pub(crate) fn current_mission_id(
    campaign: &Campaign,
    profiles: &engine_profiles::ProfileManager,
) -> u32 {
    required_mission_id(
        campaign
            .current_mission_idx
            .and_then(|idx| campaign.missions.get(idx))
            .map(|m| m.profile(profiles).id),
        "current_mission_id: campaign must have a valid current mission",
    )
}

/// Validate the mission identity embedded redundantly in a save header and
/// its authoritative campaign snapshot before any destination Engine exists.
pub(crate) fn validate_save_mission(
    save: &crate::save_file::GameSaveFile,
    profiles: &engine_profiles::ProfileManager,
) -> Result<usize, MissionError> {
    let mission_id = save.header.mission_id;
    if mission_id == 0 {
        return Err(MissionError::save("save header mission ID zero is invalid"));
    }
    let campaign = save.engine.campaign();
    let mut mission_idx = None;
    for (index, mission) in campaign.missions.iter().enumerate() {
        let profile_idx = mission.profile_idx.ok_or_else(|| {
            MissionError::save(format!(
                "save campaign mission at index {index} has no profile_idx"
            ))
        })? as usize;
        let profile = profiles.missions.get(profile_idx).ok_or_else(|| {
            MissionError::save(format!(
                "save campaign mission at index {index} references out-of-range profile_idx {profile_idx}"
            ))
        })?;
        if profile.id == mission_id && mission_idx.is_none() {
            mission_idx = Some(index);
        }
    }
    let mission_idx = mission_idx.ok_or_else(|| {
        MissionError::save(format!(
            "save mission id {mission_id} is absent from its campaign"
        ))
    })?;
    if campaign.current_mission_idx != Some(mission_idx) {
        return Err(MissionError::save(format!(
            "save campaign current mission {:?} does not match header mission id {mission_id} at index {mission_idx}",
            campaign.current_mission_idx,
        )));
    }
    if !campaign.has_restart_simulation_checkpoint() {
        return Err(MissionError::save(
            "save campaign is missing its mission restart checkpoint",
        ));
    }
    Ok(mission_idx)
}

/// Validate the decoded current schema and decide whether its immutable level
/// assets match the active mission. `Some(id)` means the
/// payload is valid but must be routed through a mission reload before apply;
/// `None` means it may be applied to the current assets. A different asset
/// descriptor is deliberately returned before profile lookup: the outer
/// session must first unmount the old lifetime and resolve the exact saved
/// descriptor, then validate the saved campaign against the reconstructed
/// profile graph.
pub(crate) fn validated_save_reload_target(
    save: &crate::save_file::GameSaveFile,
    profiles: &engine_profiles::ProfileManager,
    active_mission_id: u32,
    active_mission_assets: &robin_engine::mission_assets::MissionAssetDescriptor,
    active_spellforge_package: Option<&robin_engine::spellforge::SpellforgePackage>,
) -> Result<Option<u32>, MissionError> {
    assert_ne!(
        active_mission_id, 0,
        "validated_save_reload_target: active mission ID zero is invalid"
    );
    save.validate_current_schema()
        .map_err(|error| MissionError::save(format!("invalid current save schema: {error:#}")))?;
    if save.header.mission_id != active_mission_id
        || save.header.mission_assets != *active_mission_assets
        || save.engine.spellforge_package().as_deref() != active_spellforge_package
    {
        return Ok(Some(save.header.mission_id));
    }
    if save.header.mission_profiles.is_some() {
        let mut restored = profiles.clone();
        save.header
            .restore_mission_profiles(&mut restored)
            .map_err(|error| MissionError::save(format!("{error:#}")))?;
        validate_save_mission(save, &restored)?;
        if restored.missions.len() != profiles.missions.len() {
            // Even the same mission needs fresh immutable assets when a saved
            // campaign references additional session-generated profiles.
            return Ok(Some(save.header.mission_id));
        }
    } else {
        validate_save_mission(save, profiles)?;
    }
    Ok(None)
}

/// Execute queued game-flow effects against the narrow host facilities they
/// are allowed to mutate: sound playback and mouse-event acceptance.
///
/// Call after `game.process_operation` and before any early return from code
/// that emitted an effect. The callback boundary cannot touch these host
/// resources directly because the frame loop owns them.
pub(crate) fn execute_app_effects(
    effects: &mut AppEffectQueue,
    sound: &mut crate::sound::SoundManager,
    threaded_input: &mut crate::input::ThreadedInput,
    mut audio_backend: Option<&mut dyn crate::sound::AudioBackend>,
) {
    let result: Result<(), AppEffectExecutionError<std::convert::Infallible>> = effects
        .try_execute(|effect| {
            match effect {
                AppEffect::SetSoundMode(mode) => {
                    // `None` is an explicit audio-disabled state established
                    // by setup (`-NOSOUND`, headless, or a logged init
                    // failure), so acknowledging sound-only effects here is
                    // intentional rather than a fabricated fallback value.
                    if let Some(backend) = audio_backend.as_deref_mut() {
                        let sound_mode = match mode {
                            crate::app_effect::SoundMode::Menu => AudioSoundMode::Menu,
                            crate::app_effect::SoundMode::Mission => AudioSoundMode::Mission,
                        };
                        sound.set_mode(sound_mode, backend);
                    }
                }
                AppEffect::PlayJingle(jingle) => {
                    if let Some(backend) = audio_backend.as_deref_mut() {
                        let sound_jingle = match jingle {
                            crate::app_effect::Jingle::MissionWon => SoundJingle::MissionWon,
                            crate::app_effect::Jingle::MissionLost => SoundJingle::MissionLost,
                        };
                        sound.play_jingle(sound_jingle, backend);
                    }
                }
                AppEffect::SetMouseEnabled(enabled) => {
                    // Disable the input pump's mouse-event branch during
                    // cinematics / mission briefings / movie playback so
                    // motion and clicks do not leak to the game.
                    threaded_input.set_enabled(enabled);
                }
            }
            Ok(())
        });

    if let Err(AppEffectExecutionError::Effect { source, .. }) = result {
        match source {}
    }
}

/// Flush any pending save/load request queued by the Game state machine.
///
/// Called from `game_session` between `game.process_operation` and the
/// next engine tick.  This is where the actual disk I/O happens, with
/// live access to both engine and campaign.
///
/// `thumbnail` is the captured screen preview written alongside save
/// slots, right after the main save payload.  Callers should render a
/// dedicated throwaway frame and read it back, mirroring the HTTP
/// screenshot path, so thumbnail contents never depend on stale render
/// target state.  If the capture failed or the caller has no renderer
/// handy, pass `None` and the save is written without a thumbnail.
fn replay_save_written_event(
    engine: &engine_api::Engine,
    host: &crate::host::Host,
    game: &crate::game::Game,
) -> Option<SaveLoadEvent> {
    match crate::save_file::GameRuntimeSnapshot::identity_of_live(engine, host, game) {
        Ok(identity) => Some(SaveLoadEvent::SaveWritten { identity }),
        Err(error) => {
            tracing::error!(
                "save succeeded, but its replay identity could not be computed: {error:#}"
            );
            None
        }
    }
}

fn begin_multiplayer_snapshot_transition(
    host: &mut crate::host::Host,
    load: PreparedLoad,
) -> Result<bool, MissionError> {
    let Some(net) = host.transport.net() else {
        return Ok(false);
    };
    if host.transport.local_seat() != robin_engine::player_command::PlayerId::HOST {
        return Err(MissionError::save(
            "only the multiplayer host can load, restart, or quick-load the session",
        ));
    }
    if host.transport.reconnecting() || host.transport.has_snapshot_transition() {
        return Err(MissionError::save(
            "a multiplayer snapshot transition is already in progress",
        ));
    }
    let save = load.save();
    if save.header.multiplayer_diagnostic {
        return Err(MissionError::save(
            "multiplayer diagnostic saves cannot be loaded while connected",
        ));
    }
    save.validate_current_schema().map_err(|error| {
        MissionError::save(format!(
            "multiplayer snapshot is not a current valid save: {error:#}"
        ))
    })?;
    let mission_id = save.header.mission_id;
    let save_bytes = serde_json::to_vec(&save).map_err(|error| {
        MissionError::save(format!("encode multiplayer snapshot transition: {error}"))
    })?;
    // TODO(10/F11): leaf returns String (engine snapshot-transition channel).
    let id = net
        .begin_snapshot_transition(mission_id, save_bytes)
        .map_err(MissionError::save)?;
    host.transport
        .prepare_snapshot_transition(crate::host::PendingSnapshotTransition::new(
            id,
            crate::host::PendingSnapshotTransitionPayload::Save {
                load: crate::host::SnapshotSave::Local(load),
            },
        ));
    tracing::info!(
        ?id,
        mission_id,
        "multiplayer: waiting for every peer to validate the authoritative transition"
    );
    Ok(true)
}

/// Consume only a preflighted load queued by mission construction. Live menu
/// requests continue through the synchronized multiplayer transition path.
pub(crate) async fn apply_bootstrap_save_load(
    host: &mut crate::host::Host,
    game: &mut crate::game::Game,
    callbacks: &mut RustCallbacks,
    engine: &mut engine_api::Engine,
    assets: &engine_api::LevelAssets,
    profiles: &engine_profiles::ProfileManager,
) -> Result<(), MissionError> {
    if !matches!(
        callbacks.pending_request(),
        Some(SaveLoadRequest::ApplyLoad(_))
    ) {
        return Ok(());
    }
    callbacks
        .save_manager
        .finish_background()
        .map_err(|e| MissionError::save(format!("{e:#}")))?;
    let Some(OperationRequest {
        action: SaveLoadRequest::ApplyLoad(load),
    }) = callbacks.pending.take()
    else {
        unreachable!("checked bootstrap load")
    };
    let outcome = executor::execute_bootstrap_load(
        load,
        &mut callbacks.save_manager,
        executor::OperationWorld {
            host,
            game,
            engine,
            assets,
            profiles,
            thumb_ref: None,
        },
    )
    .await;
    if let Some(error) = &outcome.load_error {
        return Err(MissionError::save(error.clone()));
    }
    if outcome.restore().is_none() {
        return Err(MissionError::save(
            "startup save did not restore the prepared mission",
        ));
    }
    assert!(
        callbacks.bootstrap_restore.is_none(),
        "startup load receipt already pending"
    );
    callbacks.bootstrap_restore = Some(outcome);
    tracing::info!("Applied startup save before multiplayer snapshot publication");
    Ok(())
}

pub(crate) async fn perform_pending_save_load(
    host: &mut crate::host::Host,
    game: &mut crate::game::Game,
    callbacks: &mut RustCallbacks,
    engine: &mut engine_api::Engine,
    assets: &engine_api::LevelAssets,
    profiles: &engine_profiles::ProfileManager,
    thumbnail: Option<crate::save_file::Thumbnail>,
) -> OperationOutcome {
    if let Some(outcome) = callbacks.bootstrap_restore.take() {
        return outcome;
    }
    let Some(OperationRequest { action: request }) = callbacks.pending.take() else {
        return OperationOutcome::NOT_PENDING;
    };
    // A load/restart must observe the completed payload and its matching index,
    // never a physical replacement that the owner has not committed yet.
    if let Err(error) = callbacks.save_manager.finish_background() {
        callbacks
            .autosave_notices
            .enqueue_save_failed(format!("{error:#}"));
        return OperationOutcome {
            banner: Some(SaveBannerKind::SaveFailed),
            load_error: (!request.writes_save_payload()).then(|| format!(
                "The saved game could not be loaded because pending save writes failed.\n\n{error:#}"
            )),
            ..OperationOutcome::NO_EVENT
        };
    }
    executor::execute(
        request,
        &mut callbacks.save_manager,
        &mut callbacks.autosave_notices,
        executor::OperationWorld {
            host,
            game,
            engine,
            assets,
            profiles,
            thumb_ref: thumbnail.as_ref(),
        },
    )
    .await
}

// ─── Resource helpers ───────────────────────────────────────────────

/// Upload a 16-bit RGB565 Picture into a new renderer surface.
pub(crate) fn picture_to_surface(
    renderer: &mut Renderer,
    pic: &Picture,
) -> crate::renderer::OwnedSurface {
    renderer
        .upload_rgb565_bytes(pic.width, pic.height, &pic.data)
        .expect("picture_to_surface: decoded picture dimensions must match complete RGB565 payload")
}

// ─── Top-level entry ────────────────────────────────────────────────

/// Detect demo mode at runtime by checking for demo mission files.
/// Returns `(mission_name, proto_name, pc_string, location)` if a demo is detected.
pub(crate) fn detect_demo_mode_with_context(
    application_context: &ApplicationContext,
) -> Option<(&'static str, &'static str, &'static str, MissionLocation)> {
    let files = application_context
        .preparation_files()
        .expect("demo detection requires explicit resource authority");
    let resolve = |path: &str| {
        files
            .try_exists(path)
            .unwrap_or_else(|status| panic!("demo asset lookup failed for {path}: {status}"))
    };
    let shipping_has_level = |mission: &str| {
        application_context
            .shipping()
            .expect("demo detection requires an initialized ApplicationContext")
            .is_some_and(|dd| dd.has_mission(mission))
    };
    if resolve("Data/Levels/Dem_Lei_MP.rhm") || shipping_has_level("Dem_Lei_MP") {
        // Leicester demo — Robin, Little John, Marian, and Tuck.
        Some((
            "Dem_Lei_MP",
            "Leicester",
            "RJMT",
            MissionLocation::Leicester,
        ))
    } else if resolve("Data/Levels/Demo_Lin.rhm") || shipping_has_level("Demo_Lin") {
        // Lincoln demo — R=Robin, S=Stutely, A/B/C=Peasants
        Some(("Demo_Lin", "Lincoln", "RSABC", MissionLocation::Lincoln))
    } else {
        None
    }
}

/// Only called for a detected demo, including packaged demo data.
pub(crate) fn check_demo_mission(
    mission: &str,
    files: &robin_engine::sbfile::SbFileSystem,
) -> Result<(), super::LaunchError> {
    if let Some(level) = robin_engine::level_data::hackable_descriptor_with_files(mission, files)
        .map_err(super::LaunchError::content)?
        && level.requires_full_game
    {
        return Err(super::LaunchError(
            super::error::LaunchErrorKind::RequiresFullGame(
                level.title.unwrap_or_else(|| mission.to_owned()),
            ),
        ));
    }
    Ok(())
}

/// Resolve the loading screen `.pak` file path.
///
/// First probes `Data/Levels/<ambience:%02u>/<proto_level_filename>.pak`,
/// falling back to `Data/Interface/Loading.pak` when the per-ambience file
/// is missing. Returns `None` when neither exists.
///
/// `proto_level_filename` comes from the mission's profile. The caller
/// threads it from `campaign_ref.missions[mission_idx].profile(..)`.
///
/// `ambience` is the raw ambience bitmask (1=Day, 2=Fog, 4=Night) read
/// from the `.rhm` header. The loading screen is shown *before* opening
/// the mission file, so the precise ambience isn't known yet — pass
/// `None` and we probe each candidate (`01`, `02`, `04`) in turn. Only
/// one ambience pak ever ships per mission, so the probe degenerates to
/// the same answer as an exact lookup.
pub(crate) fn resolve_loading_pak(
    application_context: &ApplicationContext,
    proto_level_filename: Option<&str>,
    ambience: Option<u32>,
) -> Option<String> {
    let shipping = application_context
        .shipping()
        .expect("loading pak resolution requires an initialized ApplicationContext");
    let data_asset_exists = |path: &str| {
        if application_context
            .preparation_files()
            .expect("loading pak resolution requires explicit resource authority")
            .try_exists(path)
            .unwrap_or_else(|status| panic!("loading asset lookup failed for {path}: {status}"))
        {
            return true;
        }
        let normalized = path.replace('\\', "/").to_ascii_lowercase();
        let key = normalized.strip_prefix("data/").unwrap_or(&normalized);
        shipping.is_some_and(|dd| dd.localized_pak(key).is_some())
    };

    if let Some(proto) = proto_level_filename {
        // Day=1, Fog=2, Night=4. Probe all three when the caller doesn't
        // have the exact ambience yet; only one mission-specific pak
        // exists per mission, so the result matches an exact lookup
        // either way.
        let single = ambience.map(|a| [a]);
        let candidates: &[u32] = match single.as_ref() {
            Some(arr) => arr,
            None => &[1, 2, 4],
        };
        for &amb in candidates {
            let candidate = format!("Data/Levels/{:02}/{}.pak", amb, proto);
            if data_asset_exists(&candidate) {
                tracing::info!("Loading screen .pak: using mission-specific {candidate}");
                return Some(candidate);
            }
        }
    }
    let default_path = "Data/Interface/Loading.pak";
    if data_asset_exists(default_path) {
        Some(default_path.to_string())
    } else {
        tracing::info!("Loading screen .pak not found at {}", default_path);
        None
    }
}

pub(super) fn force_mission_launch(
    campaign: &mut Campaign,
    profiles: &mut std::sync::Arc<ProfileManager>,
    application_context: &ApplicationContext,
    config: &LaunchConfig,
) -> Result<Option<(usize, MissionLocation)>, super::LaunchError> {
    use super::LaunchError;
    let Some(mission_name) = config.cli.mission.as_deref() else {
        return Ok(None);
    };
    let demo = detect_demo_mode_with_context(application_context);
    if demo.is_some() {
        check_demo_mission(
            mission_name,
            application_context
                .preparation_files()
                .map_err(LaunchError::application)?,
        )?;
    }
    let proto_name = config
        .cli
        .proto
        .clone()
        .or_else(|| {
            profiles
                .missions
                .iter()
                .find(|profile| profile.mission_filename.eq_ignore_ascii_case(mission_name))
                .map(|profile| profile.proto_level_filename.clone())
        })
        .unwrap_or_else(|| mission_name.to_owned());

    tracing::info!("--mission: launching `{mission_name}` with proto-level `{proto_name}`");

    let profiles_mut = std::sync::Arc::make_mut(profiles);
    if config.capture.preserve_forced_mission_campaign {
        let idx = campaign.current_mission_idx.ok_or_else(|| {
            LaunchError::campaign("preserved capture campaign has no current mission")
        })?;
        let profile = campaign.missions[idx].profile(profiles_mut);
        if !profile.mission_filename.eq_ignore_ascii_case(mission_name)
            || !profile
                .proto_level_filename
                .eq_ignore_ascii_case(&proto_name)
        {
            return Err(LaunchError::campaign(format!(
                "preserved capture campaign mission {}/{} disagrees with requested {mission_name}/{proto_name}",
                profile.mission_filename, profile.proto_level_filename
            )));
        }
        return Ok(Some((idx, profile.location)));
    }
    campaign.reset(profiles_mut, application_context.sim_config().difficulty);
    if robin_engine::level_data::hackable_descriptor_with_files(
        mission_name,
        application_context
            .preparation_files()
            .map_err(LaunchError::application)?,
    )
    .map_err(LaunchError::content)?
    .is_some()
    {
        // Hackable JSON levels are not part of the legacy campaign and
        // therefore have no preceding mission from which to inherit a gang.
        campaign.create_gang_from_pcs(
            "R",
            profiles_mut,
            application_context.sim_config().difficulty,
        );
    }
    // A standalone browser mission has no preceding campaign team. Some
    // missions immediately fail when started with only the opening hero.
    let demo_team = demo
        .filter(|(name, _, _, _)| name.eq_ignore_ascii_case(mission_name))
        .map(|(_, _, pcs, _)| pcs);
    let standalone = cfg!(target_arch = "wasm32")
        && (demo_team.is_some()
            || profiles_mut
                .missions
                .iter()
                .any(|profile| profile.mission_filename.eq_ignore_ascii_case(mission_name)));
    if config.capture.map_output.is_some() || standalone {
        // Use the walkthrough's practical campaign teams where it gives one.
        // For optional missions, derive the recruited heroes from prerequisite
        // history and fill the remaining slots with useful Merry Men. This
        // avoids injecting heroes who cannot exist yet while still producing
        // representative maps beyond the Robin-only opening mission.
        // TODO(export-team): accept a campaign save/team preset when callers
        // need an exact player-selected lineup.
        let export_pcs = demo_team
            .map(|pcs| Ok(pcs.to_owned()))
            .unwrap_or_else(|| recommended_export_team(profiles_mut, mission_name))?;
        campaign.create_gang_from_pcs(
            &export_pcs,
            profiles_mut,
            application_context.sim_config().difficulty,
        );
    }
    let idx = campaign
        .force_next_mission_by_name(profiles_mut, mission_name, &proto_name, true)
        .ok_or_else(|| {
            LaunchError::campaign(format!(
                "--mission: failed to force mission `{mission_name}` with proto `{proto_name}`"
            ))
        })?;
    campaign.current_mission_idx = Some(idx);
    let location = campaign.missions[idx].profile(profiles_mut).location;

    Ok(Some((idx, location)))
}

/// Pick a plausible team for a context-free mission-map export.
///
/// Codes follow `Campaign::create_gang_from_pcs`. The fixed entries are the
/// recommendations in Steven W. Carter's retail walkthrough. Optional
/// ambush/tactical missions have no per-map recommendations, so their roster
/// is inferred from completed prerequisite missions instead.
pub(super) fn recommended_export_team(
    profiles: &robin_engine::profiles::ProfileManager,
    mission_filename: &str,
) -> Result<String, super::LaunchError> {
    use super::LaunchError;
    let fixed = match mission_filename.to_ascii_lowercase().as_str() {
        // The original final-outro launcher selects every VIP in the gang.
        // The mission prerequisite graph only describes reachability, not all
        // rescued heroes, so deriving this roster would omit required PCs.
        "sherwoodoutro" => Some("RJTSWM"),
        "h01_lin_vl" | "s01_not_vl" => Some("R"),
        "s02_lei_mp" | "h02_not_ec" | "h03_der_mk" | "s03_fob_mp" | "h04_lei_vl" => Some("RSBC"),
        "h05_lin_ec" => Some("RSWBC"),
        "s04_der_ec" => Some("RJSB"),
        "h07_not_mk" => Some("R"),
        "str02_der_mp" => Some("RJWTB"),
        "s05_yrk_ec" => Some("RJTB"),
        "h09_not_vl" => Some("MJTB"),
        "h10_yor_vl" | "str03_yor_mk" => Some("RJTMB"),
        "h12_not_mp" => Some("RJTMW"),
        _ => None,
    };
    if let Some(team) = fixed {
        return Ok(team.to_owned());
    }

    let target = profiles
        .missions
        .iter()
        .find(|profile| {
            profile
                .mission_filename
                .eq_ignore_ascii_case(mission_filename)
        })
        .ok_or_else(|| {
            LaunchError::campaign(format!(
                "mission-map team: no mission profile found for {mission_filename:?}"
            ))
        })?;

    let mut completed = std::collections::HashSet::new();
    let mut pending = target.missions_required_to_be_done.clone();
    while let Some(id) = pending.pop() {
        if !completed.insert(id) {
            continue;
        }
        let profile = profiles
            .missions
            .iter()
            .find(|profile| profile.id == id)
            .ok_or_else(|| {
                LaunchError::campaign(format!(
                    "mission-map team: prerequisite mission profile id {id} referenced by {:?} was not found",
                    target.mission_filename
                ))
            })?;
        pending.extend(profile.missions_required_to_be_done.iter().copied());
    }

    let recruited = |rescue_filename: &str| {
        profiles.missions.iter().any(|profile| {
            profile
                .mission_filename
                .eq_ignore_ascii_case(rescue_filename)
                && completed.contains(&profile.id)
        })
    };

    // Prefer the guide's generally strongest/useful lineup. MerryManB is the
    // healer and MerryManC the strong body-carrier used in early missions.
    let mut team = String::from("R");
    for (rescue, code) in [
        ("S03_FoB_MP", 'J'),
        ("S04_Der_EC", 'T'),
        ("S05_Yrk_EC", 'M'),
        ("S02_Lei_MP", 'W'),
        ("S01_Not_VL", 'S'),
    ] {
        if recruited(rescue) && team.len() < 4 {
            team.push(code);
        }
    }
    team.push('B');
    if team.len() < 5 {
        team.push('C');
    }
    Ok(team)
}

#[cfg(test)]
mod operation_outcome_tests {
    use super::*;

    #[test]
    fn autosave_notices_preserve_latest_result_and_defer_behind_manual_banners() {
        let mut notices = AutosaveNotices::default();
        notices.enqueue_failed();
        assert_eq!(
            notices.select_banner(Some(SaveBannerKind::Saved)),
            Some(SaveBannerKind::Saved)
        );
        assert_eq!(
            notices.select_banner(None),
            Some(SaveBannerKind::AutosaveFailed)
        );
        assert_eq!(notices.select_banner(None), None);
        notices.enqueue_failed();
        notices.observe([AutosavePollResult::Saved {
            filename: "test".to_owned(),
            reason: AutosaveReason::Periodic,
        }]);
        assert_eq!(notices.select_banner(None), Some(SaveBannerKind::Autosaved));
    }

    #[test]
    fn save_failure_notice_survives_a_simultaneous_success_banner() {
        let mut notices = AutosaveNotices::default();
        notices.enqueue_save_failed("payload publication failed: permission denied".into());
        assert_eq!(
            notices.select_banner(Some(SaveBannerKind::Saved)),
            Some(SaveBannerKind::Saved)
        );
        assert_eq!(
            notices.select_banner(None),
            Some(SaveBannerKind::SaveFailed)
        );
        assert_eq!(notices.select_banner(None), None);
    }

    #[cfg(not(target_arch = "wasm32"))]
    pub(super) fn diagnostic_callback_fixture(
        directory: &std::path::Path,
    ) -> (
        RustCallbacks,
        crate::host::Host,
        engine_api::Engine,
        engine_api::LevelAssets,
        crate::game::Game,
        ProfileManager,
    ) {
        let path = directory.to_str().unwrap().to_owned();
        let mut players = robin_engine::player_profile::PlayerProfileManager::new(path.clone());
        let player = players.create_profile(
            "Diagnostic player".into(),
            robin_engine::player_profile::DifficultyLevel::Medium,
        );
        players.set_active(player);
        let context = ApplicationContext::complete(
            crate::player_profile_store::PlayerProfileStore::for_directory(&path),
            engine_api::GlobalOptions::default(),
            players,
            crate::key_config_store::KeyConfigStore::new(path),
            None,
        )
        .unwrap();
        let mut host =
            crate::host::Host::new(context.clone().try_into().unwrap(), 640.0, 480.0).unwrap();
        let (channels, _incoming, _outgoing, _, _) = crate::multiplayer::NetChannels::new();
        host.transport =
            crate::host::HostTransport::test_session(channels, host.transport.local_seat());
        let callbacks = RustCallbacks::new(context).unwrap();
        let mut profiles = ProfileManager::default();
        profiles.missions.push(engine_profiles::MissionProfile {
            id: 17,
            mission_filename: "Mission_17".into(),
            proto_level_filename: "Map_17".into(),
            mission_name: "Mission 17".into(),
            ..Default::default()
        });
        let mut campaign = Campaign::default();
        campaign.missions.push(robin_engine::mission::Mission {
            profile_idx: Some(0),
            ..Default::default()
        });
        campaign.current_mission_idx = Some(0);
        campaign.snapshot_preselected_with_simulation(7, engine_api::SimConfig::default());
        let mut assets = engine_api::LevelAssets::default();
        let engine = engine_api::Engine::new_for_test(640.0, 480.0, campaign, &mut assets).unwrap();
        let mut game = crate::game::Game::default();
        game.set_mission_assets(
            robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                "Mission_17",
                "Map_17",
                "Map_17",
            )
            .unwrap(),
        )
        .unwrap();
        (callbacks, host, engine, assets, game, profiles)
    }

    #[cfg(not(target_arch = "wasm32"))]
    #[test]
    fn startup_load_restores_before_snapshot_without_live_transition_or_second_apply() {
        let directory = tempfile::tempdir().unwrap();
        let (mut callbacks, mut host, mut engine, assets, mut game, profiles) =
            diagnostic_callback_fixture(directory.path());
        engine.test_set_frame_counter(123);
        let handle = callbacks
            .save_manager
            .create_draft("Resume".into(), 17)
            .unwrap();
        let index = callbacks.save_manager.resolve_handle(&handle).unwrap();
        callbacks
            .save_manager
            .write_save_from_engine(&mut host, &game, index, &engine, 17, Some(&profiles), None)
            .unwrap();
        let load = PreparedLoad::preflight(&callbacks.save_manager, Some(handle))
            .unwrap()
            .unwrap();
        engine.test_set_frame_counter(0);
        callbacks.queue_operation(SaveLoadRequest::ApplyLoad(load));
        pollster::block_on(apply_bootstrap_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
        ))
        .unwrap();
        assert_eq!(engine.frame_counter(), 123);
        assert!(!host.transport.has_snapshot_transition());
        assert!(callbacks.pending_request().is_none());
        assert!(matches!(
            callbacks.take_bootstrap_replay_event(),
            Some(SaveLoadEvent::LoadApplied { .. })
        ));
        assert!(callbacks.take_bootstrap_replay_event().is_none());
        let (net, _incoming, outgoing, _, cached) = robin_engine::multiplayer::NetChannels::new();
        // Timeline identity is independent of the engine's tick counter.
        net.publish_startup_snapshot(133, &engine).unwrap();
        assert_eq!(net.current_frame(), 133);
        assert_eq!(cached.lock().unwrap().as_ref().unwrap().0, 133);
        assert!(matches!(
            outgoing.try_recv().unwrap(),
            robin_engine::multiplayer::NetOutbound::InitialSnapshot { frame: 133, .. }
        ));
        assert!(matches!(
            outgoing.try_recv().unwrap(),
            robin_engine::multiplayer::NetOutbound::ReadyToSim { frame: 133 }
        ));
        // The first frame consumes UI evidence, not another restore or rebase.
        engine.test_set_frame_counter(124);
        let outcome = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        assert!(outcome.restore().is_some());
        assert!(outcome.event.is_none());
        assert_eq!(engine.frame_counter(), 124);
        let next = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        assert!(!next.processed());
        assert!(!host.transport.has_snapshot_transition());
    }

    #[cfg(not(target_arch = "wasm32"))]
    #[test]
    fn retirement_drains_autosave_after_manual_failure_and_barrier_consumes_request_once() {
        let directory = tempfile::tempdir().unwrap();
        let (mut callbacks, mut host, mut engine, assets, mut game, profiles) =
            diagnostic_callback_fixture(directory.path());
        host.transport.test_drop_channels();
        let reason = callbacks
            .plan_autosave(true, true, 17, 0, false, false)
            .unwrap();
        callbacks
            .enqueue_autosave(
                crate::autosave::AutosaveRequest {
                    host: &host,
                    game: &game,
                    engine: &engine,
                    mission_id: 17,
                    profiles: &profiles,
                },
                None,
                reason,
            )
            .unwrap();
        let root = std::path::Path::new(callbacks.save_manager.save_directory()).to_path_buf();
        std::fs::create_dir_all(root.join("Continue.json")).unwrap();
        callbacks
            .save_manager
            .write_continue_save_background(&mut host, &game, &engine, 17, Some(&profiles), None)
            .unwrap();

        let error = callbacks.finish_save_operations().unwrap_err().to_string();
        assert!(!error.is_empty());
        // Autosave publication is independently durable even if integration
        // into the failed manual owner reports another retirement error.
        let manifest: crate::autosave::AutosaveManifest =
            serde_json::from_slice(&std::fs::read(root.join("autosaves.json")).unwrap()).unwrap();
        assert_eq!(manifest.saves.len(), 1);
        assert!(
            crate::autosave::payload_exists(root.to_str().unwrap(), &manifest.saves[0].filename)
                .unwrap()
        );
        assert!(
            callbacks
                .autosave
                .shutdown_and_poll(&mut callbacks.save_manager)
                .is_empty()
        );

        let frame = engine.frame_counter();
        callbacks.queue_operation(SaveLoadRequest::LoadRestart);
        let rejected = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        assert!(rejected.processed());
        assert_eq!(rejected.banner, Some(SaveBannerKind::SaveFailed));
        assert!(
            rejected.event.is_none()
                && rejected.restore().is_none()
                && rejected.transition().is_none()
        );
        assert!(!rejected.restart_requested() && !rejected.reset_input());
        assert_eq!(engine.frame_counter(), frame);
        assert!(callbacks.pending_request().is_none());
        let idle = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        assert!(!idle.processed());
        assert!(idle.banner.is_none());
    }

    #[cfg(not(target_arch = "wasm32"))]
    #[test]
    fn multiplayer_diagnostic_callbacks_publish_new_drafts_without_special_slot_aliases() {
        for request in [
            SaveLoadRequest::Save {
                slot: None,
                mission_id: 17,
            },
            SaveLoadRequest::QuickSave { mission_id: 17 },
        ] {
            let directory = tempfile::tempdir().unwrap();
            let (mut callbacks, mut host, mut engine, assets, mut game, profiles) =
                diagnostic_callback_fixture(directory.path());
            callbacks.queue_operation(request);
            let outcome = pollster::block_on(perform_pending_save_load(
                &mut host,
                &mut game,
                &mut callbacks,
                &mut engine,
                &assets,
                &profiles,
                None,
            ));
            assert!(outcome.processed());
            assert_eq!(outcome.banner, Some(SaveBannerKind::Saved));
            assert!(outcome.event.is_none());
            assert!(callbacks.pending_request().is_none());
            assert_eq!(callbacks.save_manager.count(), 1);
            let handle = callbacks.save_manager.slot_handle(0).unwrap();
            assert_eq!(callbacks.save_manager.resolve_handle(&handle).unwrap(), 0);
            let slot = callbacks.save_manager.get(0).unwrap();
            assert!(slot.multiplayer_diagnostic);
            assert!(!slot.is_special());
            let reopened =
                SaveGameManager::load_index(callbacks.save_manager.save_directory()).unwrap();
            assert_eq!(reopened.count(), 1);
            assert!(reopened.get(0).unwrap().multiplayer_diagnostic);
            let (_, save) = reopened.preflight_load(Some(0)).unwrap().unwrap();
            assert!(save.header.multiplayer_diagnostic);
        }
    }

    #[cfg(not(target_arch = "wasm32"))]
    #[test]
    fn multiplayer_diagnostic_callbacks_report_rejected_draft_allocation() {
        for request in [
            SaveLoadRequest::Save {
                slot: None,
                mission_id: 17,
            },
            SaveLoadRequest::QuickSave { mission_id: 17 },
        ] {
            let directory = tempfile::tempdir().unwrap();
            let (mut callbacks, mut host, mut engine, assets, mut game, profiles) =
                diagnostic_callback_fixture(directory.path());
            let root = std::path::Path::new(callbacks.save_manager.save_directory());
            std::fs::create_dir_all(root).unwrap();
            let receipt = root.join("owned-save-recovery.json");
            let retained = b"pending recovery must not be replaced by a diagnostic";
            std::fs::write(&receipt, retained).unwrap();
            // Prove this reaches the allocation guard, not the earlier
            // outstanding-write failure branch in perform_pending_save_load.
            callbacks.save_manager.finish_background().unwrap();
            callbacks.queue_operation(request);
            let outcome = pollster::block_on(perform_pending_save_load(
                &mut host,
                &mut game,
                &mut callbacks,
                &mut engine,
                &assets,
                &profiles,
                None,
            ));
            assert!(outcome.processed());
            assert_eq!(outcome.banner, Some(SaveBannerKind::SaveFailed));
            assert!(outcome.event.is_none());
            assert!(callbacks.pending_request().is_none());
            assert_eq!(callbacks.save_manager.count(), 0);
            assert_eq!(std::fs::read(&receipt).unwrap(), retained);
            assert!(!receipt.with_file_name("saves.json").exists());
            assert!(!receipt.with_file_name("Savegame_000.json").exists());
        }
    }

    #[cfg(not(target_arch = "wasm32"))]
    #[test]
    fn failed_load_returns_visible_diagnostic_without_changing_the_mission() {
        let directory = tempfile::tempdir().unwrap();
        let (mut callbacks, mut host, mut engine, assets, mut game, profiles) =
            diagnostic_callback_fixture(directory.path());
        host.transport.test_drop_channels();
        let slot = callbacks
            .save_manager
            .create_draft("Broken save".into(), 17)
            .unwrap();
        let index = callbacks.save_manager.resolve_handle(&slot).unwrap();
        std::fs::create_dir_all(
            std::path::Path::new(&callbacks.save_manager.save_path(index))
                .parent()
                .unwrap(),
        )
        .unwrap();
        callbacks
            .save_manager
            .write_save_from_engine(&mut host, &game, index, &engine, 17, Some(&profiles), None)
            .unwrap();
        std::fs::write(
            callbacks.save_manager.save_path(index),
            r#"{"header":{"version":1}}"#,
        )
        .unwrap();
        let before = robin_engine::replay::state_hash(&engine);
        callbacks.queue_operation(SaveLoadRequest::Load {
            slot: Some(slot),
            mission_id: 17,
        });
        let outcome = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        let error = outcome
            .load_error
            .as_ref()
            .expect("failed loads must reach the error dialog");
        assert!(error.contains("could not be loaded"));
        assert!(error.contains("unsupported save file version"));
        assert!(outcome.event.is_none());
        assert!(outcome.restore().is_none());
        assert_eq!(robin_engine::replay::state_hash(&engine), before);
    }

    #[test]
    fn failed_restart_is_an_explicit_one_frame_outcome_and_latest_request_wins() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().to_str().unwrap().to_owned();
        let mut profiles = robin_engine::player_profile::PlayerProfileManager::new(path.clone());
        let index = profiles.create_profile(
            "Test".to_owned(),
            robin_engine::player_profile::DifficultyLevel::Medium,
        );
        profiles.set_active(index);
        let context = ApplicationContext::complete(
            crate::player_profile_store::PlayerProfileStore::for_directory(&path),
            engine_api::GlobalOptions::default(),
            profiles,
            crate::key_config_store::KeyConfigStore::new(path),
            None,
        )
        .unwrap();
        let mut host =
            crate::host::Host::new(context.clone().try_into().unwrap(), 640.0, 480.0).unwrap();
        let mut callbacks = RustCallbacks::new(context).unwrap();
        let (mut engine, assets) = robin_engine::test_support::fresh_engine_sized(640.0, 480.0);
        let mut game = crate::game::Game::default();
        let profiles = ProfileManager::default();
        callbacks.queue_operation(SaveLoadRequest::QuickLoad { use_backup: false });
        callbacks.queue_operation(SaveLoadRequest::LoadRestart);
        assert!(matches!(
            callbacks.pending_request(),
            Some(SaveLoadRequest::LoadRestart)
        ));
        let outcome = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        assert!(outcome.processed());
        assert!(outcome.restart_requested());
        assert!(outcome.restore().is_none());
        assert!(outcome.event.is_none());
        assert!(!outcome.reset_input());
        assert!(callbacks.pending.is_none());
        let next = pollster::block_on(perform_pending_save_load(
            &mut host,
            &mut game,
            &mut callbacks,
            &mut engine,
            &assets,
            &profiles,
            None,
        ));
        assert!(!next.processed());
        assert!(!next.restart_requested());
        assert!(next.restore().is_none());
    }
}

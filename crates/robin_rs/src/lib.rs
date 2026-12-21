//! robin_rs — the Rust portion of the Robin Hood: The Legend of Sherwood
//! Rust port.
//!
//! Each subsystem lives in its own module.

#![recursion_limit = "256"]
#![deny(unsafe_op_in_unsafe_fn)]
#![cfg_attr(not(test), deny(clippy::print_stdout, clippy::print_stderr))]
// Rollback multiplayer requires every gameplay RNG pull to use the explicit
// context derived from `EngineInner::control.rng` via `robin_engine::sim_rng`.
// See `clippy.toml` for the banned function list. Individual escape hatches
// (UI, audio jitter, tests) must carry an
// `#[allow(clippy::disallowed_methods)]` with a comment.
#![warn(clippy::disallowed_methods)]

use std::sync::Once;
#[cfg(not(target_arch = "wasm32"))]
use std::sync::{Mutex, OnceLock};

#[cfg(all(
    feature = "auto-update",
    any(target_os = "windows", target_os = "linux", target_os = "macos")
))]
pub mod auto_update;
pub mod gameplay_settings;
#[cfg(not(target_arch = "wasm32"))]
pub(crate) mod third_person;
pub(crate) use leaderboard::signing as leaderboard_signing;
#[cfg(not(target_arch = "wasm32"))]
pub mod bug_report;
#[cfg(not(target_arch = "wasm32"))]
pub mod crash_reporter;
#[cfg(not(target_arch = "wasm32"))]
pub mod diagnostic_context;
pub mod localization;
#[cfg(not(target_arch = "wasm32"))]
pub mod native_game_identity;
pub mod native_presentation;
pub mod replay_upgrade;
pub mod runtime_contract;
pub(crate) mod touch_input;
pub mod version;

static TRACING_INIT: Once = Once::new();
#[cfg(not(target_arch = "wasm32"))]
static REPLAY_LOG_FILE: OnceLock<Mutex<Option<std::fs::File>>> = OnceLock::new();

/// Initialize the tracing subscriber for library use.
/// Safe to call multiple times — only the first call takes effect.
/// On wasm the bin entry installs `tracing-wasm` *before* the bundle
/// fetch + `wasm_boot`, so this becomes a no-op (any `init` here would
/// panic with `SetGlobalDefaultError`).
pub fn init_tracing() {
    TRACING_INIT.call_once(|| {
        #[cfg(not(target_arch = "wasm32"))]
        {
            use std::io::IsTerminal;
            use tracing_subscriber::prelude::*;

            let ansi = std::io::stderr().is_terminal();
            let stderr_layer = tracing_subscriber::fmt::layer()
                .with_ansi(ansi)
                .with_writer(std::io::stderr)
                .with_filter(build_env_filter());
            let replay_file_layer = tracing_subscriber::fmt::layer()
                .with_ansi(false)
                .with_writer(ReplayLogMakeWriter)
                .with_filter(replay_log_filter());
            tracing_subscriber::registry()
                .with(stderr_layer)
                .with(replay_file_layer)
                .init();
        }
    });
}

/// Keep dependency debug dumps off the synchronous diagnostic/file writer.
/// Game events and frame timings remain available even when stderr is quiet.
#[cfg(not(target_arch = "wasm32"))]
fn replay_log_filter() -> tracing_subscriber::filter::Targets {
    use tracing_subscriber::filter::{LevelFilter, Targets};
    Targets::new()
        .with_default(LevelFilter::WARN)
        .with_target("robin", LevelFilter::DEBUG)
        .with_target("fps", LevelFilter::DEBUG)
}

/// Start writing game DEBUG events, frame timings and dependency warnings to `path`.
///
/// The tracing subscriber is installed during early process startup,
/// before the replay filename is known, so this swaps the destination
/// used by the always-installed replay log layer.
#[cfg(not(target_arch = "wasm32"))]
pub fn set_replay_log_file(path: impl AsRef<std::path::Path>) -> std::io::Result<()> {
    let file = std::fs::OpenOptions::new()
        .create(true)
        .truncate(true)
        .write(true)
        .open(path.as_ref())?;
    *REPLAY_LOG_FILE
        .get_or_init(|| Mutex::new(None))
        .lock()
        .expect("replay log file mutex poisoned") = Some(file);
    tracing::info!("Replay debug log → {}", path.as_ref().display());
    Ok(())
}

#[cfg(not(target_arch = "wasm32"))]
struct ReplayLogMakeWriter;

#[cfg(not(target_arch = "wasm32"))]
struct ReplayLogWriter;

#[cfg(not(target_arch = "wasm32"))]
impl<'a> tracing_subscriber::fmt::MakeWriter<'a> for ReplayLogMakeWriter {
    type Writer = ReplayLogWriter;

    fn make_writer(&'a self) -> Self::Writer {
        ReplayLogWriter
    }
}

#[cfg(not(target_arch = "wasm32"))]
impl std::io::Write for ReplayLogWriter {
    fn write(&mut self, buf: &[u8]) -> std::io::Result<usize> {
        crate::bug_report::record_log(buf);
        if let Some(file) = REPLAY_LOG_FILE
            .get_or_init(|| Mutex::new(None))
            .lock()
            .expect("replay log file mutex poisoned")
            .as_mut()
        {
            file.write_all(buf)?;
        }
        Ok(buf.len())
    }

    fn flush(&mut self) -> std::io::Result<()> {
        if let Some(file) = REPLAY_LOG_FILE
            .get_or_init(|| Mutex::new(None))
            .lock()
            .expect("replay log file mutex poisoned")
            .as_mut()
        {
            file.flush()?;
        }
        Ok(())
    }
}

/// Build the `EnvFilter` honoring `RUST_LOG`, but ensure WARN-level
/// events still surface when the user scoped `RUST_LOG` to specific
/// targets (e.g. `RUST_LOG=robin_engine=info,robin_rs=info`).  Without
/// this floor, the `robin` binary's own `tracing::error!` calls — and
/// anything else outside the listed targets — would be silenced.
#[cfg(not(target_arch = "wasm32"))]
fn build_env_filter() -> tracing_subscriber::EnvFilter {
    use tracing_subscriber::EnvFilter;
    match std::env::var("RUST_LOG") {
        Ok(s) if !s.is_empty() => {
            let composed = compose_env_filter(&s);
            EnvFilter::try_new(&composed).unwrap_or_else(|_| EnvFilter::new("info"))
        }
        _ => EnvFilter::new("info"),
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn compose_env_filter(s: &str) -> String {
    // A bare global directive such as `RUST_LOG=debug` should mean
    // "debug the game" during normal development, not "enable
    // chatty debug tracing from wgpu/naga/symphonia/etc.".  Keep
    // dependency targets at WARN unless the user explicitly names
    // them in RUST_LOG.
    let trimmed = s.trim();
    if matches!(trimmed, "trace" | "debug") {
        return format!(
            "warn,robin_rs={trimmed},robin_engine={trimmed},robin_assets={trimmed},robin_util={trimmed}"
        );
    }

    // A "global" directive is one without a `target=` prefix; it
    // sets the default level for unlisted targets.  If the user
    // already provided one (e.g. `RUST_LOG=info,robin_engine=trace`),
    // respect it.  Otherwise prepend `warn,` so warnings and errors
    // from every target still show.
    let has_global = s
        .split(',')
        .any(|d| !d.trim().is_empty() && !d.contains('='));
    if has_global {
        s.to_owned()
    } else {
        format!("warn,{s}")
    }
}

// ──────────────────────────────────────────────────────────────────
// Host-local modules (files in robin_rs/src/)
// ──────────────────────────────────────────────────────────────────
pub mod achievement_hud;
#[cfg(target_os = "android")]
pub mod android;
pub mod app_effect;
pub mod application;
pub mod autosave;
pub mod bg_cache;
pub mod blit_to_map;
#[cfg(target_arch = "wasm32")]
pub mod browser_image_decode;
pub mod campaign_map;
pub mod campaign_progress;
pub mod console_overlay;
pub mod core_overlay;
pub mod corner_hud;
pub mod cursor;
#[cfg(any(target_os = "windows", target_os = "linux", target_os = "macos"))]
pub mod datadir_locator;
pub mod distributed_mod;
pub mod map_appearance;
pub use distributed_mod::admission::workflow as distributed_mod_admission_common;
pub use distributed_mod::{
    admission as distributed_mod_admission, cache as distributed_mod_cache,
    policy as distributed_mod_policy,
};
pub mod draw_manager;
pub mod font;
pub mod frontend_diagnostics;
pub mod frontend_input;
pub mod frontend_preview;
pub mod frontend_targeting;
pub mod game;
pub mod game_input;
pub mod game_render;
pub mod game_session;
pub mod gamepad;
pub mod gpu_upscale;
pub mod hardware;
pub mod host;
pub mod host_mouse;
pub mod http_server;
pub mod hud_sprite;
pub mod hud_text;
#[cfg(target_arch = "wasm32")]
pub mod indexed_db_executor;
pub mod level_loading_host;
pub mod mission_asset_launch;
pub mod mission_asset_restore;
pub mod mission_descriptors;
pub mod mission_replays;
pub mod profile_domain;
pub mod session_achievement;
pub mod shader_preset;
pub mod shipping_mission;
pub mod split_screen;
pub mod touch_plan_hud;
/// Host-side runtime state used by the game loop and developer tooling.
///
/// Engine and asset types are intentionally not re-exported from this crate;
/// consumers should import them from `robin_engine` and `robin_assets`.
pub use host::Host;
pub mod audio_backend;
#[cfg(any(test, all(target_arch = "wasm32", feature = "audio")))]
pub mod audio_bundle_cache;
pub(crate) mod blob_store;
#[cfg(feature = "audio")]
pub(crate) mod byte_budget_lru;
pub mod cache_maintenance;
pub mod combat_gesture_overlay;
pub mod desktop_persistence;
pub mod gfx_types;
pub mod ingame_menu;
pub mod input;
pub mod input_translator;
pub mod key_config;
pub mod key_config_store;
pub(crate) mod leaderboard;
pub mod leaderboard_registration;
pub(crate) use leaderboard::http as leaderboard_http;
pub(crate) use leaderboard::mission_end as leaderboard_mission_end;
pub(crate) use leaderboard::preferences as leaderboard_preferences;
pub(crate) use leaderboard::receipt_watcher as leaderboard_receipt_watcher;
pub(crate) use leaderboard::service as leaderboard_service;
pub mod loading_dissolve_gpu;
pub mod loading_screen;
pub mod lua_session;
pub mod main_entry;
pub mod main_menu;
pub mod markers;
pub mod menu;
pub mod mission_render_resources;
pub mod mod_pack;
pub mod mouse_trail;
pub mod mouse_way;
pub mod multiplayer;
pub mod native_font;
pub mod options_model;
pub mod pc_info_overlay;
pub mod player_profile_store;
pub mod presentation;
pub mod presentation_timing;
pub mod process_asset_cache;
pub mod renderer;
pub mod replay_archive;
pub mod replay_format;
pub mod replay_recording;
pub mod replay_seek;
pub mod replay_service;
pub mod rewind;
pub mod rollback_checker;
pub mod save_file;
pub mod save_recovery;
pub mod savegame;
pub mod scroll_view;
pub mod shadow_polygon;
pub mod sherwood_hud;
pub mod sim_timeline;
pub mod sound;
pub mod spellforge_trust;
pub mod stature_hud;
pub mod titbit_renderer;
pub mod ui;
pub mod ui_panel;
pub mod ui_screens;
pub mod video_player;
#[cfg(all(feature = "audio", target_arch = "wasm32"))]
mod web_audio_backend;
#[cfg(any(test, all(feature = "audio", target_arch = "wasm32")))]
pub mod web_audio_state;
pub mod widget;
pub mod window;
pub mod zoom_hud;

#[cfg(all(test, not(target_arch = "wasm32")))]
mod tests {
    use super::compose_env_filter;

    #[test]
    fn replay_logging_keeps_game_diagnostics_without_dependency_debug_dumps() {
        use tracing_subscriber::prelude::*;
        let subscriber = tracing_subscriber::registry().with(super::replay_log_filter());
        tracing::subscriber::with_default(subscriber, || {
            assert!(tracing::enabled!(target: "robin_engine::movement", tracing::Level::DEBUG));
            assert!(tracing::enabled!(target: "robin_rs::game_session", tracing::Level::INFO));
            assert!(tracing::enabled!(target: "fps", tracing::Level::DEBUG));
            assert!(!tracing::enabled!(target: "geo::algorithm::relate", tracing::Level::DEBUG));
            assert!(!tracing::enabled!(target: "naga::front", tracing::Level::DEBUG));
            assert!(!tracing::enabled!(target: "iroh::socket", tracing::Level::DEBUG));
            assert!(tracing::enabled!(target: "iroh::socket", tracing::Level::WARN));
            assert!(tracing::enabled!(target: "geo::algorithm::relate", tracing::Level::ERROR));
        });
    }

    #[test]
    fn bare_debug_filters_to_game_crates() {
        assert_eq!(
            compose_env_filter("debug"),
            "warn,robin_rs=debug,robin_engine=debug,robin_assets=debug,robin_util=debug"
        );
    }

    #[test]
    fn scoped_filter_keeps_warning_floor() {
        assert_eq!(
            compose_env_filter("engine_api::movement=debug"),
            "warn,engine_api::movement=debug"
        );
    }

    #[test]
    fn explicit_global_filter_is_respected() {
        assert_eq!(
            compose_env_filter("info,robin_engine=trace"),
            "info,robin_engine=trace"
        );
    }
}

#[cfg(target_os = "linux")]
pub mod vulkan_presentation;

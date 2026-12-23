//! Main game binary for the Rust port of Robin Hood — The Legend of Sherwood.
#![deny(clippy::print_stdout, clippy::print_stderr)]
// GUI subsystem so Windows/Wine doesn't pop up a console window for the game.
#![cfg_attr(windows, windows_subsystem = "windows")]

#[cfg(target_arch = "wasm32")]
use anyhow::Context as _;
#[cfg(target_arch = "wasm32")]
use robin_assets::shipping_datadir as assets_shipping_datadir;

#[cfg(not(target_arch = "wasm32"))]
fn main() {
    // This branch must precede updater activation, tracing, CLI parsing and
    // all game initialization. It never installs a recursive panic reporter.
    if robin_rs::crash_reporter::run_if_requested() {
        return;
    }
    // The GUI subsystem detaches us from any console; re-attach to the
    // parent's so stdout/stderr reach the terminal when launched from one.
    #[cfg(windows)]
    unsafe {
        use windows_sys::Win32::System::Console::{ATTACH_PARENT_PROCESS, AttachConsole};
        AttachConsole(ATTACH_PARENT_PROCESS);
    }
    // Velopack may consume installer/update activation arguments and exit or
    // restart the process, so its startup hook must run before all game setup.
    #[cfg(all(
        feature = "auto-update",
        any(target_os = "windows", target_os = "linux", target_os = "macos")
    ))]
    velopack::VelopackApp::build().run();

    install_crash_diagnostics();
    robin_rs::init_tracing();
    let args = robin_rs::main_entry::parse_cli();
    robin_rs::diagnostic_context::initialize(&args);
    // Keep the helper's stdin open for the entire process lifetime. Abrupt
    // termination closes it in the OS, without relying on Rust destructors.
    let _reporter = if args.upgrade_replay.is_none() && args.replay_hash_output.is_none() {
        match robin_rs::crash_reporter::start() {
            Ok(child) => Some(child),
            Err(error) => {
                tracing::warn!("Cannot start crash reporter; using in-process upload: {error:#}");
                robin_rs::bug_report::submit_pending();
                None
            }
        }
    } else {
        None
    };
    #[cfg(all(
        feature = "auto-update",
        any(target_os = "windows", target_os = "linux", target_os = "macos")
    ))]
    let updater = if args.headless || args.upgrade_replay.is_some() {
        None
    } else {
        robin_rs::auto_update::start_github_auto_update()
    };
    let exit = run_native(args);
    #[cfg(all(
        feature = "auto-update",
        any(target_os = "windows", target_os = "linux", target_os = "macos")
    ))]
    robin_rs::auto_update::apply_downloaded_update(updater);
    std::process::exit(exit);
}

/// Native entry: parse CLI, init data, then bring up winit + wgpu and
/// run the async game on a dedicated thread (driven by `pollster`).
#[cfg(not(target_arch = "wasm32"))]
fn run_native(args: robin_rs::main_entry::CliArgs) -> i32 {
    if let Some(source) = args.upgrade_replay.as_deref() {
        let upgrade = || -> anyhow::Result<_> {
            robin_rs::replay_upgrade::upgrade_replay(
                source,
                args.upgraded_replay
                    .as_deref()
                    .expect("CLI requires upgrade output"),
                &robin_rs::replay_upgrade::UpgradeOptions {
                    executable: std::env::current_exe()?,
                    timeout_seconds: 900,
                },
            )
        };
        return match upgrade() {
            Ok(report) => {
                tracing::info!(?report, "Replay upgrade verified and published");
                0
            }
            Err(error) => {
                tracing::error!("Replay upgrade failed: {error:#}");
                1
            }
        };
    }
    let args = robin_rs::main_entry::LaunchConfig::from(args);
    robin_rs::diagnostic_context::set_stage(
        robin_rs::diagnostic_context::Stage::DataInitialization,
    );
    let (campaign, profiles, shipping) = match robin_rs::main_entry::rust_init() {
        Ok(c) => {
            tracing::info!("Rust initialization complete.");
            c
        }
        Err(robin_rs::main_entry::InitError::DataDirectoryCancelled) => {
            tracing::info!("Game data selection cancelled; exiting.");
            return 0;
        }
        Err(e @ robin_rs::main_entry::InitError::DataDirectoryIncomplete { .. }) => {
            tracing::error!("{e}");
            return 2;
        }
        Err(e) => {
            tracing::error!("{}", e);
            robin_rs::bug_report::capture_failure(
                robin_run_protocol::diagnostics::DiagnosticKindV1::FatalError,
                &format!("{e:#}"),
                None,
            );
            return 1;
        }
    };

    if args.cli.headless {
        robin_rs::diagnostic_context::set_stage(
            robin_rs::diagnostic_context::Stage::GameInitialization,
        );
        // Match the windowed game thread's stack, including direct native
        // snapshot encoding in unoptimized builds.
        return std::thread::Builder::new()
            .name("robin-headless".into())
            .stack_size(32 * 1024 * 1024)
            .spawn(move || {
                match pollster::block_on(robin_rs::main_entry::run_rust_game_headless(
                    campaign, profiles, shipping, &args,
                )) {
                    Ok(code) => code,
                    Err(e) if e.is_launch_choice_error() => {
                        tracing::error!("{e}");
                        2
                    }
                    Err(e) => {
                        tracing::error!("Headless game loop failed: {e}");
                        robin_rs::bug_report::capture_failure(
                            robin_run_protocol::diagnostics::DiagnosticKindV1::FatalError,
                            &format!("{e:#}"),
                            None,
                        );
                        1
                    }
                }
            })
            .expect("spawn headless game thread")
            .join()
            .unwrap_or_else(|panic| std::panic::resume_unwind(panic));
    }

    robin_rs::diagnostic_context::set_stage(
        robin_rs::diagnostic_context::Stage::WindowInitialization,
    );
    match robin_rs::window::run_with_game(
        "Robin Hood — Legend of Sherwood",
        1024,
        768,
        move |mut window| async move {
            robin_rs::diagnostic_context::set_stage(
                robin_rs::diagnostic_context::Stage::GameInitialization,
            );
            match robin_rs::main_entry::run_rust_game(
                &mut window,
                campaign,
                profiles.clone(),
                shipping,
                &args,
            )
            .await
            {
                Ok(code) => code,
                Err(e) if e.is_launch_choice_error() => {
                    tracing::error!("{e}");
                    2
                }
                Err(e) => {
                    tracing::error!("Game loop failed: {e}");
                    robin_rs::bug_report::capture_failure(
                        robin_run_protocol::diagnostics::DiagnosticKindV1::FatalError,
                        &format!("{e:#}"),
                        None,
                    );
                    1
                }
            }
        },
    ) {
        Ok(code) => code,
        Err(e) => {
            tracing::error!("Window/event-loop init failed: {e}");
            robin_rs::bug_report::capture_failure(
                robin_run_protocol::diagnostics::DiagnosticKindV1::FatalError,
                &format!("{e:#}"),
                None,
            );
            1
        }
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn install_crash_diagnostics() {
    if std::env::var_os("RUST_BACKTRACE").is_none() {
        // SAFETY: single-threaded before main; no other thread is
        // reading the environment yet.
        unsafe { std::env::set_var("RUST_BACKTRACE", "1") };
    }
    let default_hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        robin_rs::bug_report::capture_failure(
            robin_run_protocol::diagnostics::DiagnosticKindV1::Panic,
            &info.to_string(),
            Some(std::backtrace::Backtrace::force_capture().to_string()),
        );
        default_hook(info);
    }));

    #[cfg(unix)]
    unsafe {
        for sig in [libc::SIGSEGV, libc::SIGABRT, libc::SIGILL, libc::SIGBUS] {
            libc::signal(sig, crash_handler as *const () as libc::sighandler_t);
        }
    }
}

#[cfg(all(not(target_arch = "wasm32"), unix))]
extern "C" fn crash_handler(sig: std::ffi::c_int) {
    let msg: &[u8] = match sig {
        libc::SIGSEGV => b"\n[robin] fatal: SIGSEGV (segfault)\n",
        libc::SIGABRT => b"\n[robin] fatal: SIGABRT (abort -- usually assertion / panic)\n",
        libc::SIGILL => b"\n[robin] fatal: SIGILL (illegal instruction)\n",
        libc::SIGBUS => b"\n[robin] fatal: SIGBUS (bad memory access)\n",
        _ => b"\n[robin] fatal: unknown signal\n",
    };
    unsafe {
        libc::write(libc::STDERR_FILENO, msg.as_ptr().cast(), msg.len());
        libc::signal(sig, libc::SIG_DFL);
        libc::raise(sig);
    }
}

// ---------------------------------------------------------------------
// Wasm entry — wasm-bindgen-driven.  Module instantiation calls
// `wasm_start`, which installs the panic hook + tracing-wasm subscriber
// and spawn_locals the actual `wasm_main` future.  `main()` is kept as
// a no-op stub so cargo's `wasm32-unknown-unknown` bin link succeeds.
// ---------------------------------------------------------------------

#[cfg(target_arch = "wasm32")]
fn main() {}

/// Wasm boot — installed at module-instantiation time by wasm-bindgen.
/// Just sets up panic + tracing.  The JS host calls [`wasm_boot`]
/// after fetching the datadir bundle.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen(start)]
pub fn wasm_start() {
    // Worker-pool builds re-instantiate this module inside each Web Worker
    // against the shared memory, which reruns the start export. Process-wide
    // state (panic hook, global tracing subscriber) must only be installed by
    // the first (main-thread) instantiation — tracing's global-default set
    // would panic on the second call.
    #[cfg(feature = "wasm-threads")]
    {
        use std::sync::atomic::{AtomicBool, Ordering};
        static STARTED: AtomicBool = AtomicBool::new(false);
        if STARTED.swap(true, Ordering::SeqCst) {
            return;
        }
    }
    console_error_panic_hook::set_once();
    let (max_level, invalid_level) = wasm_log_level_from_query();
    let mut tracing_config = tracing_wasm::WASMLayerConfigBuilder::new();
    tracing_config
        .set_max_level(max_level)
        .set_report_logs_in_timings(false);
    tracing_wasm::set_as_global_default_with_config(tracing_config.build());
    if let Some(value) = invalid_level {
        tracing::warn!("invalid wasm-log query value {value:?}; using info");
    }
    tracing::info!("wasm module instantiated; awaiting boot()");
}

#[cfg(target_arch = "wasm32")]
fn wasm_log_level_from_query() -> (tracing::Level, Option<String>) {
    let Some(params) = web_sys::window()
        .and_then(|window| window.location().search().ok())
        .and_then(|search| web_sys::UrlSearchParams::new_with_str(&search).ok())
    else {
        return (tracing::Level::INFO, None);
    };

    let Some(value) = params.get("wasm-log").or_else(|| params.get("wasm_log")) else {
        return (tracing::Level::INFO, None);
    };

    match value.to_ascii_lowercase().as_str() {
        "error" => (tracing::Level::ERROR, None),
        "warn" | "warning" => (tracing::Level::WARN, None),
        "info" => (tracing::Level::INFO, None),
        "debug" => (tracing::Level::DEBUG, None),
        "trace" => (tracing::Level::TRACE, None),
        _ => (tracing::Level::INFO, Some(value)),
    }
}

/// JS entry point. Hand in the contents of `Data/datadir.bin` (the
/// bitcode-serialised + zstd-compressed boot manifest the converter emits)
/// and its containing URL. Rust decodes it, installs its boot assets, then
/// runs the game under winit's web backend.  Returns immediately on
/// success; the game itself is driven by `requestAnimationFrame`.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_boot(datadir_bin: &[u8], data_base_url: String) -> Result<(), wasm_bindgen::JsValue> {
    let boot_start = web_time::Instant::now();
    let mut dd = assets_shipping_datadir::ShippingDatadir::from_compressed_bytes(datadir_bin)
        .map_err(|e| wasm_bindgen::JsValue::from_str(&format!("datadir decode: {e:#}")))?;
    tracing::info!(
        elapsed_ms = boot_start.elapsed().as_secs_f64() * 1000.0,
        "startup timing: boot decode"
    );
    dd.set_remote_base_url(data_base_url);
    let dd = assets_shipping_datadir::install_global(std::sync::Arc::new(dd)).map_err(|e| {
        wasm_bindgen::JsValue::from_str(&format!("install shipping datadir: {e:#}"))
    })?;
    let replay_service = std::sync::Arc::new(robin_rs::replay_service::ReplayService::default());
    let mut http_transport = robin_rs::http_server::HttpTransport::default();
    http_transport
        .start(0, replay_service.exports(), replay_service.launches())
        .map_err(|e| wasm_bindgen::JsValue::from_str(&format!("rpc init: {e}")))?;

    wasm_bindgen_futures::spawn_local(async move {
        if let Err(e) = wasm_main(dd, replay_service, http_transport).await {
            tracing::error!("wasm boot failed: {e:#}");
        }
    });
    Ok(())
}

/// Install the already shell-authenticated browser invitation before boot.
/// Rust repeats the full signature/build/time/relay validation and consumes it
/// exactly once when constructing the multiplayer mission.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_set_multiplayer_join_ticket(
    code: String,
    redeemed: bool,
) -> Result<(), wasm_bindgen::JsValue> {
    robin_rs::main_entry::set_pending_browser_join(code, redeemed)
        .map_err(|error| wasm_bindgen::JsValue::from_str(&error))
}

/// Exact executable identity checked by the stable shell after instantiation
/// and before it installs any host-selected mission or relay.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_multiplayer_compatibility() -> Result<wasm_bindgen::JsValue, wasm_bindgen::JsValue> {
    use serde::Serialize as _;

    #[cfg(feature = "multiplayer")]
    let ticket_schema = robin_rs::multiplayer::join_ticket::JOIN_TICKET_SCHEMA;
    #[cfg(not(feature = "multiplayer"))]
    let ticket_schema = 0;

    #[derive(serde::Serialize)]
    #[serde(rename_all = "camelCase")]
    struct Compatibility<'a> {
        engine_commit: &'a str,
        artifact_short: &'a str,
        net_protocol: u32,
        ticket_schema: u32,
    }
    Compatibility {
        engine_commit: robin_rs::replay_format::ENGINE_SOURCE_COMMIT,
        artifact_short: robin_rs::replay_format::ENGINE_VERSION_HASH,
        net_protocol: robin_engine::multiplayer::NET_PROTOCOL_VERSION,
        ticket_schema,
    }
    .serialize(&serde_wasm_bindgen::Serializer::json_compatible())
    .map_err(|error| wasm_bindgen::JsValue::from_str(&error.to_string()))
}

/// Register one host-preloaded asset before `wasm_boot` starts the game loop.
/// The browser loader currently uses this for audio assets that retain a
/// synchronous read API; mission data uses the asynchronous shipping loader.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_preload_asset(path: &str, bytes: &[u8]) -> Result<(), wasm_bindgen::JsValue> {
    robin_util::asset_fs::install_preloaded_asset(path, bytes.to_vec())
        .map_err(|e| wasm_bindgen::JsValue::from_str(&format!("preload asset {path}: {e}")))
}

/// Decode-check and cache one host-authenticated local Full-content split
/// payload. The shell calls this synchronously after `wasm_boot` installs the
/// shipping index and before the spawned game future gets an event-loop turn.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_preload_shipping_file(
    relative_path: &str,
    compressed_bytes: &[u8],
) -> Result<(), wasm_bindgen::JsValue> {
    let shipping = assets_shipping_datadir::global().ok_or_else(|| {
        wasm_bindgen::JsValue::from_str(
            "preload shipping file: wasm_boot has not installed a shipping datadir",
        )
    })?;
    robin_rs::shipping_mission::preload_compressed(
        shipping.as_ref(),
        relative_path,
        compressed_bytes,
    )
    .map_err(|error| wasm_bindgen::JsValue::from_str(&format!("preload shipping file: {error:#}")))
}

/// Record the exact digest accepted by `validate_compact_replay` in the
/// isolated worker. This main-instance call only performs envelope preflight.
#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_mark_compact_replay_validated(compact: &[u8]) -> Result<(), wasm_bindgen::JsValue> {
    robin_rs::replay_format::mark_browser_worker_validated(compact)
        .map_err(|error| wasm_bindgen::JsValue::from_str(&error.to_string()))
}

#[cfg(target_arch = "wasm32")]
#[wasm_bindgen::prelude::wasm_bindgen]
pub fn wasm_install_replay_seek_sidecar(
    compact: &[u8],
    sidecar: &[u8],
) -> Result<(), wasm_bindgen::JsValue> {
    robin_rs::replay_seek::stage(compact, sidecar)
        .map_err(|error| wasm_bindgen::JsValue::from_str(&error))
}

/// Worker-pool bring-up for `wasm-threads` builds. Requires cross-origin
/// isolation (`SharedArrayBuffer`); without it the sprite decode paths stay
/// on their serial fallback, which remains a supported configuration when a
/// development or embedding origin does not supply COOP/COEP.
#[cfg(all(target_arch = "wasm32", feature = "wasm-threads"))]
async fn wasm_init_thread_pool() {
    let global = js_sys::global();
    let isolated = js_sys::Reflect::get(&global, &"crossOriginIsolated".into())
        .ok()
        .and_then(|value| value.as_bool())
        .unwrap_or(false);
    if !isolated {
        tracing::info!("page is not cross-origin isolated; sprite decode stays single-threaded");
        return;
    }
    // Pool size is min(hardwareConcurrency, 8). With the talc allocator (the
    // allocator is ~1.5% of the decode profile) scaling no longer inverts past
    // 4 workers as it did under dlmalloc's global lock. Dem_Lei_MP VQ
    // materialize, threaded build, 12-core Chrome, two rounds each:
    // 0 workers 4.9-5.2 s, 2: 2.1-2.5 s, 4: 1.26-1.39 s, 8: 0.91-1.1 s,
    // 12: 0.89-1.07 s. Beyond 8 the gain is within noise, so cap there to
    // bound worker memory/startup. `?wasm-threads=N` overrides for experiments.
    // The threaded build's serial path (not isolated) is ~8% slower than the
    // non-threaded build, but remains functional.
    const MAX_DECODE_WORKERS: usize = 8;
    let threads = wasm_query_thread_override().unwrap_or_else(|| {
        js_sys::Reflect::get(&global, &"navigator".into())
            .and_then(|navigator| js_sys::Reflect::get(&navigator, &"hardwareConcurrency".into()))
            .ok()
            .and_then(|value| value.as_f64())
            .map(|value| value as usize)
            .filter(|&threads| threads >= 1)
            .unwrap_or(1)
            .min(MAX_DECODE_WORKERS)
    });
    match robin_assets::wasm_threads::init_pool(threads).await {
        Ok(()) => tracing::info!(threads, "wasm rayon worker pool ready"),
        // A failed pool spawn leaves the serial decode path fully functional.
        Err(error) => tracing::warn!("wasm worker pool init failed, staying serial: {error:#}"),
    }
}

/// `?wasm-threads=N` / `?wasm_threads=N`: explicit worker-pool size.
#[cfg(all(target_arch = "wasm32", feature = "wasm-threads"))]
fn wasm_query_thread_override() -> Option<usize> {
    let params = web_sys::window()
        .and_then(|window| window.location().search().ok())
        .and_then(|search| web_sys::UrlSearchParams::new_with_str(&search).ok())?;
    let value = params
        .get("wasm-threads")
        .or_else(|| params.get("wasm_threads"))?;
    match value.parse::<usize>() {
        Ok(threads) if threads >= 1 => Some(threads),
        _ => {
            tracing::warn!("ignoring invalid wasm-threads query value {value:?}");
            None
        }
    }
}

#[cfg(target_arch = "wasm32")]
async fn wasm_main(
    shipping: std::sync::Arc<assets_shipping_datadir::ShippingDatadir>,
    replay_service: std::sync::Arc<robin_rs::replay_service::ReplayService>,
    http_transport: robin_rs::http_server::HttpTransport,
) -> anyhow::Result<()> {
    use futures::FutureExt as _;

    robin_rs::replay_archive::initialize_browser_storage().await?;

    // Start worker creation before synchronous initialization and async GPU
    // bring-up. Poll once here so the browser can load workers while the main
    // thread prepares the window; merely constructing a future starts no work.
    let pool_init = async {
        let pool_start = web_time::Instant::now();
        #[cfg(feature = "wasm-threads")]
        wasm_init_thread_pool().await;
        tracing::info!(
            elapsed_ms = pool_start.elapsed().as_secs_f64() * 1000.0,
            "startup timing: worker pool"
        );
    }
    .boxed_local()
    .shared();
    let _ = pool_init.clone().now_or_never();
    wasm_bindgen_futures::spawn_local(pool_init.clone());
    // Every AVIF interface / loading-screen picture of the boot payload must
    // have browser-decoded pixels before any synchronous resource loader
    // (menus, loading screen, HUD) touches it.
    robin_rs::browser_image_decode::predecode(
        &shipping.boot_browser_image_blobs(),
        robin_assets::browser_images::ImageScope::Boot,
        |_, _| {},
    )
    .await
    .context("decode boot AVIF images")?;
    let args = robin_rs::main_entry::LaunchConfig::from(robin_rs::main_entry::parse_cli());
    let init_start = web_time::Instant::now();
    let (campaign, profiles, shipping) =
        robin_rs::main_entry::rust_init_with_shipping(Some(shipping))?;
    // Preserve replay requests admitted while asynchronous browser startup runs.
    let shipping = shipping
        .with_replay_service(replay_service)
        .and_then(|context| context.adopt_http_transport(http_transport))
        .map_err(anyhow::Error::msg)?;
    tracing::info!(
        elapsed_ms = init_start.elapsed().as_secs_f64() * 1000.0,
        "startup timing: rust initialization"
    );
    let replay_preparation = robin_rs::main_entry::start_browser_replay_preparation(
        &args,
        profiles.clone(),
        shipping.clone(),
    )
    .map_err(anyhow::Error::msg)?;
    let window_start = web_time::Instant::now();
    tracing::info!("Rust initialization complete.");

    robin_rs::window::run_with_game(
        "Robin Hood — Legend of Sherwood",
        1024,
        768,
        move |mut window| async move {
            tracing::info!(
                elapsed_ms = window_start.elapsed().as_secs_f64() * 1000.0,
                "startup timing: window ready"
            );
            // Mission streaming chooses its serial/threaded path once. Keep
            // that decision behind pool completion, including failure fallback.
            let pool_join_start = web_time::Instant::now();
            pool_init.await;
            tracing::info!(
                elapsed_ms = pool_join_start.elapsed().as_secs_f64() * 1000.0,
                "startup timing: worker pool remaining wait"
            );
            match robin_rs::main_entry::run_rust_game_with_browser_preparation(
                &mut window,
                campaign,
                profiles.clone(),
                shipping,
                &args,
                replay_preparation,
            )
            .await
            {
                Ok(code) => code,
                Err(e) => {
                    tracing::error!("Game loop failed: {e}");
                    1
                }
            }
        },
    )
    .map(|_| ())
    .map_err(anyhow::Error::msg)
    .context("Window/event-loop init failed")
}

#[cfg(all(test, target_os = "linux"))]
mod crash_report_tests {
    #[test]
    fn panic_child() {
        if std::env::var_os("ROBIN_DIAGNOSTIC_TEST_CHILD").is_none() {
            return;
        }
        let limit = libc::rlimit {
            rlim_cur: 0,
            rlim_max: 0,
        };
        // SAFETY: valid limit pointer; affects only this disposable child.
        assert_eq!(unsafe { libc::setrlimit(libc::RLIMIT_CORE, &limit) }, 0);
        super::install_crash_diagnostics();
        robin_rs::init_tracing();
        robin_rs::diagnostic_context::set_stage(
            robin_rs::diagnostic_context::Stage::DataInitialization,
        );
        tracing::warn!("diagnostic child log");
        panic!("diagnostic subprocess panic");
    }

    #[test]
    fn duplicate_report_child() {
        if std::env::var_os("ROBIN_DUPLICATE_REPORT_TEST_CHILD").is_none() {
            return;
        }
        use robin_run_protocol::diagnostics::DiagnosticKindV1;
        std::thread::Builder::new()
            .name("robin-game".into())
            .spawn(|| {
                robin_rs::bug_report::capture_failure(
                    DiagnosticKindV1::Panic,
                    "primary game panic",
                    None,
                );
            })
            .unwrap()
            .join()
            .unwrap();
        robin_rs::bug_report::capture_failure(
            DiagnosticKindV1::FatalError,
            "game thread terminated without publishing an exit code",
            None,
        );
        robin_rs::bug_report::capture_failure(
            DiagnosticKindV1::FatalError,
            "independent failure",
            None,
        );
    }

    #[test]
    fn saved_game_panic_suppresses_only_secondary_termination_report() {
        let directory = tempfile::tempdir().unwrap();
        let output = std::process::Command::new(std::env::current_exe().unwrap())
            .args([
                "--exact",
                "crash_report_tests::duplicate_report_child",
                "--nocapture",
            ])
            .env("ROBIN_DUPLICATE_REPORT_TEST_CHILD", "1")
            .env("XDG_DATA_HOME", directory.path())
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        let mut descriptions: Vec<String> =
            std::fs::read_dir(directory.path().join("robin_hood/reports"))
                .unwrap()
                .map(|entry| {
                    let report: robin_run_protocol::diagnostics::DiagnosticReportV1 =
                        serde_json::from_reader(
                            std::fs::File::open(entry.unwrap().path()).unwrap(),
                        )
                        .unwrap();
                    report.description
                })
                .collect();
        descriptions.sort();
        assert_eq!(
            descriptions,
            vec!["independent failure", "primary game panic"]
        );
    }

    #[test]
    fn panic_hook_persists_report_before_process_exit() {
        let directory = tempfile::tempdir().unwrap();
        let output = std::process::Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "crash_report_tests::panic_child", "--nocapture"])
            .env("ROBIN_DIAGNOSTIC_TEST_CHILD", "1")
            .env("XDG_DATA_HOME", directory.path())
            .output()
            .unwrap();
        assert!(!output.status.success());
        let reports = directory.path().join("robin_hood/reports");
        let paths: Vec<_> = std::fs::read_dir(reports)
            .unwrap()
            .map(|entry| entry.unwrap().path())
            .collect();
        assert_eq!(paths.len(), 1);
        let report: robin_run_protocol::diagnostics::DiagnosticReportV1 =
            serde_json::from_reader(std::fs::File::open(&paths[0]).unwrap()).unwrap();
        assert!(matches!(
            report.kind,
            robin_run_protocol::diagnostics::DiagnosticKindV1::Panic
        ));
        assert!(report.description.contains("diagnostic subprocess panic"));
        assert!(report.recent_log.contains("diagnostic child log"));
        assert!(report.backtrace.is_some_and(|trace| !trace.is_empty()));
        let attachment = report
            .attachments
            .iter()
            .find(|item| item.filename == "native-context.json")
            .unwrap();
        let context: serde_json::Value = serde_json::from_str(&attachment.content).unwrap();
        assert_eq!(context["context"]["stage"], "data_initialization");
        assert!(context["context"]["mission"].is_null());
        assert!(context["unavailable_reason"].is_null());
    }
}

//! Durable native crash and bug report queue for the leaderboard VPS.
//! TODO: native report form, queue retention settings and minidump recovery.
use anyhow::{Context, Result};
use robin_engine::replay::ReplayData;
use robin_run_protocol::diagnostics::{
    DiagnosticAttachmentV1, DiagnosticKindV1, DiagnosticReceiptV1, DiagnosticReportV1,
    MAX_DIAGNOSTIC_ATTACHMENT_BYTES, MAX_DIAGNOSTIC_LOG_BYTES, compress_report,
};
use std::collections::VecDeque;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::{
    Mutex,
    atomic::{AtomicBool, AtomicUsize, Ordering},
};

// Load errors are reported after the consuming loader has returned. Keep the
// rejected payload on that thread until its matching report is captured; never
// attach a previous load's save to an unrelated crash.
thread_local! {
    static FAILED_SAVE: std::cell::RefCell<Option<FailedSave>> = const { std::cell::RefCell::new(None) };
}
#[derive(serde::Serialize, serde::Deserialize)]
struct FailedSave {
    error: String,
    content: Result<String, String>,
}
const FAILED_SAVE_LIMIT: usize = 32 * 1024 * 1024;

#[derive(serde::Serialize, serde::Deserialize)]
struct BoundedBytes(Vec<u8>, usize);
impl Write for BoundedBytes {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        if bytes.len() > self.1.saturating_sub(self.0.len()) {
            return Err(std::io::Error::other(
                "input exceeds diagnostic attachment budget",
            ));
        }
        self.0.extend_from_slice(bytes);
        Ok(bytes.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

pub(crate) fn remember_failed_save(error: &str, save: &crate::save_file::GameSaveFile) {
    let mut bytes = BoundedBytes(Vec::new(), FAILED_SAVE_LIMIT);
    let content = serde_json::to_writer(&mut bytes, save)
        .map_err(|error| error.to_string())
        .and_then(|()| String::from_utf8(bytes.0).map_err(|error| error.to_string()));
    FAILED_SAVE.with_borrow_mut(|pending| {
        *pending = Some(FailedSave {
            error: error.to_owned(),
            content,
        })
    });
}

pub(crate) fn remember_failed_save_bytes(error: &str, bytes: Vec<u8>) {
    let content = if bytes.len() > FAILED_SAVE_LIMIT {
        Err("failed save exceeds diagnostic attachment budget".into())
    } else {
        String::from_utf8(bytes).map_err(|error| error.to_string())
    };
    FAILED_SAVE.with_borrow_mut(|pending| {
        *pending = Some(FailedSave {
            error: error.to_owned(),
            content,
        });
    });
}

fn attach_failed_save(report: &mut DiagnosticReportV1, pending: Option<FailedSave>) {
    let Some(pending) = pending else {
        return;
    };
    if pending.error.is_empty() || !report.description.contains(&pending.error) {
        return;
    }
    match pending.content {
        Ok(content) => report.attachments.push(DiagnosticAttachmentV1 {
            filename: "failed-save.json".into(),
            content,
        }),
        Err(error) => report
            .warnings
            .push(format!("Failed save attachment unavailable: {error}")),
    }
}

const LOG_LIMIT: usize = MAX_DIAGNOSTIC_LOG_BYTES;
static LOG: Mutex<VecDeque<u8>> = Mutex::new(VecDeque::new());
static DROPPED_LOG_BYTES: AtomicUsize = AtomicUsize::new(0);
#[derive(Clone)]
enum DiagnosticReplay {
    Recording(PathBuf),
    Playback(Arc<ReplayData>),
}

static REPLAY: Mutex<Option<DiagnosticReplay>> = Mutex::new(None);
static GAME_PANIC_SAVED: AtomicBool = AtomicBool::new(false);
static UPLOADING: AtomicBool = AtomicBool::new(false);
static DESYNC_REPORTED: AtomicBool = AtomicBool::new(false);
static MESSAGES: Mutex<VecDeque<String>> = Mutex::new(VecDeque::new());

/// Capture the first multiplayer mismatch per process, independently of crashes.
/// Persistent divergence can otherwise produce a report every hash interval.
pub(crate) fn report_multiplayer_desync(description: &str) {
    if DESYNC_REPORTED.swap(true, Ordering::AcqRel) {
        return;
    }
    let description = description.to_owned();
    // Replay collection and compression can be expensive. Do not stall the
    // simulation and make network timing worse while diagnosing divergence.
    if let Err(error) = std::thread::Builder::new()
        .name("desync-report".into())
        .spawn(
            move || match capture(DiagnosticKindV1::Bug, &description, None) {
                Ok(_) => submit_pending(),
                Err(error) => {
                    tracing::warn!("Cannot queue multiplayer desync report: {error:#}");
                }
            },
        )
    {
        // Keep the attempt bounded even if resources remain unavailable.
        tracing::warn!("Cannot start multiplayer desync reporter: {error}");
    }
}

pub(crate) fn record_log(bytes: &[u8]) {
    if let Ok(mut log) = LOG.try_lock() {
        let bytes = &bytes[bytes.len().saturating_sub(LOG_LIMIT)..];
        let remove = (log.len() + bytes.len()).saturating_sub(LOG_LIMIT);
        log.drain(..remove);
        log.extend(bytes);
    } else {
        DROPPED_LOG_BYTES.fetch_add(bytes.len(), Ordering::Relaxed);
    }
}
pub(crate) fn set_replay(path: &Path) {
    match REPLAY.lock() {
        Ok(mut replay) => *replay = Some(DiagnosticReplay::Recording(path.to_owned())),
        Err(error) => tracing::warn!("Cannot track diagnostic replay: {error}"),
    }
}
/// Only retain admitted data. Never follow a playback path during report
/// capture, since it might have changed or point at unrelated sibling files.
pub(crate) fn set_playback(data: &ReplayData) {
    match REPLAY.lock() {
        Ok(mut replay) => *replay = Some(DiagnosticReplay::Playback(Arc::new(data.clone()))),
        Err(error) => tracing::warn!("Cannot track diagnostic playback: {error}"),
    }
}

pub(crate) fn clear_replay() {
    match REPLAY.lock() {
        Ok(mut replay) => *replay = None,
        Err(error) => tracing::warn!("Cannot clear diagnostic replay: {error}"),
    }
}
pub fn directory() -> Result<PathBuf> {
    Ok(dirs::data_dir()
        .context("OS data directory is unavailable")?
        .join("robin_hood/reports"))
}
pub(crate) fn bound_text(mut text: String, limit: usize) -> String {
    let mut end = limit.min(text.len());
    while !text.is_char_boundary(end) {
        end -= 1;
    }
    text.truncate(end);
    text
}
pub fn capture(
    kind: DiagnosticKindV1,
    description: &str,
    backtrace: Option<String>,
) -> Result<PathBuf> {
    let mut report = DiagnosticReportV1 {
        schema_version: 1,
        kind,
        description: bound_text(description.into(), 16384),
        engine_commit: crate::replay_format::ENGINE_SOURCE_COMMIT.into(),
        platform: format!("{}-{}", std::env::consts::OS, std::env::consts::ARCH),
        occurred_at_unix_ms: std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)?
            .as_millis()
            .try_into()?,
        backtrace: backtrace.map(|s| bound_text(s, MAX_DIAGNOSTIC_LOG_BYTES)),
        recent_log: String::new(),
        attachments: vec![crate::diagnostic_context::attachment()?],
        warnings: vec![],
    };
    // A panic may occur while either lock is held by this very thread.
    match LOG.try_lock() {
        Ok(log) => {
            report.recent_log = bound_text(
                String::from_utf8_lossy(&log.iter().copied().collect::<Vec<_>>()).into_owned(),
                LOG_LIMIT,
            )
        }
        Err(e) => report.warnings.push(format!("Recent log unavailable: {e}")),
    }
    let replay = match REPLAY.try_lock() {
        Ok(replay) => replay.clone(),
        Err(e) => {
            report
                .warnings
                .push(format!("Replay tracking unavailable: {e}"));
            None
        }
    };
    let dropped = DROPPED_LOG_BYTES.load(Ordering::Relaxed);
    if dropped > 0 {
        report.warnings.push(format!(
            "{dropped} log bytes omitted due to concurrent logging."
        ));
    }
    attach_failed_save(&mut report, FAILED_SAVE.with_borrow_mut(Option::take));
    match replay {
        Some(DiagnosticReplay::Playback(data)) => {
            if let Err(error) = attach_playback(&mut report, &data, MAX_DIAGNOSTIC_ATTACHMENT_BYTES)
            {
                report
                    .warnings
                    .push(bound_text(format!("Playback unavailable: {error:#}"), 1024));
            }
        }
        Some(DiagnosticReplay::Recording(path)) => collect_replay(&mut report, Some(&path)),
        None => collect_replay(&mut report, None),
    }
    persist(&directory()?, &report)
}
/// Stream the admitted timeline back into recording format. The header already
/// includes all accumulated taints. Borrow snapshots to avoid copying large saves.
fn attach_playback(
    report: &mut DiagnosticReportV1,
    data: &ReplayData,
    budget: usize,
) -> Result<()> {
    use serde::ser::{SerializeMap, Serializer};
    let remaining = budget.saturating_sub(report.attachments.iter().map(|a| a.content.len()).sum());
    let mut output = BoundedBytes(Vec::new(), remaining);
    serde_json::to_writer(&mut output, data.header())?;
    output.write_all(b"\n")?;
    for f in 0..data.frame_count() {
        let mut serializer = serde_json::Serializer::new(&mut output);
        let mut record = serializer.serialize_map(None)?;
        record.serialize_entry("f", &f)?;
        record.serialize_entry("i", data.frame(f).context("missing playback frame")?)?;
        if let Some(hash) = data.hash_for_frame(f) {
            record.serialize_entry("h", &hash)?;
        }
        if let Some(marker) = data.save_marker_for_frame(f) {
            record.serialize_entry("sv", &marker)?;
        }
        if let Some(load) = data.load_back_for_frame(f) {
            record.serialize_entry("lb", load)?;
        }
        record.end()?;
        output.write_all(b"\n")?;
    }
    report.attachments.push(DiagnosticAttachmentV1 {
        filename: "playback.rhrec.jsonl".into(),
        content: String::from_utf8(output.0)?,
    });
    Ok(())
}

fn collect_replay(report: &mut DiagnosticReportV1, replay: Option<&Path>) {
    collect_replay_with_budget(report, replay, MAX_DIAGNOSTIC_ATTACHMENT_BYTES);
}
fn collect_replay_with_budget(
    report: &mut DiagnosticReportV1,
    replay: Option<&Path>,
    budget: usize,
) {
    let Some(replay) = replay else {
        report
            .warnings
            .push("No active replay is registered.".into());
        return;
    };
    let result = (|| -> Result<()> {
        let mut paths = if replay.is_dir() {
            let mut paths = Vec::new();
            for entry in std::fs::read_dir(replay)? {
                let entry = entry?;
                let name = entry.file_name();
                let name = name.to_string_lossy();
                if name == "mission.json" || name.ends_with(".rhrec.jsonl") {
                    paths.push(entry.path());
                }
                anyhow::ensure!(paths.len() <= 60, "too many replay chunks");
            }
            paths
        } else {
            vec![replay.to_owned()]
        };
        paths.sort();
        let mut remaining = budget.saturating_sub(
            report
                .attachments
                .iter()
                .map(|item| item.content.len())
                .sum(),
        );
        for path in paths {
            let attachment = (|| -> Result<DiagnosticAttachmentV1> {
                anyhow::ensure!(
                    std::fs::symlink_metadata(&path)?.file_type().is_file(),
                    "replay is not a regular file"
                );
                let file = std::fs::File::open(&path)?;
                anyhow::ensure!(
                    file.metadata()?.len() <= remaining as u64,
                    "replay exceeds attachment budget"
                );
                let mut content = Vec::new();
                file.take(remaining as u64 + 1).read_to_end(&mut content)?;
                anyhow::ensure!(
                    content.len() <= remaining,
                    "replay exceeds attachment budget"
                );
                let filename = path
                    .file_name()
                    .context("missing filename")?
                    .to_string_lossy()
                    .into_owned();
                anyhow::ensure!(
                    !report
                        .attachments
                        .iter()
                        .any(|item| item.filename == filename),
                    "duplicate attachment filename"
                );
                // A concurrent write may end even in the middle of a UTF-8
                // character. Keep complete records, including a complete final
                // value without a newline. Never modify the recording itself.
                if filename.ends_with(".rhrec.jsonl")
                    && !content.ends_with(b"\n")
                    && let Some(last) = content.iter().rposition(|&b| b == b'\n')
                    && let tail = &content[last + 1..]
                    && (std::str::from_utf8(tail).is_err_and(|e| e.error_len().is_none())
                        || serde_json::from_slice::<serde::de::IgnoredAny>(tail)
                            .is_err_and(|e| e.is_eof()))
                {
                    report.warnings.push(bound_text(
                        format!(
                            "Omitted incomplete final replay record ({} bytes) from {filename}",
                            tail.len()
                        ),
                        1024,
                    ));
                    content.truncate(last + 1);
                }
                Ok(DiagnosticAttachmentV1 {
                    filename,
                    content: String::from_utf8(content)?,
                })
            })();
            match attachment {
                Ok(attachment) => {
                    remaining -= attachment.content.len();
                    report.attachments.push(attachment);
                }
                Err(error) => report.warnings.push(bound_text(
                    format!("Replay {}: {error:#}", path.display()),
                    1024,
                )),
            }
        }
        Ok(())
    })();
    if let Err(error) = result {
        report
            .warnings
            .push(bound_text(format!("Replay unavailable: {error:#}"), 1024));
    }
    // TODO: freeze the recorder for a coherent manual snapshot. Crash captures
    // may have an incomplete last JSONL record; never claim full replay fidelity.
    report
        .warnings
        .push("Replay snapshot may end during a write.".into());
}
fn persist(directory: &Path, report: &DiagnosticReportV1) -> Result<PathBuf> {
    report.validate().map_err(anyhow::Error::msg)?;
    let bytes = serde_json::to_vec(report)?;
    compress_report(&bytes)?;
    std::fs::create_dir_all(directory)?;
    let mut temporary = tempfile::Builder::new()
        .prefix("report-")
        .suffix(".partial")
        .tempfile_in(directory)?;
    temporary.write_all(&bytes)?;
    temporary.as_file().sync_all()?;
    let path = temporary.path().with_extension("pending.json");
    temporary.persist_noclobber(&path)?;
    Ok(path)
}
/// Panic capture is disk-only. Upload on the next launch, outside the panic hook.
#[allow(clippy::print_stderr)]
pub fn capture_failure(kind: DiagnosticKindV1, description: &str, backtrace: Option<String>) {
    if matches!(kind, DiagnosticKindV1::FatalError)
        && description == "game thread terminated without publishing an exit code"
        && GAME_PANIC_SAVED.load(Ordering::Acquire)
    {
        tracing::info!("Game thread panic already queued; omitting secondary termination report");
        return;
    }
    match capture(kind, description, backtrace) {
        Ok(path) => {
            if matches!(kind, DiagnosticKindV1::Panic)
                && std::thread::current().name() == Some("robin-game")
            {
                GAME_PANIC_SAVED.store(true, Ordering::Release);
            }
            eprintln!("Diagnostic report queued: {}", path.display());
        }
        Err(error) => eprintln!("Failed to queue diagnostic report: {error:#}"),
    }
}
pub fn take_messages() -> Vec<String> {
    match MESSAGES.lock() {
        Ok(mut messages) => messages.drain(..).collect(),
        Err(error) => {
            tracing::warn!("Diagnostic status unavailable: {error}");
            Vec::new()
        }
    }
}
fn message(text: String) {
    crate::crash_reporter::note(&text);
    tracing::info!("{text}");
    if let Ok(mut messages) = MESSAGES.lock() {
        if messages.len() >= 20 {
            messages.pop_front();
        }
        messages.push_back(text);
    }
}
/// Process a bounded batch on a worker, keeping failures for a later launch.
/// No network activity occurs from a panic hook.
pub fn submit_pending() {
    if UPLOADING.swap(true, Ordering::AcqRel) {
        return;
    }
    if let Err(error) = std::thread::Builder::new()
        .name("bug-reports".into())
        .spawn(|| {
            if let Err(error) = upload_pending() {
                message(format!(
                    "Report submission failed; queued reports retained: {error:#}"
                ));
            }
            UPLOADING.store(false, Ordering::Release);
        })
    {
        UPLOADING.store(false, Ordering::Release);
        tracing::warn!("Cannot start diagnostic uploader: {error}");
    }
}
#[derive(Debug, Default, serde::Serialize, serde::Deserialize)]
pub(crate) struct UploadBatch {
    pub(crate) submitted: usize,
    pub(crate) remaining: usize,
    pub(crate) busy: bool,
    pub(crate) more: bool,
}

pub(crate) fn upload_pending() -> Result<UploadBatch> {
    upload_pending_with_cursor(&mut None)
}

pub(crate) fn upload_pending_with_cursor(
    cursor: &mut Option<std::ffi::OsString>,
) -> Result<UploadBatch> {
    let endpoint = format!(
        "{}/diagnostics",
        crate::leaderboard_preferences::NATIVE_PRODUCTION_API_BASE_URL
    );
    upload_pending_batch_at(&directory()?, &endpoint, cursor)
}

#[cfg(test)]
pub(crate) fn upload_pending_at(directory: &Path, endpoint: &str) -> Result<UploadBatch> {
    upload_pending_batch_at(directory, endpoint, &mut None)
}

pub(crate) fn upload_pending_batch_at(
    directory: &Path,
    endpoint: &str,
    cursor: &mut Option<std::ffi::OsString>,
) -> Result<UploadBatch> {
    if !directory.exists() {
        return Ok(UploadBatch::default());
    }
    // Every uploader, including manual submissions, shares this process lock.
    // The OS releases it if an uploader dies halfway through a request.
    let queue_lock = std::fs::OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(directory.join("upload.lock"))?;
    match fs2::FileExt::try_lock_exclusive(&queue_lock) {
        Ok(()) => {}
        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
            return Ok(UploadBatch {
                busy: true,
                ..Default::default()
            });
        }
        Err(error) => return Err(error.into()),
    }
    let _ = rustls::crypto::ring::default_provider().install_default();
    let client = reqwest::blocking::Client::builder()
        .connect_timeout(std::time::Duration::from_secs(10))
        .timeout(std::time::Duration::from_secs(120))
        .redirect(reqwest::redirect::Policy::none())
        .build()?;
    let mut paths = std::fs::read_dir(&directory)?.collect::<std::io::Result<Vec<_>>>()?;
    paths.sort_by_key(|entry| entry.file_name());
    let paths: Vec<_> = paths
        .into_iter()
        .filter(|e| e.file_name().to_string_lossy().ends_with(".pending.json"))
        .collect();
    let mut result = UploadBatch {
        remaining: paths.len(),
        ..Default::default()
    };
    // Advance across failures as well as successes so a damaged report cannot
    // permanently hide later reports behind the batch limit.
    let mut candidates = paths
        .into_iter()
        .filter(|entry| cursor.as_ref().is_none_or(|last| entry.file_name() > *last));
    let batch: Vec<_> = candidates.by_ref().take(20).collect();
    result.more = candidates.next().is_some();
    *cursor = if result.more {
        batch.last().map(|entry| entry.file_name())
    } else {
        None
    };
    for entry in batch {
        let path = entry.path();
        let upload = upload_one(&client, endpoint, &path);
        match upload {
            Ok(receipt) => {
                std::fs::rename(&path, path.with_extension("submitted"))?;
                result.submitted += 1;
                result.remaining -= 1;
                message(format!("Report submitted: {}", receipt.report_id));
            }
            Err(error) => {
                message(format!("Report remains queued: {error:#}"));
            }
        }
    }
    Ok(result)
}
fn upload_one(
    client: &reqwest::blocking::Client,
    endpoint: &str,
    path: &Path,
) -> Result<DiagnosticReceiptV1> {
    let mut bytes = Vec::new();
    std::fs::File::open(path)?.read_to_end(&mut bytes)?;
    let report: DiagnosticReportV1 = serde_json::from_slice(&bytes)?;
    report.validate().map_err(anyhow::Error::msg)?;
    let compressed = compress_report(&bytes)?;
    use sha2::{Digest as _, Sha256};
    let expected = hex::encode(Sha256::digest(&compressed));
    let response = client
        .post(endpoint)
        .header(reqwest::header::CONTENT_TYPE, "application/json")
        .header(reqwest::header::CONTENT_ENCODING, "zstd")
        .header("X-Diagnostic-Kind", report.kind.as_str())
        .header("X-Diagnostic-Engine-Commit", &report.engine_commit)
        .body(compressed)
        .send()?;
    anyhow::ensure!(
        response.status() == reqwest::StatusCode::ACCEPTED,
        "server returned HTTP {}",
        response.status()
    );
    let mut body = Vec::new();
    response.take(4097).read_to_end(&mut body)?;
    anyhow::ensure!(body.len() <= 4096, "receipt too large");
    let receipt: DiagnosticReceiptV1 = serde_json::from_slice(&body)?;
    anyhow::ensure!(
        receipt.schema_version == 1 && receipt.report_id == expected,
        "invalid report receipt"
    );
    Ok(receipt)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn report() -> DiagnosticReportV1 {
        DiagnosticReportV1 {
            schema_version: 1,
            kind: DiagnosticKindV1::Bug,
            description: "stuck".into(),
            engine_commit: "test".into(),
            platform: "test".into(),
            occurred_at_unix_ms: 0,
            backtrace: None,
            recent_log: String::new(),
            attachments: vec![],
            warnings: vec![],
        }
    }
    #[test]
    fn playback_retains_campaign_and_save_records_without_reopening_input() {
        use robin_engine::replay::{ReplayFile, ReplayRecorder, ReplaySaveMarker};
        let input = tempfile::NamedTempFile::new().unwrap();
        let mut recorder = ReplayRecorder::with_writer(
            Box::new(input.reopen().unwrap()),
            "MissionA".into(),
            robin_engine::mission_assets::MissionAssetDescriptor::built_in(
                "MissionA", "ProtoA", "ProtoA",
            )
            .unwrap(),
            7,
            Default::default(),
            &Default::default(),
        )
        .unwrap();
        recorder.write_save_marker(
            0,
            ReplaySaveMarker {
                state_hash: 101,
                timeline_frame: 0,
            },
        );
        assert!(recorder.write_frame(0, 0, 1, Default::default(), vec![], Some(101)));
        recorder.write_load_snapshot(1, vec![7, 8, 9], 1, false);
        assert!(recorder.write_frame(1, 1, 2, Default::default(), vec![], Some(102)));
        recorder.flush().unwrap();
        drop(recorder);
        let data =
            ReplayData::from_reader(std::io::BufReader::new(input.reopen().unwrap())).unwrap();
        drop(input);
        let mut captured = report();
        attach_playback(&mut captured, &data, MAX_DIAGNOSTIC_ATTACHMENT_BYTES).unwrap();
        captured.validate().unwrap();
        let content = &captured.attachments[0].content;
        let restored = ReplayData::from_reader(content.as_bytes()).unwrap();
        assert_eq!(
            bitcode::encode(&ReplayFile::from(&data)),
            bitcode::encode(&ReplayFile::from(&restored))
        );
        let mut small = report();
        assert!(attach_playback(&mut small, &data, content.len() - 1).is_err());
        assert!(small.attachments.is_empty());
    }

    #[test]
    fn rejected_save_retention_roundtrips_payload_and_bounds_size() {
        let (engine, _) = robin_engine::test_support::fresh_engine();
        let host = crate::host::Host::scratch(800.0, 600.0);
        let save = crate::save_file::GameSaveFile::capture(&engine, &host, 7, "Rejected".into());
        let expected = serde_json::to_value(&save).unwrap();
        remember_failed_save("restore failed", &save);
        let pending = FAILED_SAVE.with_borrow_mut(Option::take).unwrap();
        assert_eq!(
            serde_json::from_str::<serde_json::Value>(&pending.content.unwrap()).unwrap(),
            expected
        );
        remember_failed_save_bytes("restore failed", serde_json::to_vec(&save).unwrap());
        let pending = FAILED_SAVE.with_borrow_mut(Option::take).unwrap();
        assert_eq!(
            serde_json::from_str::<serde_json::Value>(&pending.content.unwrap()).unwrap(),
            expected
        );
        remember_failed_save_bytes("restore failed", vec![b' '; FAILED_SAVE_LIMIT + 1]);
        assert!(
            FAILED_SAVE
                .with_borrow_mut(Option::take)
                .unwrap()
                .content
                .is_err()
        );
        assert!(FAILED_SAVE.with_borrow_mut(Option::take).is_none());
    }

    #[test]
    fn rejected_save_attachment_requires_the_matching_error() {
        let mut matching = report();
        matching.description = "Mission launch failed: snapshot sectors differ".into();
        let content = "{\"header\":{},\"engine\":{}}";
        let failed = || FailedSave {
            error: "snapshot sectors differ".into(),
            content: Ok(content.into()),
        };
        attach_failed_save(&mut matching, Some(failed()));
        assert_eq!(matching.attachments[0].filename, "failed-save.json");
        assert_eq!(matching.attachments[0].content, content);
        let mut unrelated = report();
        attach_failed_save(&mut unrelated, Some(failed()));
        assert!(unrelated.attachments.is_empty());
        let mut oversized = report();
        oversized.description = matching.description.clone();
        attach_failed_save(
            &mut oversized,
            Some(FailedSave {
                error: "snapshot sectors differ".into(),
                content: Err("over budget".into()),
            }),
        );
        assert!(oversized.attachments.is_empty());
        assert!(oversized.warnings[0].contains("over budget"));
    }

    #[test]
    fn queue_is_durable_unique_and_roundtrips() {
        let root = tempfile::tempdir().unwrap();
        let first = persist(root.path(), &report()).unwrap();
        let second = persist(root.path(), &report()).unwrap();
        assert_ne!(first, second);
        let recovered: DiagnosticReportV1 =
            serde_json::from_reader(std::fs::File::open(first).unwrap()).unwrap();
        assert_eq!(recovered.description, "stuck");
    }
    #[test]
    fn replay_capture_excludes_unrelated_files_and_reports_missing_replay() {
        let root = tempfile::tempdir().unwrap();
        std::fs::write(root.path().join("mission.json"), "{}").unwrap();
        std::fs::write(root.path().join("ranked.json"), "private").unwrap();
        let mut report = report();
        collect_replay(&mut report, Some(root.path()));
        assert_eq!(report.attachments.len(), 1);
        assert_eq!(report.attachments[0].filename, "mission.json");
        collect_replay(&mut report, Some(&root.path().join("missing")));
        assert!(report.warnings.iter().any(|s| s.contains("missing")));
    }

    #[test]
    fn diagnostic_copy_keeps_complete_records_when_the_writer_is_interrupted() {
        let root = tempfile::tempdir().unwrap();
        let path = root.path().join("test.rhrec.jsonl");
        let prefix = b"{}\n{\"frame\":0}\n";
        for tail in [
            b"{\"frame\":".as_slice(),
            b"{\"text\":\"\xe2\x82",
            b"{\"frame\":1}",
        ] {
            let bytes = [prefix.as_slice(), tail].concat();
            std::fs::write(&path, &bytes).unwrap();
            let mut captured = report();
            collect_replay(&mut captured, Some(&path));
            let complete = tail.ends_with(b"}");
            assert_eq!(
                captured.attachments[0].content.as_bytes(),
                if complete { bytes.as_slice() } else { prefix }
            );
            assert_eq!(
                captured
                    .warnings
                    .iter()
                    .any(|w| w.contains("Omitted incomplete")),
                !complete
            );
            assert_eq!(std::fs::read(&path).unwrap(), bytes);
        }
    }

    #[test]
    fn native_context_roundtrips_through_queue_and_reserves_attachment_budget() {
        let root = tempfile::tempdir().unwrap();
        let mut report = report();
        report
            .attachments
            .push(crate::diagnostic_context::attachment().unwrap());
        let context_size = report.attachments[0].content.len();
        let replay = root.path().join("test.rhrec.jsonl");
        std::fs::write(&replay, "1234567890").unwrap();
        collect_replay_with_budget(&mut report, Some(&replay), context_size + 9);
        assert_eq!(report.attachments.len(), 1);
        assert!(
            report
                .warnings
                .iter()
                .any(|warning| warning.contains("budget"))
        );
        let path = persist(root.path(), &report).unwrap();
        let decoded: DiagnosticReportV1 =
            serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
        assert_eq!(decoded.attachments[0].filename, "native-context.json");
        let context: serde_json::Value =
            serde_json::from_str(&decoded.attachments[0].content).unwrap();
        assert_eq!(context["schema_version"], 1);
        collect_replay_with_budget(&mut report, Some(&replay), context_size + 10);
        assert_eq!(report.attachments.len(), 2);
        let collision = root.path().join("native-context.json");
        std::fs::write(&collision, "{}").unwrap();
        collect_replay(&mut report, Some(&collision));
        assert_eq!(report.attachments.len(), 2);
        assert!(
            report
                .warnings
                .iter()
                .any(|warning| warning.contains("duplicate attachment"))
        );
        report.validate().unwrap();
    }

    #[test]
    fn large_compressible_replay_is_preserved_in_the_report() {
        let root = tempfile::tempdir().unwrap();
        let content = "{}\n".repeat(8 * 1024 * 1024);
        std::fs::write(root.path().join("00000000.rhrec.jsonl"), &content).unwrap();
        let mut report = report();
        collect_replay(&mut report, Some(root.path()));
        assert_eq!(report.attachments[0].content, content);
        let path = persist(root.path(), &report).unwrap();
        assert!(std::fs::metadata(path).unwrap().len() > 20 * 1024 * 1024);
    }
}

#[cfg(test)]
mod upload_tests {
    use super::*;
    #[test]
    fn upload_requires_matching_receipt_and_keeps_failed_report() {
        let root = tempfile::tempdir().unwrap();
        let report = DiagnosticReportV1 {
            schema_version: 1,
            kind: DiagnosticKindV1::Bug,
            description: "stuck".into(),
            engine_commit: "test".into(),
            platform: "test".into(),
            occurred_at_unix_ms: 0,
            backtrace: None,
            recent_log: String::new(),
            attachments: vec![],
            warnings: vec![],
        };
        let path = persist(root.path(), &report).unwrap();
        let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
        let endpoint = format!("http://{}/api/v1/diagnostics", server.server_addr());
        use sha2::{Digest as _, Sha256};
        let id = hex::encode(Sha256::digest(
            compress_report(&serde_json::to_vec(&report).unwrap()).unwrap(),
        ));
        let expected_id = id.clone();
        let server_thread = std::thread::spawn(move || {
            for (status, id) in [(503, String::new()), (202, "bad-receipt".into()), (202, id)] {
                let mut request = server
                    .recv_timeout(std::time::Duration::from_secs(10))
                    .unwrap()
                    .unwrap();
                assert_eq!(request.url(), "/api/v1/diagnostics");
                assert!(
                    request
                        .headers()
                        .iter()
                        .any(|h| h.field.equiv("Content-Encoding") && h.value.as_str() == "zstd")
                );
                let mut compressed = Vec::new();
                request.as_reader().read_to_end(&mut compressed).unwrap();
                let body =
                    String::from_utf8(zstd::stream::decode_all(compressed.as_slice()).unwrap())
                        .unwrap();
                let decoded: DiagnosticReportV1 = serde_json::from_str(&body).unwrap();
                assert_eq!(decoded.description, "stuck");
                request
                    .respond(
                        tiny_http::Response::from_string(
                            serde_json::to_string(&DiagnosticReceiptV1 {
                                schema_version: 1,
                                report_id: id,
                            })
                            .unwrap(),
                        )
                        .with_status_code(status),
                    )
                    .unwrap();
            }
        });
        let _ = rustls::crypto::ring::default_provider().install_default();
        let client = reqwest::blocking::Client::builder()
            .timeout(std::time::Duration::from_secs(5))
            .redirect(reqwest::redirect::Policy::none())
            .build()
            .unwrap();
        assert!(upload_one(&client, &endpoint, &path).is_err());
        assert!(path.exists());
        assert!(upload_one(&client, &endpoint, &path).is_err());
        assert!(path.exists());
        assert_eq!(
            upload_one(&client, &endpoint, &path).unwrap().report_id,
            expected_id
        );
        server_thread.join().unwrap();
    }
}

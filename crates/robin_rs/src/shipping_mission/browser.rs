//! Browser-only shipping I/O: speculative early mission downloads handed to
//! the normal loader, and the single-threaded fetch path.

use std::sync::Arc;
use wasm_bindgen::JsCast as _;
use wasm_bindgen_futures::JsFuture;

use anyhow::{Result, anyhow};
use robin_assets::shipping_datadir::ShippingDatadir;

use super::{
    early_download_keys, early_download_prefix, remove_early_owner, required_dependencies,
};

pub(super) fn transport_error(
    url: &str,
    stage: &str,
    error: wasm_bindgen::JsValue,
) -> anyhow::Error {
    let message = format!("fetch {url}: {stage}: {error:?}");
    if error.is_instance_of::<js_sys::TypeError>() {
        super::InterruptedDownload(message).into()
    } else {
        anyhow::Error::msg(message)
    }
}

pub(super) async fn response(
    url: &str,
    signal: Option<&web_sys::AbortSignal>,
) -> Result<web_sys::Response> {
    let window = web_sys::window().ok_or_else(|| anyhow!("browser window is unavailable"))?;
    let request = web_sys::RequestInit::new();
    if let Some(signal) = signal {
        // A replay can be abandoned during the retry delay.
        anyhow::ensure!(!signal.aborted(), "fetch {url}: aborted");
        request.set_signal(Some(signal));
    }
    let response = JsFuture::from(window.fetch_with_str_and_init(url, &request))
        .await
        .map_err(|error| transport_error(url, "request", error))?
        .dyn_into::<web_sys::Response>()
        .map_err(|_| anyhow!("fetch {url}: result is not a Response"))?;
    anyhow::ensure!(response.ok(), "fetch {url}: HTTP {}", response.status());
    Ok(response)
}

pub(super) async fn read_buffer(url: &str, response: &web_sys::Response) -> Result<Vec<u8>> {
    let buffer = response
        .array_buffer()
        .map_err(|error| anyhow!("fetch {url}: arrayBuffer: {error:?}"))?;
    let buffer = JsFuture::from(buffer)
        .await
        .map_err(|error| transport_error(url, "read body", error))?;
    Ok(js_sys::Uint8Array::new(&buffer).to_vec())
}

async fn download(url: &str, signal: Option<&web_sys::AbortSignal>) -> Result<Vec<u8>> {
    super::retry_download(url, async || {
        let response = response(url, signal).await?;
        read_buffer(url, &response).await
    })
    .await
}

type EarlyDownload = futures::future::Shared<
    futures::future::LocalBoxFuture<'static, std::result::Result<Arc<Vec<u8>>, String>>,
>;

thread_local! {
    // JS futures stay on the browser main thread. The owner retains the exact
    // datadir allocation, preventing pointer reuse while entries are present.
    static EARLY_DOWNLOADS: std::cell::RefCell<std::collections::BTreeMap<(usize, String), (std::rc::Rc<()>, EarlyDownload)>> =
        const { std::cell::RefCell::new(std::collections::BTreeMap::new()) };
}

/// Replay-owned, nonserializable browser I/O lifetime. Dropping a failed or
/// abandoned launch aborts its requests and removes every unused handoff.
pub(crate) struct EarlyMissionDownloads {
    datadir: Arc<ShippingDatadir>,
    files: Vec<String>,
    abort: web_sys::AbortController,
    token: std::rc::Rc<()>,
}

impl Drop for EarlyMissionDownloads {
    fn drop(&mut self) {
        let identity = Arc::as_ptr(&self.datadir) as usize;
        EARLY_DOWNLOADS.with(|pending| {
            remove_early_owner(
                &mut pending.borrow_mut(),
                identity,
                &self.files,
                &self.token,
            );
        });
        self.abort.abort();
    }
}

/// Start only the first normal fetch batch. Decode, publication, audio setup,
/// renderer preparation and subsequent batches remain in ensure_loaded.
pub(crate) fn start_early_downloads(
    datadir: Arc<ShippingDatadir>,
    mission: &str,
    campaign: &robin_engine::campaign::Campaign,
    profiles: &robin_engine::profiles::ProfileManager,
) -> Result<EarlyMissionDownloads> {
    use futures::FutureExt as _;
    let dependencies = required_dependencies(&datadir, mission, campaign, profiles, false)?;
    let identity = Arc::as_ptr(&datadir) as usize;
    let files = early_download_keys(early_download_prefix(dependencies.files), |key| {
        EARLY_DOWNLOADS.with(|pending| pending.borrow().contains_key(&(identity, key.to_owned())))
    })?;
    let base = datadir
        .remote_base_url()
        .ok_or_else(|| anyhow!("early mission download requires a remote base URL"))?;
    let abort = web_sys::AbortController::new()
        .map_err(|error| anyhow!("create early mission abort controller: {error:?}"))?;
    let owner = EarlyMissionDownloads {
        datadir: datadir.clone(),
        files: files.clone(),
        abort,
        token: std::rc::Rc::new(()),
    };
    for file in files {
        let key = file.clone();
        if datadir.preloaded_file(&key).is_some() {
            continue;
        }
        let url = format!("{base}/{file}");
        let signal = owner.abort.signal();
        let pending = async move {
            download(&url, Some(&signal))
                .await
                .map(Arc::new)
                .map_err(|error| format!("early {error}"))
        }
        .boxed_local()
        .shared();
        EARLY_DOWNLOADS.with(|entries| {
            entries
                .borrow_mut()
                .insert((identity, key), (owner.token.clone(), pending.clone()))
        });
        // Poll now: constructing a future alone does not issue a fetch.
        let _ = pending.clone().now_or_never();
        wasm_bindgen_futures::spawn_local(async move {
            let _ = pending.await;
        });
    }
    tracing::info!(
        files = owner.files.len(),
        "startup timing: early replay fetch batch started"
    );
    Ok(owner)
}

pub(super) fn take_early_download(datadir: &ShippingDatadir, key: &str) -> Option<EarlyDownload> {
    EARLY_DOWNLOADS.with(|pending| {
        pending
            .borrow_mut()
            .remove(&(datadir as *const ShippingDatadir as usize, key.to_owned()))
            .map(|(_, download)| download)
    })
}

#[cfg(not(feature = "wasm-threads"))]
pub(super) async fn fetch(
    datadir: &ShippingDatadir,
    relative: &str,
) -> Result<super::CompressedPayload> {
    use super::{CompressedPayload, canonical_relative_file_key};

    let key = canonical_relative_file_key(relative)?;
    if let Some(bytes) = datadir.preloaded_file(&key) {
        return Ok(CompressedPayload::Shared(bytes));
    }
    if let Some(pending) = take_early_download(datadir, &key) {
        let bytes = pending.await.map_err(anyhow::Error::msg)?;
        return Ok(CompressedPayload::Shared(bytes));
    }

    let base = datadir
        .remote_base_url()
        .ok_or_else(|| anyhow!("browser shipping manifest has no remote base URL"))?;
    let url = format!("{base}/{}", relative.trim_start_matches('/'));
    Ok(CompressedPayload::Owned(download(&url, None).await?))
}

#[cfg(test)]
#[wasm_bindgen_test::wasm_bindgen_test]
async fn retry_only_network_rejections_and_honor_replay_cancellation() {
    let url = "data:application/octet-stream,mission";
    let controller = web_sys::AbortController::new().unwrap();
    let signal = controller.signal();
    controller.abort();
    let error = download(url, Some(&signal)).await.unwrap_err();
    assert!(error.to_string().contains("aborted"));
    assert!(!error.is::<super::InterruptedDownload>());

    let interrupted = js_sys::TypeError::new("Failed to fetch");
    let error = transport_error(url, "request", interrupted.into());
    assert!(error.is::<super::InterruptedDownload>());
    let other = js_sys::Error::new("Failed to fetch");
    assert!(!transport_error(url, "request", other.into()).is::<super::InterruptedDownload>());
}

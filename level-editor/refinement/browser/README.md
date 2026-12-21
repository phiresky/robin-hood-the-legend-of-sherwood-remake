# Publication browser verification

Prepare a hash-pinned config with `../prepare_publication_browser.py`, then run:

```sh
node level-editor/refinement/browser/verify_publication.mjs config.json http://127.0.0.1:5180
```

The harness copies only the declared inputs into a fresh Chromium profile's
private OPFS library. It checks the production loader and state predicates,
then uses the actual editor to insert every eligible asset, select it, edit its
placement, save, duplicate, undo/redo and reload. The live library is read-only;
all its JSON and GLB hashes are checked before and after the run.

`progress.json` records the current phase. `result.json` starts as `RUNNING` and
ends with a functional verdict. Inspect the covered/revealed screenshots before
issuing a combined visual verdict. Run expensive Blender verification serially
with the browser when host memory is constrained.

An optional config `viewport: {"width": 2100, "height": 1200}` gives the shared
asset-library sidebar and the entire map room in an overview screenshot.
`visual_only: true` produces supplemental covered/revealed screenshots and
explicitly labels its receipt; it does not replace the full insertion/reload
verification. No renderer or scene overrides are injected.

To run inside a sandbox (own network namespace, no host cache), use the wrapper, which starts a
private editor dev server without HMR or file watching (concurrent editor edits cannot reload the
page mid-audit), stops it by process group, and keeps the Chromium profile under `TMPDIR`
(`browser_profile_root` in the config overrides it):

```sh
level-editor/refinement/browser/run_publication_audit.sh config.json [port, default 5181]
```

Large maps may need `reload_timeout_ms` / `cdp_timeout_ms` in the config. A live-file guard
failure is recorded as `FAIL` in `result.json`; re-prepare the config right before the run.


## Parallel map checks

Use `render_slots.browser_slot(output_dir)` for read-only editor and delivery
checks. It yields a slot index for choosing the dev server port, e.g.
`5187 + slot`. Each Chromium process needs a private profile and a dynamic
debugging port. Remove only that process's profile on exit.

For map fixtures, call `browser_capture.run_batch(driver_path, ledger_path)`
from the fixture's Python entry point. It accepts `OUTPUT=QUERY` arguments
and an optional `--timeout` in seconds. Group all views that need the same
library snapshot in one invocation. Two independent batches can run at once.
Batches writing to the same directory wait for one another. Each batch counts
toward the global render limit. Publishers continue taking the exclusive
`browser.lock` before the library locks so writes wait for both readers.

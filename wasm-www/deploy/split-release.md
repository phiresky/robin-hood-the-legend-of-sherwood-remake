# Publishing without an archive checkout

Use this for a new demo generation on the original public, runtime and datadir
Workers. Keep those Workers online. The full-corpus deploy and route sync
intentionally reject the extra routes. Before resuming those commands, merge
all published generations and runtime additions into the retained corpus,
preserve the legacy page and its assets, and verify the combined deployment.

From the repo root, use the pinned release tools, a fresh staging path, the
verified converter output and the verified Full manifest digest. Keep HEAD
fixed during staging.

```sh
set -eu
stage="$PWD/tmp/split-release"
node wasm-www/scripts/stage-split-release.mjs demo "$stage" "$demo"
node wasm-www/scripts/stage-runtime-addition.mjs --root "$stage/runtime" \
    --bindgen "$bindgen" --datadir-release "$stage/release.json" \
    --datadir-root "$stage/datadir" --full-content-manifest-sha256 "$full"
short=$(git rev-parse HEAD | cut -c1-12)
(cd wasm-www && VITE_ROBIN_IDENTITY_SIGNER_ORIGIN=https://identity.robinhood.phiresky.xyz \
    node_modules/.bin/vite build --assetsDir "assets/$short" --outDir "$stage/public")
node wasm-www/scripts/stage-cloudflare-headers.mjs public "$stage/public"
node wasm-www/scripts/stage-split-release.mjs plan "$stage"
```

1. Save the current routes and active Worker versions. Check that all new
   names, paths and route patterns are unused. Test a local mission launch.
2. Deploy each generated config with the pinned Wrangler using
   `wrangler deploy --config "$stage/<kind>.json"`. Check each new deployment
   is at 100%. These configs have no routes.
3. Create only the `prepare` routes from `routes.json`. Compare the published
   assets with the staged files. Check the pinned demo in a browser.
4. Update the existing catch-all route to `switchSite`. Check the leaderboard,
   legacy viewer and both recorded runs. Create `switchLatest` last. Verify the
   default mission in a fresh browser and check the manifest and cache headers.
5. For rollback, remove the newly added latest route and restore the previous
   catch-all target. Leave versioned URLs available to open tabs. Keep the
   staged files, route IDs and prior configuration for subsequent releases.

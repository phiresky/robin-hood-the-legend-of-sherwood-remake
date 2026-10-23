/** Root-admitted normal-editor proof of the INSTALLED Crossings03 leaf-covered hole mission states (19 rows, 6 missions): art / 3D initial / 3D final with pinned bytes, close-ups (game + 7 orbit views) at all 8 sites with an offscreen see-through probe in every revealed view, save, full reload. */
// Stage budget: every readiness/stage wait is bounded at 900 s (STAGE_BUDGET_MS); a stage that
// makes no progress for 900 s fails the run instead of hanging.
import { spawn } from 'node:child_process';
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
const packet = process.env.TEST_PACKET;
const manifest = JSON.parse(await readFile(join(packet, 'manifest.json'), 'utf8'));
const { chromeEndpoint, socketOpen, evaluate } = await import(pathToFileURL(join(manifest.root, 'level-editor/app/tests/cdp.mjs')).href);
const profile = await mkdtemp(join(process.env.PROFILE_PARENT, 'c3-holes-'));
const output = process.env.TEST_ARTIFACT_DIR;
await mkdir(output, { recursive: true });
const chrome = spawn(process.env.CHROME ?? 'chromium', ['--headless', '--window-size=1440,900', '--no-sandbox', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows', '--disable-dev-shm-usage', '--disable-background-networking', '--disk-cache-size=10485760', '--media-cache-size=1048576', '--disable-gpu-shader-disk-cache', '--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--remote-debugging-port=0', `--user-data-dir=${profile}`, `${process.argv[2]}/@fs/${packet}/index.html`], { stdio: ['ignore', 'ignore', 'pipe'] });
const abort = new AbortController();
let socket, next = 0, closed = false;
const exited = new Promise(resolve => chrome.once('close', () => { closed = true; resolve(); }));
const stop = () => { abort.abort(new Error('Interrupted')); chrome.kill('SIGTERM'); };
process.on('SIGTERM', stop); process.on('SIGINT', stop);
try {
  const endpoint = await chromeEndpoint(chrome, { signal: abort.signal, timeoutMs: 15000 });
  const pages = await (await fetch(`http://${new URL(endpoint).host}/json/list`)).json();
  const page = pages.find(p => p.type === 'page');
  if (!page) throw new Error('No browser page');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await socketOpen(socket, { signal: abort.signal, timeoutMs: 5000 });
  const commands = new Map(), errors = [];
  socket.addEventListener('message', event => {
    const message = JSON.parse(String(event.data));
    if (commands.has(message.id)) { const { resolve, reject } = commands.get(message.id); commands.delete(message.id); message.error ? reject(Error(JSON.stringify(message.error))) : resolve(message.result); }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails);
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') errors.push(message.params.args.map(a => a.value ?? a.description));
  });
  const command = (method, params = {}) => new Promise((resolve, reject) => { const id = ++next; commands.set(id, { resolve, reject }); socket.send(JSON.stringify({ id, method, params })); });
  await command('Runtime.enable'); await command('Page.enable');
  const ev = expression => evaluate(socket, ++next, expression, { timeoutMs: 120000, signal: abort.signal });
  const pause = () => new Promise(resolve => setTimeout(resolve, 250));
  const STAGE_BUDGET_MS = 900000;
  const ready = async () => {
    const until = Date.now() + STAGE_BUDGET_MS;
    while (Date.now() < until) {
      const state = await ev('document.querySelector("#result")?.textContent').catch(error => { if (/context/i.test(String(error))) return undefined; throw error; });
      if (state?.startsWith('FAIL')) throw Error(state);
      if (state === 'READY') return;
      await pause();
    }
    throw Error('Editor readiness timeout');
  };
  const run = async (filename, name) => {
    const script = await readFile(join(packet, filename), 'utf8');
    await ev(`window.scatterDone=false;window.scatterError=null;window.scatterCaptures={};window.scatterStage=null;void (${script}).then(result=>{window.scatterResult=result;window.scatterDone=true},error=>{window.scatterError=String(error?.stack??error);window.scatterDone=true});`);
    const until = Date.now() + 4 * STAGE_BUDGET_MS;
    let stageKey = null, stageSince = Date.now();
    while (Date.now() < until) {
      const state = await ev('({done:window.scatterDone,error:window.scatterError,stage:window.scatterStage,captures:window.scatterCaptures,progress:(window.moundsProgress??[]).at(-1)?.s??null})');
      if (state.error) throw Error(state.error);
      const key = JSON.stringify([state.stage, Object.keys(state.captures ?? {}).length, state.progress]);
      if (key !== stageKey) { stageKey = key; stageSince = Date.now(); }
      else if (Date.now() - stageSince > STAGE_BUDGET_MS) throw Error(name + ' stage exceeded the 900 s budget: ' + key);
      if (state.stage?.name && !state.captures[state.stage.name]) {
        if (!/^[a-z0-9-]+$/.test(state.stage.name)) throw Error('Invalid screenshot name');
        const image = await command('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
        await writeFile(join(output, state.stage.name + '.png'), Buffer.from(image.data, 'base64'));
        await ev(`window.scatterCaptures[${JSON.stringify(state.stage.name)}]=true`);
      }
      if (state.done) {
        const result = await ev('window.scatterResult');
        await writeFile(join(output, name + '.json'), JSON.stringify(result, null, 2) + '\n');
        return result;
      }
      await pause();
    }
    throw Error(name + ' timed out; progress=' + JSON.stringify(await ev('window.moundsProgress??null').catch(e => String(e))));
  };
  await ready();
  const config = await readFile(join(packet, 'config.json'), 'utf8');
  await ev(`window.moundsConfig=${config};`);
  const loaded = await run('check.js', 'mission-states-proof');
  // See-through analysis (v3) of the editor's own frames rendered with a magenta background (check.js probeShot):
  // a magenta pixel counts only if its camera ray crosses the site's cap footprint on the ground plane, or if it falls on a
  // pixel the pit/well owns in the first-hit mask. Magenta elsewhere (off-map void behind other assets) is reported only.
  const { decode } = await import(pathToFileURL(join(manifest.root, 'level-editor/app/node_modules/fast-png/lib/index.js')).href);
  const mul = (m, v) => [0, 1, 2, 3].map(r => m[r] * v[0] + m[4 + r] * v[1] + m[8 + r] * v[2] + m[12 + r] * v[3]);
  const unproject = (cam, x, y, z) => { const a = mul(cam.world, mul(cam.projectionInverse, [x, y, z, 1])); return [a[0] / a[3], a[1] / a[3], a[2] / a[3]]; };
  const probeRows = [];
  for (const p of loaded.evidence.probes) {
    const img = decode(await readFile(join(output, p.capture + '.png'))), ch = img.channels, W = img.width, d = p.dpr;
    const own = decode(Buffer.from(p.owner.dataURL.split(',')[1], 'base64')), och = own.channels;
    const [cl, ct, cw, chh] = p.canvas, F = p.footprint, ax = F.axis, oth = [0, 1, 2].filter(k => k !== ax);
    const x0 = Math.max(0, Math.floor(p.rect[0] * d)), y0 = Math.max(0, Math.floor(p.rect[1] * d)), x1 = Math.min(W, Math.ceil(p.rect[2] * d)), y1 = Math.min(img.height, Math.ceil(p.rect[3] * d));
    let magenta = 0, through = 0, owned = 0, ownedMagenta = 0, other = 0, offMap = 0; const samples = [];
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
      const cssx = x / d, cssy = y / d, ox = Math.floor((cssx - cl) / cw * own.width), oy = Math.floor((cssy - ct) / chh * own.height);
      // v5: York-v8 interior first-hit ownership - the owner-mask pixel AND its 8 neighbours must be owned, so a
      // one-pixel registration offset between the owner mask (drawing buffer) and the screenshot (CSS x DPR) at the pit or
      // well silhouette cannot attribute adjacent void to the pit.
      const ownedAt = (xx, yy) => xx >= 0 && yy >= 0 && xx < own.width && yy < own.height && own.data[(yy * own.width + xx) * och] > 127;
      const isOwned = [-1, 0, 1].every((dy) => [-1, 0, 1].every((dx) => ownedAt(ox + dx, oy + dy)));
      if (isOwned) owned++;
      const i = (y * W + x) * ch; if (!(img.data[i] > 245 && img.data[i + 1] < 12 && img.data[i + 2] > 245)) continue;
      magenta++;
      const nx = (cssx + 0.5 / d - cl) / cw * 2 - 1, ny = 1 - (cssy + 0.5 / d - ct) / chh * 2;
      const a = unproject(p.camera, nx, ny, -1), b = unproject(p.camera, nx, ny, 1), t = (F.plane - a[ax]) / (b[ax] - a[ax]);
      const g = [0, 1, 2].map(k => a[k] + t * (b[k] - a[k]));
      const inFoot = t >= 0 && oth.every(k => g[k] >= F.min[k] && g[k] <= F.max[k]);
      // v5: a ray that crosses the ground plane OUTSIDE the map rectangle has come from beyond the map edge: off-map void
      // (or, at the very edge, geometry below the terrain seen past the edge), never a ray through the cut.
      const inMap = t >= 0 && g[oth[0]] >= p.map.min[0] && g[oth[0]] <= p.map.max[0] && g[oth[1]] >= p.map.min[1] && g[oth[1]] <= p.map.max[1];
      const gx = g[oth[0]], gz = g[oth[1]];
      const ownedCount = isOwned && inMap;
      if (inFoot) through++; if (ownedCount) ownedMagenta++; if (!inFoot && !ownedCount) other++; if (!inMap) offMap++;
      if ((inFoot || isOwned) && samples.length < 20) samples.push({ x, y, ground: [gx, gz], owned_interior: isOwned, in_map: inMap, counted: inFoot || ownedCount });
    }
    probeRows.push({ capture: p.capture, site: p.site, window_px: (x1 - x0) * (y1 - y0), owned_px: owned, magenta_px: magenta, see_through_px: through + ownedMagenta, through_cap_footprint_px: through, magenta_on_owned_px: ownedMagenta, magenta_elsewhere_px: other, magenta_off_map_px: offMap, samples });
  }
  await writeFile(join(output, 'see-through.json'), JSON.stringify(probeRows, null, 2) + '\n');
  // v4: a view where the pit/well owns < MIN_OWNED px of the window is NOT_OBSERVABLE (occluded by other assets, e.g. a
  // canopy) and is recorded, not failed. Every OBSERVED view must count 0 see-through; per site the game camera view must be
  // observed and at least MIN_OBSERVED observed views must exist in total, else the site is not proven.
  const MIN_OWNED = 50, MIN_OBSERVED = 5;
  for (const r of probeRows) r.status = r.owned_px >= MIN_OWNED && r.window_px >= 1000 ? (r.through_cap_footprint_px + r.magenta_on_owned_px === 0 ? 'OBSERVED_SEALED' : 'OBSERVED_SEE_THROUGH') : 'NOT_OBSERVABLE';
  const sites = {};
  for (const r of probeRows) { const s = (sites[r.site] ??= { site: r.site, observed: 0, not_observable: [], see_through: [], game_observed: false });
    if (r.status === 'NOT_OBSERVABLE') s.not_observable.push(r.capture); else { s.observed++; if (/-game-probe$/.test(r.capture)) s.game_observed = true; }
    if (r.status === 'OBSERVED_SEE_THROUGH') s.see_through.push(r.capture); }
  for (const s of Object.values(sites)) s.proven = s.see_through.length === 0 && s.game_observed && s.observed >= MIN_OBSERVED;
  await writeFile(join(output, 'see-through-sites.json'), JSON.stringify({ min_owned_px: MIN_OWNED, min_observed_views: MIN_OBSERVED, sites: Object.values(sites) }, null, 2) + '\n');
  const bad = Object.values(sites).filter(s => !s.proven);
  if (Object.keys(sites).length !== JSON.parse(config).closeups.length) throw Error('See-through probe: not every close-up site was probed: ' + JSON.stringify(Object.keys(sites)));
  if (!probeRows.length || bad.length) throw Error('See-through probe: sites not proven: ' + JSON.stringify(bad.length ? bad : 'no probes'));
  if (loaded.status !== 'MISSION_STATES_PLAYED_AND_SAVED_RELOAD_PENDING') throw Error('Load/save proof incomplete');
  await ev('sessionStorage.setItem("mounds-reopen","true")');
  await command('Page.reload'); await ready();
  await ev(`window.moundsConfig=${config};window.moundsReloadExpectation=${JSON.stringify(loaded.evidence.reloadExpectation)};`);
  const reload = await run('reload-check.js', 'reload-proof');
  if (reload.status !== 'RELOAD_EXECUTED_PENDING_VISUAL_REVIEW') throw Error('Reload proof incomplete');
  await writeFile(join(output, 'browser-errors.json'), JSON.stringify(errors, null, 2) + '\n');
  if (errors.length) throw Error('Browser emitted errors; inspect browser-errors.json');
  const proof = { status: 'PASS_INSTALLED_C3_HOLES_CLOSEUPS_NO_SEE_THROUGH_SAVE_RELOAD', rows: JSON.parse(config).rows.length,
    checks: [...loaded.checks, ...reload.checks], seethrough: probeRows, captures: [...loaded.evidence.captures, ...reload.captures], fetched: loaded.evidence.http,
    canonical_library: manifest.library, save_reload: true, disposable_profile_only: true, whole_map_complete: false, visual_review_pending: true };
  await writeFile(join(output, 'proof.json'), JSON.stringify(proof, null, 2) + '\n');
  console.log(proof.status);
} catch (error) {
  await writeFile(join(output, 'failure.json'), JSON.stringify({ status: 'FAIL', error: String(error?.stack ?? error) }, null, 2) + '\n');
  throw error;
} finally {
  if (socket?.readyState === WebSocket.OPEN) socket.close();
  chrome.kill('SIGTERM');
  await Promise.race([exited, new Promise(resolve => setTimeout(resolve, 5000))]);
  if (!closed) { chrome.kill('SIGKILL'); await exited; }
  await rm(profile, { recursive: true, force: true });
  process.removeListener('SIGTERM', stop); process.removeListener('SIGINT', stop);
}

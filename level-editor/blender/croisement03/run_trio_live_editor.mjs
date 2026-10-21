/** Root-admitted normal editor interaction and automatic clock acceptance. */
import { spawn } from 'node:child_process';
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
const packet = process.env.TEST_PACKET;
const manifest = JSON.parse(await readFile(join(packet, 'manifest.json'), 'utf8'));
const { chromeEndpoint, socketOpen, evaluate } = await import(pathToFileURL(join(manifest.root, 'level-editor/app/tests/cdp.mjs')).href);
const profile = await mkdtemp(join(process.env.PROFILE_PARENT, 'c3-trio-'));
const output = process.env.TEST_ARTIFACT_DIR;
await mkdir(output, { recursive: true });
const chrome = spawn(process.env.CHROME ?? 'chromium', ['--headless', '--window-size=1440,900', '--no-sandbox', '--disable-dev-shm-usage', '--disable-background-networking', '--disk-cache-size=10485760', '--media-cache-size=1048576', '--disable-gpu-shader-disk-cache', '--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--remote-debugging-port=0', `--user-data-dir=${profile}`, `${process.argv[2]}/@fs/${packet}/index.html`], { stdio: ['ignore', 'ignore', 'pipe'] });
const abort = new AbortController();
let socket, next = 0, closed = false;
const exited = new Promise(resolve => chrome.once('close', () => { closed = true; resolve(); }));
const stop = () => { abort.abort(new Error('Interrupted')); chrome.kill('SIGTERM'); };
process.on('SIGTERM', stop); process.on('SIGINT', stop);
const checks = [];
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
  const ev = expression => evaluate(socket, ++next, expression, { timeoutMs: 30000, signal: abort.signal });
  const pause = () => new Promise(resolve => setTimeout(resolve, 250));
  const ready = async () => {
    const until = Date.now() + 180000;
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
    const until = Date.now() + 240000;
    while (Date.now() < until) {
      const state = await ev('({done:window.scatterDone,error:window.scatterError,stage:window.scatterStage,captures:window.scatterCaptures})');
      if (state.error) throw Error(state.error);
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
    throw Error(name + ' timed out');
  };
  await ready();
  const config = await readFile(join(packet, 'config.json'), 'utf8');
  await ev(`window.c3InteractionConfig=${config};`);
  await ev('Promise.all(window.observedPublicationPending).then(()=>{const row=window.observedPublicationResponses.find(r=>r.path==="/library/3d-assets/index.json");if(!row)throw Error("Missing actual installed catalog response");window.c3InteractionConfig.catalog_sha256=row.sha256;})');
  const clock = await run('automatic-clock-check.js', 'automatic-clock-proof');
  if (clock.status !== 'PASS_INSTALLED_TRIO_AUTOMATIC_SOURCE_CLOCKS') throw Error('Automatic clock proof incomplete');
  const interactions = await run('check.js', 'interaction-proof');
  if (interactions.status !== 'EDITOR_INTERACTIONS_EXECUTED_RELOAD_PENDING') throw Error('Interaction proof incomplete');
  const saved = interactions.evidence.reloadExpectation;
  await ev('sessionStorage.setItem("tree01-reopen","true")');
  await command('Page.reload'); await ready();
  await ev(`window.c3InteractionReloadExpectation=${JSON.stringify(saved)};`);
  const reload = await run('reload-check.js', 'reload-proof');
  if (reload.status !== 'RELOAD_EXECUTED_PENDING_VISUAL_REVIEW') throw Error('Reload proof incomplete');
  await writeFile(join(output, 'browser-errors.json'), JSON.stringify(errors, null, 2) + '\n');
  if (errors.length) throw Error('Browser emitted errors; inspect browser-errors.json');
  checks.push(...interactions.checks, ...reload.checks);
  const proof = { status: 'PASS_INSTALLED_TRIO_EDITOR_INTERACTIONS_AND_AUTOMATIC_98_SOURCE_PHASES', automatic_missions: clock.missions.length, source_phases: clock.missions.reduce((n, r) => n + r.phases.length, 0), checks, canonical_library: manifest.library, fixture_installed_clock_bindings: false, disposable_profile_only: true, whole_map_complete: false, visual_review_pending: true };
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

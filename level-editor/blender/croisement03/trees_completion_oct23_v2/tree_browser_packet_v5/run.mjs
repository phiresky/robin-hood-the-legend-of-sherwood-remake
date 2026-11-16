/** Root-admitted normal-editor proof of the installed C3 Tree02-09 publication: load, per-tree close-ups, palette insertion, Save, page reload (v8 conventions; 900 s stage budget). */
import { spawn } from 'node:child_process';
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
const packet = process.env.TEST_PACKET;
const manifest = JSON.parse(await readFile(join(packet, 'manifest.json'), 'utf8'));
const { chromeEndpoint, socketOpen, evaluate } = await import(pathToFileURL(join(manifest.root, 'level-editor/app/tests/cdp.mjs')).href);
const profile = await mkdtemp(join(process.env.PROFILE_PARENT, 'c03-trees-'));
const output = process.env.TEST_ARTIFACT_DIR;
await mkdir(output, { recursive: true });
const chrome = spawn(process.env.CHROME ?? 'chromium', ['--headless', '--window-size=1440,900', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows', '--no-sandbox', '--disable-dev-shm-usage', '--disable-background-networking', '--disk-cache-size=10485760', '--media-cache-size=1048576', '--disable-gpu-shader-disk-cache', '--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--remote-debugging-port=0', `--user-data-dir=${profile}`, `${process.argv[2]}/@fs/${packet}/index.html`], { stdio: ['ignore', 'ignore', 'pipe'] });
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
    const until = Date.now() + 600000;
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
    const until = Date.now() + 4 * 900000; let stageKey = null, stageSince = Date.now();
    while (Date.now() < until) {
      const state = await ev('({done:window.scatterDone,error:window.scatterError,stage:window.scatterStage,captures:window.scatterCaptures})');
      if (state.error) throw Error(state.error);
      const key = JSON.stringify([state.stage, Object.keys(state.captures ?? {}).length]);
      if (key !== stageKey) { stageKey = key; stageSince = Date.now(); } else if (Date.now() - stageSince > 900000) throw Error(name + ' stage exceeded the 900 s budget: ' + key);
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
  await ev(`window.c03TreesConfig=${config};`);
  const result = await run('check.js', 'interaction-proof');
  if (result.status !== 'LOAD_CLOSEUPS_INSERT_SAVE_EXECUTED_PENDING_RELOAD') throw Error('Interaction proof incomplete');
  await ev('sessionStorage.setItem("c03-trees-reopen","true")');  // reopen the saved "(Modified)" document (C1 packet convention)
  await command('Page.reload'); await ready();
  await ev(`window.c03TreesConfig=${config};window.c03TreesReloadExpectation=${JSON.stringify(result.evidence.reloadExpectation)};`);
  const reload = await run('reload-check.js', 'reload-proof');
  if (reload.status !== 'RELOAD_EXECUTED_PENDING_VISUAL_REVIEW') throw Error('Reload proof incomplete');
  await writeFile(join(output, 'browser-errors.json'), JSON.stringify(errors, null, 2) + '\n');
  if (errors.length) throw Error('Browser emitted errors; inspect browser-errors.json');
  checks.push(...result.checks, ...reload.checks);
  const proof = { status: 'PASS_C03_TREES02_09_NORMAL_EDITOR_SAVE_RELOAD', checks: checks.length, failed: checks.filter(c => !c.pass).length, captures: [...result.evidence.captures, ...reload.captures], triangles: result.evidence.triangles, inserted: result.evidence.inserted, canonical_library: manifest.library, fixture_bindings: false, disposable_profile_only: true, whole_map_complete: false, visual_review_pending: true };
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

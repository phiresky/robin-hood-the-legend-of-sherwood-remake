// Offline editor-loader check of the Crossings03 hidden-archer02 cover mission states (copy of the installed sibling's
// archer-publication-v1/validate_installed.mjs; archer02 rows carry no static_replacements), through the EDITOR'S OWN code path
// (no browser): for every row in plan.index_rows_added the State preview path is replayed on a filesystem library
// handle - loadMissionStateCatalog(root, 'Croisement03', mission) must list the row, loadMissionStatePreview(root, entry)
// must accept it (catalog parse, pinned contract / mission / level bytes, validateStateDelivery, explicit local-origin
// placement, verifyNativePresentationSource) - and then, exactly as StateDelivery.set does, every physical endpoint
// binding (physicalFamilyEndpoints: initial, applied, the 3 native-patch-model-frames) is loaded with the editor's
// SceneAssetLoader (pinned sha256, selectGlbScene, three.js GLTFLoader with the editor's material/texture sharing) and
// captureLoadedStateAppearance must be empty (endpoint-only models). Each loaded model must be the approved one: two
// double-sided MASK (alphaTest 0.5) unlit materials (front native, back B) with nearest-filtered textures, the expected
// triangle count, and every native frame/profile pin of the contract must match. archer01 rows must carry the approved
// south-path placeholder static_replacements (validateStaticReplacementRows) in both endpoints.
// Node shims: a filesystem FileSystemDirectoryHandle; texture images are not decoded (TextureLoader/ImageBitmapLoader stubs).
// Usage: node validate_installed.mjs <library> <plan.json> <out.json>     (also run on a simulated installed library)
import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash } from 'node:crypto';
const LE = process.env.C3_TERMINAL_EDITOR_ROOT ?? path.dirname(process.argv[2]);
const overrides=process.env.C3_TERMINAL_VALIDATION_OVERRIDES?JSON.parse(await fs.readFile(process.env.C3_TERMINAL_VALIDATION_OVERRIDES,'utf8')):{};
const readBuffer=p=>fs.readFile(overrides[p]??p);
import { pathToFileURL } from 'node:url';
// same module instance as the editor's own `import "three"` (pnpm symlink resolved), so the ImageBitmapLoader stub applies
const THREE = await import(pathToFileURL(await fs.realpath(LE + '/app/node_modules/three/build/three.module.js')).href);
globalThis.self ??= globalThis;
const stub = { width: 1, height: 1, close() {} };
globalThis.createImageBitmap = async () => stub;
THREE.ImageBitmapLoader.prototype.load = function (url, onLoad) { setTimeout(() => onLoad?.(stub), 0); return stub; };
// The editor's createGltfLoader replaces the parser's texture loader with a TextureLoader (HTML images): stub it too.
THREE.TextureLoader.prototype.load = function (url, onLoad) { const t = new THREE.Texture(); t.image = stub; setTimeout(() => onLoad?.(t), 0); return t; };
const fileLike = (b, name) => ({ name, size: b.byteLength, type: '', lastModified: 0,
  arrayBuffer: async () => (b.byteOffset === 0 && b.byteLength === b.buffer.byteLength ? b.buffer : b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)),
  text: async () => b.toString('utf8'), bytes: async () => new Uint8Array(b.buffer, b.byteOffset, b.byteLength) });
const handle = (dir) => ({
  kind: 'directory', name: path.basename(dir),
  async getDirectoryHandle(name) { const p = path.join(dir, name); const s = await fs.stat(p).catch(() => null); if (!s?.isDirectory()) throw new DOMException(p, 'NotFoundError'); return handle(p); },
  async getFileHandle(name) { const p = path.join(dir, name); const s = await fs.stat(p).catch(() => null); if (!s?.isFile()) throw new DOMException(p, 'NotFoundError');
    return { kind: 'file', name, getFile: async () => fileLike(await readBuffer(p), name) }; },
  async *entries() { for (const e of await fs.readdir(dir, { withFileTypes: true })) { const s = await fs.stat(path.join(dir, e.name)); yield [e.name, s.isDirectory() ? handle(path.join(dir, e.name)) : { kind: 'file', name: e.name }]; } },
  async *values() { for await (const [, v] of this.entries()) yield v; },
});
const { loadMissionStateCatalog, loadMissionStatePreview } = await import(LE + '/app/src/mission-state-catalog.ts');
const { SceneAssetLoader, captureLoadedStateAppearance } = await import(LE + '/app/src/scene-assets.ts');
const { physicalFamilyEndpoints, physicalEndpointSources, physicalPatchPose, validateStaticReplacementRows } = await import(LE + '/shared/src/state-delivery.ts');
const [library, planFile, outFile] = process.argv.slice(2);
const sha = (b) => createHash('sha256').update(b).digest('hex');
const plan = JSON.parse(await fs.readFile(planFile, 'utf8'));
const expectModels = plan.models;  // {library path: {sha256, triangles, family, state}}
const root = handle(path.resolve(library));
const index = JSON.parse((await readBuffer(`${library}/mission-states/index.json`)).toString('utf8'));
const ids = new Set(); for (const e of index.entries) { if (ids.has(e.id)) throw new Error('duplicate index id ' + e.id); ids.add(e.id); }
const rows = [], models = new Map();
for (const id of plan.index_rows_added) {
  const listed = (await loadMissionStateCatalog(root, 'Croisement03', id.match(/-mission-(.+)-patch-/)[1])).filter((e) => e.id === id);
  if (listed.length !== 1) throw new Error('catalog does not list ' + id);
  const entry = listed[0];
  const preview = await loadMissionStatePreview(root, entry);
  if (preview.kind !== 'transition') throw new Error('not a transition preview ' + id);
  const contract = preview.contract; if (contract.families.length !== 1) throw new Error('family count ' + id);
  const fam = contract.families[0], motion = fam.physical.motion;
  if (motion?.kind !== 'native-patch-model-frames' || motion.model_frames.length !== 3 || motion.patch_id !== fam.patch_ids[0]) throw new Error('motion shape ' + id);
  
  const native=contract.native.patch_states.find(p=>p.id===fam.patch_ids[0]);
  const rawMission=JSON.parse((await readBuffer(`${library}/${entry.mission_data.path}`)).toString('utf8'));
  const rawPatch=rawMission.mission_patches[native.source.index];
  if(sha(Buffer.from(JSON.stringify(rawPatch)))!==native.source.sha256||rawPatch.end_animation_valid!==false||!rawPatch.definitive||native.final.length!==0)throw Error('Raw terminal provenance differs '+id);
  if(physicalEndpointSources(fam.physical.applied).length!==0)throw Error('Applied cover must be absent '+id);
  const profile=JSON.parse((await readBuffer(`${library}/${native.profile.path}`)).toString('utf8'));
  if(profile.rows.some(r=>r.action==='PatchFinal'))throw Error('Unexpected final source action '+id);
  const clock=[];
  for(let tick=0;tick<=6;tick++){
    const pose=physicalPatchPose(contract,fam.id,tick);
    const bindings=physicalEndpointSources(pose.model_frame!==undefined?motion.model_frames[pose.model_frame]:fam.physical[pose.endpoint]);
    const expected=tick<5?Math.floor(tick/2):null;
    if(expected===null?bindings.length!==0:bindings.length!==1||!bindings[0].model.endsWith('/transition-'+expected+'.glb'))throw Error('Terminal clock differs '+id+' tick'+tick);
    clock.push({tick,models:bindings.map(b=>b.model)});
  }
const archer = id.match(/reviewed-(archer0\d)-cover/)[1];
  if (archer !== 'archer02') throw new Error('unexpected family ' + id);
  if (archer === 'archer01') { for (const k of ['initial', 'applied']) { if (!fam.static_replacements?.[k]?.length) throw new Error('placeholder rows missing ' + id); validateStaticReplacementRows(fam.static_replacements[k]); } }
  else if (fam.static_replacements) throw new Error('unexpected static_replacements ' + id);
  const endpoints = physicalFamilyEndpoints(fam); if (endpoints.length !== 5) throw new Error('endpoint count ' + id);
  const loader = new SceneAssetLoader(root); const loaded = [];
  for (const [i, endpoint] of endpoints.entries()) for (const binding of physicalEndpointSources(endpoint)) {
    const want = expectModels[binding.model]; if (!want || want.sha256 !== binding.model_sha256 || want.family !== archer) throw new Error('unexpected model binding ' + binding.model);
    const state = i === 0 ? 'initial' : i === 1 ? 'transition-2' : `transition-${i - 2}`; if (want.state !== state) throw new Error('endpoint/model state mismatch ' + binding.model);
    if (!binding.position || binding.position.length !== 3) throw new Error('binding position ' + binding.model);
    const asset = await loader.load(binding);
    if (captureLoadedStateAppearance(asset)) throw new Error('endpoint model carries animation ' + binding.model);
    let meshes = 0, tris = 0; const mats = new Map();
    asset.traverse((o) => { if (!o.isMesh) return; meshes++; tris += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3;
      for (const m of Array.isArray(o.material) ? o.material : [o.material]) mats.set(m.uuid, { name: m.name, side: m.side, alphaTest: m.alphaTest, transparent: m.transparent, unlit: m.type === 'MeshBasicMaterial',
        nearest: m.map ? m.map.magFilter === THREE.NearestFilter && m.map.minFilter === THREE.NearestFilter : null }); });
    const ms = [...mats.values()];
    const ok = tris === want.triangles && ms.length === 2 && ms.every((m) => m.side === THREE.DoubleSide && m.alphaTest === 0.5 && m.unlit && m.nearest === true) && ms.some((m) => /exact native/.test(m.name)) && ms.some((m) => /inferred back B/.test(m.name));
    if (!ok) throw new Error('loaded model differs from the approved model ' + binding.model + ' ' + JSON.stringify({ tris, want: want.triangles, ms }));
    models.set(binding.model, { model: binding.model, sha256: binding.model_sha256, meshes, triangles: tris, materials: ms });
    loaded.push(asset);
  }
  for (const a of loaded) a.traverse((o) => { o.geometry?.dispose?.(); });
  loader.dispose?.();
  const pins = []; const walk = (o) => { if (o && typeof o === 'object') { if (typeof o.path === 'string' && typeof o.sha256 === 'string') pins.push(o); for (const v of Object.values(o)) walk(v); } };
  walk(contract.native);
  for (const f of pins) if (sha(await fs.readFile(`${library}/${f.path}`)) !== f.sha256) throw new Error('native file ' + f.path);
  rows.push({ id, mission: entry.mission, family: archer, contract: entry.contract.path, physical_bindings_loaded: loaded.length, native_pins_checked: pins.length, static_rows: fam.static_replacements?.initial?.length ?? 0, terminal_tick: fam.body_terminal_tick, applied_absent:true, clock });
}
if (models.size !== Object.keys(expectModels).length) throw new Error('not every approved model was bound: ' + models.size);
const report = { status: 'EDITOR_LOADER_CHECK_PASS_ARCHER02_TERMINAL_CORRECTION', library: path.resolve(library), plan_sha256: sha(await fs.readFile(planFile)), rows: rows.length, models: models.size,
  method: 'editor mission-state-catalog loadMissionStateCatalog + loadMissionStatePreview, then SceneAssetLoader.load on every physicalFamilyEndpoints binding (as StateDelivery.set) and captureLoadedStateAppearance; textures not decoded',
  row_results: rows, model_results: [...models.values()] };
await fs.writeFile(outFile, JSON.stringify(report, null, 1) + '\n');
console.log(JSON.stringify({ status: report.status, rows: rows.length, models: models.size }));

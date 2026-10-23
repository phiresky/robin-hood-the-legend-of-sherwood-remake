// Offline editor-loader validation of staged mission-state contracts (no browser): every physical binding (initial,
// applied, motion model frames) is read from the staging library, its sha256 checked, passed through the editor's own
// GLB scene selection (shared/src/glb-scene.ts selectGlbScene, as SceneAssetLoader.load does) and parsed by three.js
// GLTFLoader (the editor's loader) with image decoding stubbed (node has no DOM); node/mesh/material counts are reported.
// The shared state-delivery validator and the editor's static-replacement row validator are re-run on every contract.
// Usage: node tools/loader_validate.mjs <stage-library-dir> <contracts.json> <out.json>
import { readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
const LE = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor';
const { selectGlbScene } = await import(LE + '/shared/src/glb-scene.ts');
const { validateStateDelivery, validateStaticReplacementRows, physicalFamilyEndpoints, physicalEndpointSources } = await import(LE + '/shared/src/state-delivery.ts');
const THREE = await import(LE + '/app/node_modules/three/build/three.module.js');
const { GLTFLoader } = await import(LE + '/app/node_modules/three/examples/jsm/loaders/GLTFLoader.js');
globalThis.self = globalThis; globalThis.createImageBitmap = async () => ({ width: 1, height: 1, close() {} });
const [lib, contractsFile, outFile] = process.argv.slice(2);
const sha = (b) => createHash('sha256').update(b).digest('hex');
const st = JSON.parse(await readFile(contractsFile, 'utf8')); const rows = [], seen = new Map();
const loader = new GLTFLoader();
for (const fam of Object.values(st.families)) for (const r of fam.index_rows_proposed) {
  const bytes = await readFile(`${lib}/${r.contract.path}`); if (sha(bytes) !== r.contract.sha256) throw Error('contract sha ' + r.id);
  const c = JSON.parse(bytes); validateStateDelivery(c);
  const f = c.families[0]; if (f.static_replacements) for (const k of ['initial', 'applied']) validateStaticReplacementRows(f.static_replacements[k]);
  const binds = [...physicalFamilyEndpoints(f).flatMap(physicalEndpointSources), ...(f.physical.motion?.model_frames ?? []).flat()];
  for (const b of binds) {
    if (!seen.has(b.model)) {
      const mb = await readFile(`${lib}/${b.model}`); if (sha(mb) !== b.model_sha256) throw Error('model sha ' + b.model);
      const sel = selectGlbScene(mb.buffer.slice(mb.byteOffset, mb.byteOffset + mb.byteLength), b.model_scene);
      const gltf = await new Promise((res, rej) => loader.parse(sel, '', res, rej));
      let meshes = 0, mats = new Set(), tris = 0; gltf.scene.traverse((o) => { if (o.isMesh) { meshes++; (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => mats.add(m.name + ':' + m.side + ':' + m.alphaTest)); tris += (o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count) / 3; } });
      seen.set(b.model, { model: b.model, meshes, materials: [...mats], triangles: tris, double_sided: [...mats].every((m) => m.split(':').at(-2) === String(THREE.DoubleSide)) });
    }
  }
  rows.push({ id: r.id, contract: r.contract.path, bindings: binds.length, static_rows: f.static_replacements?.initial?.length ?? 0, motion: f.physical.motion?.kind ?? null });
}
await writeFile(outFile, JSON.stringify({ status: 'OFFLINE_EDITOR_LOADER_VALIDATION_PASS', contracts: rows.length, models: [...seen.values()], rows }, null, 1) + '\n');
console.log('loader validation PASS', rows.length, 'contracts', seen.size, 'models', [...seen.values()].map((m) => m.meshes + 'm/' + m.triangles + 't/' + (m.double_sided ? 'DS' : 'single')).join(' '));

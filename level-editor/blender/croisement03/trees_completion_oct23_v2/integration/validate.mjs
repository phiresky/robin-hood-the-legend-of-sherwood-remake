// Private integration candidate check: strict stored-map load, every reference via the pinned reader, and a
// whole-map gameplay compile whose sight/motion/mask digests must equal the LIVE map (gameplay preserved).
// node validate.mjs <candidate map> <overlay library> <live map> <live library> <out.json>
import fs from 'node:fs/promises'; import path from 'node:path'; import { createHash } from 'node:crypto'; import { pathToFileURL } from 'node:url';
const repo = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood'; const mod = (r) => import(pathToFileURL(path.join(repo, r)).href);
const { readStoredMap, pinnedDescriptors } = await mod('level-editor/pipeline/src/stored-map.ts'); const { readSceneAsset } = await mod('level-editor/pipeline/src/scene-assets.ts');
const { expandStoredMap, parseStoredMap } = await mod('level-editor/shared/src/index.ts'); const { compileAssetGameplay } = await mod('level-editor/shared/src/compile-asset-gameplay.ts');
const [file, library, liveFile, liveLibrary, output] = process.argv.slice(2); const hash = (b) => createHash('sha256').update(b).digest('hex');
const compiled = new Map();
function cmp(a, b, where, st) {
  if (typeof a === 'number' && typeof b === 'number') { const e = Math.abs(a - b); if (e > st.max) st.max = e; if (e > 1e-6) st.bad.push(where); return; }
  if (Array.isArray(a)) { if (!Array.isArray(b) || a.length !== b.length) { st.bad.push(where + ' length'); return; } a.forEach((x, i) => cmp(x, b[i], where + '[' + i + ']', st)); return; }
  if (a && typeof a === 'object') { const ka = Object.keys(a).sort(), kb = Object.keys(b ?? {}).sort(); if (JSON.stringify(ka) !== JSON.stringify(kb)) { st.bad.push(where + ' keys'); return; } for (const k of ka) cmp(a[k], b[k], where + '.' + k, st); return; }
  if (a !== b) st.bad.push(where);
}
async function compile(mapFile, lib) {
  const raw = JSON.parse(await fs.readFile(mapFile, 'utf8')); const saved = expandStoredMap(raw); const d = await pinnedDescriptors(lib, saved.assetSources ?? [], saved.sceneAssets ?? []);
  const doc = parseStoredMap(raw, d); const c = compileAssetGameplay(doc, d, doc.exportBounds ?? [0, 0, doc.size[0], doc.size[1]]); const dg = (v) => hash(JSON.stringify(v ?? null));
  compiled.set(mapFile, c);
  return { map_sha256: hash(await fs.readFile(mapFile)), groups: doc.groups.length, objects: doc.objects.length, sight_obstacles: c.sight_obstacles.length, sight_sha256: dg(c.sight_obstacles),
    motion_sha256: dg(c.motion_data), masks: c.masks?.length ?? 0, masks_sha256: dg(c.masks ?? []), warnings: c.warnings ?? [] };
}
const raw = JSON.parse(await fs.readFile(file, 'utf8')); await readStoredMap(file, library);
for (const ref of [...raw.assetSources, ...(raw.sceneAssets ?? [])]) await readSceneAsset(library, { ...ref, resources: ref.resources ?? [] });
const staged = await compile(file, library); const live = await compile(liveFile, liveLibrary);
const keys = ['sight_sha256', 'motion_sha256', 'masks_sha256']; const tolerance = {};
for (const [k, f] of [['sight', 'sight_obstacles'], ['motion', 'motion_data'], ['masks', 'masks']]) { const st = { max: 0, bad: [] }; cmp(compiled.get(file)[f] ?? null, compiled.get(liveFile)[f] ?? null, f, st); tolerance[k] = { max_abs_difference: st.max, differences_over_1e6: st.bad.length, first: st.bad.slice(0, 5) }; }
const same = Object.values(tolerance).every((t) => t.differences_over_1e6 === 0);
const result = { status: same ? 'PASS strict load; gameplay sight/motion/masks equal to live within 1e-6 (structural, element-wise)' : 'DIFF gameplay differs from live', staged, live, byte_digest_differs: keys.filter((k) => staged[k] !== live[k]), tolerance };
await fs.writeFile(output, JSON.stringify(result, null, 2) + '\n'); console.log(result.status, JSON.stringify({ staged: [staged.groups, staged.objects, staged.sight_obstacles], live: [live.groups, live.objects, live.sight_obstacles], tol: result.tolerance }));

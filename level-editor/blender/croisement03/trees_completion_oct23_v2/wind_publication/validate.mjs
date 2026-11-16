// Strict validation for the native canopy binding publication (adapted from wood-owners validate.mjs):
// normal stored-map load of croisement03, every map reference through the pinned scene-asset reader
// (descriptor + model + every resource pin), parse of the 7 new descriptors with their index rows, and a
// strict whole-map gameplay compile whose sight/motion/mask digests must equal the LIVE map's.
// node --max-old-space-size=4096 validate.mjs <map> <library> <live-map> <live-library> <output.json>
import fs from 'node:fs/promises'; import path from 'node:path'; import { createHash } from 'node:crypto'; import { pathToFileURL } from 'node:url';
const repo = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood';
const mod = (rel) => import(pathToFileURL(path.join(repo, rel)).href);
const { readStoredMap, pinnedDescriptors } = await mod('level-editor/pipeline/src/stored-map.ts');
const { readSceneAsset } = await mod('level-editor/pipeline/src/scene-assets.ts');
const { expandStoredMap, parseStoredMap } = await mod('level-editor/shared/src/index.ts');
const { validateAssetGameplay } = await mod('level-editor/shared/src/asset-gameplay.ts');
const { compileAssetGameplay } = await mod('level-editor/shared/src/compile-asset-gameplay.ts');
const [file, library, liveFile, liveLibrary, output] = process.argv.slice(2);
const hash = (b) => createHash('sha256').update(b).digest('hex'); const fail = (m) => { throw new Error(m); };
const IDS = ['01', '02', '03', '04', '07', '08', '09'].map((n) => 'croisement03-native-arbre' + n);
async function compile(mapFile, lib) {
  const raw = JSON.parse(await fs.readFile(mapFile, 'utf8')); const saved = expandStoredMap(raw);
  const descriptors = await pinnedDescriptors(lib, saved.assetSources ?? [], saved.sceneAssets ?? []);
  const document = parseStoredMap(raw, descriptors); const bounds = document.exportBounds ?? [0, 0, document.size[0], document.size[1]];
  const compiled = compileAssetGameplay(document, descriptors, bounds); const digest = (v) => hash(JSON.stringify(v ?? null));
  return { map_sha256: hash(await fs.readFile(mapFile)), groups: document.groups?.length, objects: document.objects?.length,
    sight_obstacles: compiled.sight_obstacles.length, sight_sha256: digest(compiled.sight_obstacles), motion_sha256: digest(compiled.motion_data),
    masks: compiled.masks?.length ?? 0, masks_sha256: digest(compiled.masks ?? []), animations: compiled.animations?.length ?? null,
    animations_sha256: digest(compiled.animations ?? null), warnings: compiled.warnings ?? [] };
}
const raw = JSON.parse(await fs.readFile(file, 'utf8')); await readStoredMap(file, library);
for (const ref of [...raw.assetSources, ...(raw.sceneAssets ?? [])]) await readSceneAsset(library, { ...ref, resources: ref.resources ?? [] });
const index = JSON.parse(await fs.readFile(path.join(library, '3d-assets/index.json'), 'utf8')); const rows = [];
for (const id of IDS) {
  const row = index.assets.filter((e) => e.id === id); if (row.length !== 1) fail('index row ' + id);
  const ref = raw.assetSources.filter((r) => r.id === id); if (ref.length !== 1) fail('map ref ' + id);
  const place = raw.placements.filter((p) => p.assets.includes(id)); if (place.length !== 1) fail('placement ' + id);
  const descriptor = JSON.parse(await fs.readFile(path.join(library, ref[0].descriptor), 'utf8'));
  validateAssetGameplay(descriptor.gameplay, descriptor);
  if (row[0].descriptor_sha256 !== ref[0].descriptor_sha256) fail('row/ref pin ' + id);
  const anim = descriptor.gameplay.animations; if (anim.length !== 1) fail('animation count ' + id);
  for (const r of ref[0].resources) if (hash(await fs.readFile(path.join(library, r.path))) !== r.sha256) fail('resource ' + r.path);
  rows.push({ id, descriptor_sha256: ref[0].descriptor_sha256, model_sha256: ref[0].model_sha256, resources: ref[0].resources.length, transform: place[0].transform, profile: anim[0].profile });
}
const staged = await compile(file, library); const live = await compile(liveFile, liveLibrary);
const same = ['sight_sha256', 'motion_sha256', 'masks_sha256'].every((k) => staged[k] === live[k]);
const result = { status: same ? 'PASS strict load, pinned references, 7 new bindings; gameplay sight/motion/masks identical to live' : 'FAIL gameplay digest changed',
  rows, staged, live, gameplay_identical_to_live: same };
await fs.writeFile(output, JSON.stringify(result, null, 2) + '\n'); console.log(result.status, JSON.stringify({ staged_animations: staged.animations, live_animations: live.animations }));
if (!same) process.exit(2);

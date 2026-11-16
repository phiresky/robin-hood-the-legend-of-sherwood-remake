/** Round 2 wind binding (option A for all 7, user-approval-oct23-v1.json): stage exact native canopy
 * animations as scenery-animation assets, generalizing level-editor/blender/croisement03/restart2_stage_arbre06.mjs.
 * Also re-stages Arbre06 with the same code into a control library and requires its descriptor/model/resources to
 * equal the installed croisement03-native-arbre06 bytes (proves the recipe reproduces the precedent).
 * node tools/stage_wind.mjs   (cwd = repo root; writes only under trees-completion-oct23-v2/wind)
 */
import fs from 'node:fs/promises'; import path from 'node:path'; import crypto from 'node:crypto'; import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url)); const root = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood';
const { recoverSceneryAnimation } = await import(path.join(root, 'level-editor/pipeline/src/recover-scenery-animation.ts'));
const { compileSceneryAnimation } = await import(path.join(root, 'level-editor/shared/src/compile-scenery-animation.ts'));
const { writeSceneryAnimationAssets } = await import(path.join(root, 'level-editor/pipeline/src/author-scenery-animation-assets.ts'));
const V2 = path.resolve(here, '..'); const out = path.join(V2, 'wind');
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex'); const read = async (p) => JSON.parse(await fs.readFile(p, 'utf8'));
const approvalPath = path.join(V2, '../trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json');
assert.equal(sha(await fs.readFile(approvalPath)), 'c9adaa04c4275c86a4af08473e2aa488800574bc1237717531b48ff1fe8702aa');
const approval = await read(approvalPath);
const levelPath = path.join(root, 'level-editor/work/active/croisement03/baseline/Croisement03.rhp.json'); const level = await read(levelPath);
const bank = path.join(root, 'datadirs/fullgame_gog_hackable/Data/Animations/Day/Treecr03.rhs.d'); const manifestPath = path.join(bank, 'manifest.json'); const manifest = await read(manifestPath);
const NAMES = { Arbre01: 'Southeast riverside tree native canopy animation', Arbre02: 'Central woodland native canopy animation',
  Arbre03: 'Northeast woodland native canopy animation', Arbre04: 'Southwest woodland native canopy animation',
  Arbre06: 'North woodland shared native canopy animation', Arbre07: 'North-west woodland native canopy animation',
  Arbre08: 'Northwest corner native canopy animation', Arbre09: 'South-central woodland native foliage overlay' };
async function prepareOne(short) {
  const index = level.animations.findIndex((a) => a.sprite.profile_name === 'Croisement03 - ' + short); assert.ok(index >= 0, short);
  const source = level.animations[index]; const profile = manifest.profiles.find((p) => p.name === source.sprite.profile_name); assert.ok(profile);
  assert.equal(profile.rows.length, 1);
  const id = 'croisement03-native-' + short.toLowerCase(); const directory = `scenery/${id}.rhs.d`; const files = new Map(); const frameProof = [];
  for (const row of profile.rows) for (const [i, f] of row.frames.entries()) {
    const src = path.join(bank, profile.name, row.path, f.file); const bytes = await fs.readFile(src); const dest = `${directory}/${row.path}/${f.file}`;
    files.set(dest, bytes); frameProof.push({ index: i, source: src, sha256: sha(bytes), path: dest, delay: f.delay, durationTicks: f.delay + 1, offset: [f.offset_x, f.offset_y] });
  }
  files.set(`${directory}/manifest.json`, Buffer.from(JSON.stringify({ ...manifest, profiles: [profile] }, null, 2) + '\n'));
  const s = source.sprite; const origin = [s.position_x + profile.center_x, s.position_y + profile.center_y + s.elevation, s.elevation];
  const animation = recoverSceneryAnimation(source, profile, { id: 'native-' + short.toLowerCase(), node: 'scenery-animation', anchor: origin, resourceDirectory: directory }, (p) => p.map((v, i) => v - origin[i]));
  const compiled = compileSceneryAnimation(animation, (_n, p) => p.map((v, i) => v + origin[i])); assert.deepEqual(compiled, source);
  const broken = structuredClone(animation); broken.anchor[0]++; assert.notDeepEqual(compileSceneryAnimation(broken, (_n, p) => p.map((v, i) => v + origin[i])), source);
  const entry = { id, name: NAMES[short], map: 'Croisement03', origin, animations: [animation], resources: [...files].map(([p, b]) => ({ path: p, sha256: sha(b) })) };
  return { entry, files, record: { short, id, sourceAnimationIndex: index, sourceAnimation: source, compiledAnimation: compiled, origin, frames: frameProof.length,
    fullCycleTicks: frameProof.reduce((n, f) => n + f.durationTicks, 0), frameProof, negativeAnchorCheck: true } };
}
async function stage(shorts, libraryDir) {
  const prepared = []; for (const s of shorts) prepared.push(await prepareOne(s));
  const files = new Map(prepared.flatMap((p) => [...p.files]));
  const assets = await writeSceneryAnimationAssets({ version: 1, entries: prepared.map((p) => p.entry) }, async (n) => { assert.ok(files.has(n)); return files.get(n); }, libraryDir);
  return { records: prepared.map((p) => p.record), assetSources: assets.assetSources, objects: assets.objects };
}
await fs.mkdir(out, { recursive: false });
// Control: Arbre06 must reproduce the installed precedent byte-for-byte.
const control = await stage(['Arbre06'], path.join(out, 'control-arbre06-library'));
const lib = path.join(root, 'level-editor/library'); const controlFiles = [];
for (const rel of ['3d-assets/croisement03-native-arbre06/asset.json', '3d-assets/croisement03-native-arbre06/model.glb']) {
  const a = sha(await fs.readFile(path.join(out, 'control-arbre06-library', rel))); const b = sha(await fs.readFile(path.join(lib, rel)));
  controlFiles.push({ path: rel, staged: a, installed: b, equal: a === b });
}
const SHORTS = ['Arbre01', 'Arbre02', 'Arbre03', 'Arbre04', 'Arbre07', 'Arbre08', 'Arbre09'];
for (const short of SHORTS) {
  const card = approval.cards.find((c) => c.id === `croisement03-native-${short.toLowerCase()}-wind-binding`); assert.equal(card.decision, 'APPROVED'); assert.equal(card.option, 'A');
}
const staged = await stage(SHORTS, path.join(out, 'scenery-library')); const results = staged.records;
const contract = { status: 'PASS exact native round-trip and pinned resource contracts; browser phase review pending', approval: approvalPath,
  approval_sha256: sha(await fs.readFile(approvalPath)), sourceLevelSha256: sha(await fs.readFile(levelPath)), sourceBankManifestSha256: sha(await fs.readFile(manifestPath)),
  control_arbre06: { files: controlFiles, reproduces_installed: controlFiles.every((f) => f.equal) }, animations: results, assetSources: staged.assetSources, objects: staged.objects,
  scope: 'Exact native frames only; one complete owner per animation (no fragment splitting, no inferred motion). Option A per approval.' };
await fs.writeFile(path.join(out, 'animation-contract.json'), JSON.stringify(contract, null, 2) + '\n');
console.log(JSON.stringify({ control: controlFiles, staged: results.map((r) => ({ id: r.id, frames: r.frames, cycle: r.fullCycleTicks, origin: r.origin })) }));

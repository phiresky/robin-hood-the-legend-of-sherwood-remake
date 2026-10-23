/** Round 2 integration candidates: generalize restart2_tree25_metadata_parity.mjs to multi-part trees.
 * For each exported tree asset, every native obstacle part's existing world gameplay is translated from its
 * baseline group placement into the new asset frame and proven world-equivalent (with a negative probe).
 * Scenery parts (tree05 authored stems) have no gameplay. Group 012 is NOT retired (approved mapping).
 * node tools/metadata_parity.mjs  (cwd = repo root; writes only under trees-completion-oct23-v2/integration/parity)
 */
import fs from 'node:fs/promises'; import path from 'node:path'; import crypto from 'node:crypto'; import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
const root = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood';
const { translateGameplayFrames } = await import(path.join(root, 'level-editor/pipeline/src/translate-gameplay-frames.ts'));
const V2 = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex'); const read = async (p) => JSON.parse(await fs.readFile(p, 'utf8'));
function equal(a, b, where = 'root') {
  if (typeof a === 'number' && typeof b === 'number') { assert.ok(Math.abs(a - b) < 1e-9, `${where}: ${a} != ${b}`); return; }
  if (Array.isArray(a)) { assert.ok(Array.isArray(b)); assert.equal(a.length, b.length); a.forEach((x, i) => equal(x, b[i], `${where}[${i}]`)); return; }
  if (a && typeof a === 'object') { assert.deepEqual(Object.keys(a).sort(), Object.keys(b).sort()); for (const k of Object.keys(a)) equal(a[k], b[k], `${where}.${k}`); return; }
  assert.equal(a, b, where);
}
const mapPath = path.join(root, 'level-editor/library/scenes/croisement03.rhlos-map.json'); const mapBytes = await fs.readFile(mapPath); const map = JSON.parse(mapBytes);
const out = path.join(V2, 'integration', process.argv[2] ?? 'parity'); await fs.mkdir(out, { recursive: false });
const reports = [];
for (const t of [2, 3, 4, 5, 6, 7, 8, 9]) {
  const id = `croisement03-tree-${String(t).padStart(2, '0')}`; const exportName = process.env.EXPORT ?? 'export-v1'; const base = path.join(V2, `trees/tree${String(t).padStart(2, '0')}/${exportName}`);
  let descriptor;
  if (exportName === 'export-v1') { const proof = await read(path.join(base, 'export-proof.json')); for (const [name, digest] of Object.entries(proof.files)) assert.equal(sha(await fs.readFile(path.join(base, name))), digest); descriptor = await read(path.join(base, 'assets', id, 'asset.json')); }
  else { const report = await read(path.join(base, 'report.json')); assert.equal(sha(await fs.readFile(path.join(base, 'model.glb'))), report.model_sha256); assert.ok(Object.values(report.images_exact).every(Boolean)); descriptor = structuredClone(report.export.asset); descriptor.source_origin_scene = report.export.placement_origin_scene; }  // trio recipe
  const [ox, oy, oz] = descriptor.source_origin_scene;
  const target = { dx: ox, dy: -oy * Math.sin(35 * Math.PI / 180), dz: oz * Math.cos(35 * Math.PI / 180), rot_deg: 0 };
  const nodes = descriptor.parts.filter((p) => p.source_obstacle !== undefined).map((p) => p.source_obstacle).sort((a, b) => a - b);
  const scenery = descriptor.parts.filter((p) => p.source_obstacle === undefined).map((p) => p.node);
  if (t === 5) assert.deepEqual(scenery, ['scenery-tree05-observed-stem']); else assert.deepEqual(scenery, []);
  assert.ok(!nodes.includes(12), 'group 012 must stay');
  const fragments = []; const protectedFiles = {}; let maxObstacleError = 0;
  for (const index of nodes) {
    const native = `building-${String(index).padStart(3, '0')}`; const matches = [];
    for (const placement of map.placements) for (const asset of placement.assets) {
      const ref = map.assetSources.find((s) => s.id === asset); if (!ref) throw Error(`Missing pinned source ${asset}`);
      const p = path.join(root, 'level-editor/library', ref.descriptor); const raw = await read(p);
      if (raw.parts.some((part) => part.source_obstacle === index)) matches.push({ placement, ref, p, raw });
    }
    assert.equal(matches.length, 1, native); const { placement, ref, p, raw } = matches[0];
    assert.equal(raw.parts.length, 1, 'Compound source requires explicit split'); assert.equal(placement.assets.length, 1); assert.equal(placement.transform.rot_deg, 0);
    assert.equal(sha(await fs.readFile(p)), ref.descriptor_sha256); protectedFiles[p] = ref.descriptor_sha256;
    const old = raw.parts[0], part = descriptor.parts.find((x) => x.source_obstacle === index); assert.equal(old.node, native); assert.equal(part.node, native);
    assert.equal(Boolean(old.default_hidden), Boolean(part.default_hidden));
    if (part.obstacle_local_game === undefined) {  // export_editor path (trio recipe): translate the baseline footprint into the tree frame
      part.obstacle_local_game = structuredClone(old.obstacle_local_game);
      for (const point of part.obstacle_local_game.points) for (const [k, tt] of [['x', 'dx'], ['y', 'dy'], ['z_bottom', 'dz'], ['z_top', 'dz']]) point[k] += placement.transform[tt] - target[tt];
    }
    const before = old.obstacle_local_game, after = part.obstacle_local_game; equal({ ...before, points: [] }, { ...after, points: [] }); assert.equal(before.points.length, after.points.length);
    before.points.forEach((a, i) => { for (const [k, tt] of [['x', 'dx'], ['y', 'dy'], ['z_bottom', 'dz'], ['z_top', 'dz']]) { const error = Math.abs(a[k] + placement.transform[tt] - after.points[i][k] - target[tt]); assert.ok(error < 1e-6, `${native} ${k} ${error}`); maxObstacleError = Math.max(maxObstacleError, error); } });
    const offset = [placement.transform.dx - target.dx, placement.transform.dy - target.dy, placement.transform.dz - target.dz];
    const translated = translateGameplayFrames(raw.gameplay, new Map([[native, offset]]));
    const originalWorld = translateGameplayFrames(raw.gameplay, new Map([[native, [placement.transform.dx, placement.transform.dy, placement.transform.dz]]]));
    const proposedWorld = translateGameplayFrames(translated, new Map([[native, [target.dx, target.dy, target.dz]]])); equal(originalWorld, proposedWorld);
    const negative = structuredClone(proposedWorld); const spatial = [...negative.surfaces, ...(negative.movementBlockers ?? []), ...(negative.movementClearances ?? [])][0]; let negativeProbe = 'no-spatial-record';
    if (spatial) { spatial.polygon[0][0] += 1; assert.throws(() => equal(originalWorld, negative)); negativeProbe = 'PASS deliberately shifted gameplay point rejected'; }
    fragments.push({ native, prior_asset: raw.id, prior_placement: placement, source_descriptor_sha256: ref.descriptor_sha256, offset, translated_gameplay: translated, world_equivalence: true, negativeProbe });
  }
  const merged = {};
  for (const { translated_gameplay: g } of fragments) for (const [k, v] of Object.entries(g)) {
    if (Array.isArray(v)) { merged[k] ??= []; merged[k].push(...structuredClone(v)); }
    else if (k === 'sightOrder') { merged[k] ??= {}; for (const [n, o] of Object.entries(v)) { assert.ok(!(n in merged[k])); merged[k][n] = o; } }
    else if (k === 'draft') { merged[k] ??= { issues: [] }; for (const issue of v.issues) if (!merged[k].issues.includes(issue)) merged[k].issues.push(issue); }
    else if (k in merged) assert.deepEqual(merged[k], v); else merged[k] = structuredClone(v);
  }
  for (const [k, v] of Object.entries(merged)) if (Array.isArray(v)) { const ids = v.filter((x) => x?.id).map((x) => x.id); assert.equal(new Set(ids).size, ids.length, `Duplicate ${k} IDs`); }
  const proposal = { ...descriptor, gameplay: merged }; const dest = path.join(out, id); await fs.mkdir(dest, { recursive: true });
  await fs.writeFile(path.join(dest, 'asset-metadata-proposal.json'), JSON.stringify(proposal, null, 2) + '\n');
  const report = { asset: id, status: 'PASS existing world gameplay and obstacle metadata preserved in private proposal', proposed_transform: target, maximum_obstacle_world_error: maxObstacleError,
    fragments, scenery_parts: scenery, protectedFiles, limitations: ['Preserves existing recovered gameplay including its draft issues; does not certify original-game parity.'] };
  await fs.writeFile(path.join(dest, 'parity.json'), JSON.stringify(report, null, 2) + '\n');
  reports.push({ asset: id, nodes, scenery, retired: fragments.map((f) => f.prior_asset), maximum_obstacle_world_error: maxObstacleError, negative: fragments.map((f) => f.negativeProbe) });
  for (const [p, h] of Object.entries(protectedFiles)) assert.equal(sha(await fs.readFile(p)), h);
}
assert.equal(sha(await fs.readFile(mapPath)), sha(mapBytes));
await fs.writeFile(path.join(out, 'receipt.json'), JSON.stringify({ status: 'PASS private Tree02-09 metadata preparation', live_map_sha256: sha(mapBytes), live_map_unchanged: true, reports }, null, 2) + '\n');
console.log(JSON.stringify(reports.map((r) => [r.asset, r.nodes, r.scenery, r.retired, r.maximum_obstacle_world_error])));

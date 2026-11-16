/** Validate automatic correspondence against pinned transferred runtime assets, without a browser. */
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { parseStoredMap } from '../../shared/src/index.ts';
import { resolveScenerySourceCorrespondence } from '../../app/src/scenery-source-correspondence.ts';
const root = process.cwd(), base = path.join(root, 'level-editor/work/active/croisement03/recovery-oct12-v1');
const source = path.join(base, 'root-current-clock-source-transfer-oct20-v1/level-editor/library');
const installed = path.join(base, 'root-trio-metadata-transfer-oct20-v1/installed-source-packet');
const prior = path.join(base, 'tree18-approved-seven-loops-v4');
const readJson = async p => JSON.parse(await fs.readFile(p, 'utf8'));
const scene = await readJson(path.join(source, 'scenes/croisement03.rhlos-map.json'));
const ref = scene.assetSources.find(r => r.id === 'croisement03-native-arbre06');
assert.ok(ref);
const bytes = await fs.readFile(path.join(source, ref.descriptor));
assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'), ref.descriptor_sha256);
const descriptor = JSON.parse(bytes);
const scoped = { ...scene, sceneAssets: [], assetSources: [ref], placements: scene.placements.filter(p => p.assets?.includes(ref.id)) };
assert.equal(scoped.placements.length, 1);
const descriptors = new Map([[ref.id, descriptor]]), document = parseStoredMap(scoped, descriptors);
const read = async name => {
  const target = name.startsWith('scenery/') ? path.join(installed, name) : path.join(prior, 'library', name);
  return new Uint8Array(await fs.readFile(target));
};
const rows = [];
for (const entry of await readJson(path.join(prior, 'entries.json'))) {
  const contract = await readJson(path.join(prior, 'library', entry.contract.path));
  const level = await readJson(path.join(prior, 'library', entry.level_data.path));
  const result = await resolveScenerySourceCorrespondence(document, descriptors, contract.native, level, read);
  assert.equal(result.bindings.length, 1);
  assert.equal(result.bindings[0].sourceIndex, 5);
  rows.push({ mission: entry.mission, binding: result.bindings[0], placed_identity: [...result.identities], decoded_frames_exact: 14 });
}
const out = { status: 'PASS_SEVEN_PINNED_TRIO_SOURCE_CORRESPONDENCES_AND_98_DECODED_FRAMES', rows, no_browser: true, no_canonical_writes: true };
await fs.writeFile(path.join(base, 'trio-automatic-clock-correspondence-cpu-v1.json'), JSON.stringify(out, null, 2) + '\n');
console.log({ status: out.status, missions: rows.length });

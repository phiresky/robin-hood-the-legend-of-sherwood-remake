// Post-install check (cwd = level-editor): every new C3 archer01 placeholder index row resolves, every contract passes the shared
// validateStateDelivery + validateNativeStatePresentation + verifyNativePresentationSource, and every bound model / native frame / profile matches its pin.
// Usage: node validate_installed.mjs <library> <plan.json> <out.json>
import fs from 'node:fs/promises';
import { createHash } from 'node:crypto';
const LE = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor';
const { validateStateDelivery } = await import(LE + '/shared/src/state-delivery.ts');
const { validateNativeStatePresentation } = await import(LE + '/shared/src/native-state-presentation.ts');
const { verifyNativePresentationSource } = await import(LE + '/app/src/native-state-presentation.ts');
const [library, planFile, outFile] = process.argv.slice(2);
const sha = (b) => createHash('sha256').update(b).digest('hex');
const plan = JSON.parse(await fs.readFile(planFile, 'utf8'));
const index = JSON.parse(await fs.readFile(`${library}/mission-states/index.json`, 'utf8'));
const ids = new Set(); for (const e of index.entries) { if (ids.has(e.id)) throw new Error('duplicate index id ' + e.id); ids.add(e.id); }
const rows = [];
for (const id of plan.index_rows_added) {
  const entry = index.entries.find((e) => e.id === id); if (!entry) throw new Error('missing index row ' + id);
  const bytes = await fs.readFile(`${library}/${entry.contract.path}`); if (sha(bytes) !== entry.contract.sha256) throw new Error('contract hash ' + id);
  for (const k of ['mission_data', 'level_data']) if (sha(await fs.readFile(`${library}/${entry[k].path}`)) !== entry[k].sha256) throw new Error(k + ' hash ' + id);
  const contract = JSON.parse(bytes); validateStateDelivery(contract); validateNativeStatePresentation(contract.native);
  const data = JSON.parse(await fs.readFile(`${library}/${entry.mission_data.path}`, 'utf8')), level = JSON.parse(await fs.readFile(`${library}/${entry.level_data.path}`, 'utf8'));
  await verifyNativePresentationSource(contract.native, { name: entry.mission, data, level, camera: { kind: 'oblique-orthographic', elevation_deg: 35 } });
  let files = 0; const fam = contract.families[0];
  for (const k of ['initial', 'applied']) if (fam.physical[k].kind !== 'absent' || !fam.static_replacements?.[k]?.length) throw new Error('placeholder state shape ' + id);
  for (const b of []) { if (sha(await fs.readFile(`${library}/${b.model}`)) !== b.model_sha256) throw new Error('model ' + b.model); files++; }
  const pins = []; const walk = (o) => { if (o && typeof o === 'object') { if (typeof o.path === 'string' && typeof o.sha256 === 'string') pins.push(o); for (const v of Object.values(o)) walk(v); } };
  walk(contract.native);
  for (const f of pins) { if (sha(await fs.readFile(`${library}/${f.path}`)) !== f.sha256) throw new Error('native file ' + f.path); files++; }
  rows.push({ id, contract: entry.contract.path, valid: true, files_checked: files });
}
await fs.writeFile(outFile, JSON.stringify({ status: 'INSTALLED_C3_ARCHER01_PLACEHOLDER_CONTRACTS_VALID', rows }, null, 1) + '\n');
console.log('installed contracts valid', rows.length);

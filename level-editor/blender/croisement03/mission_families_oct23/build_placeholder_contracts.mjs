// Build the APPROVED Croisement03 south-path placeholder mission state for the archer01 missions (round-2 card
// c3-archer01-placeholder-mission-state): one transition contract per archer01 instance (Emb06, Tac17), native block as usual,
// physical endpoints ABSENT (archer geometry not yet approved) and static_replacements hiding croisement03-southwest-state-assembly
// in both endpoints (it never exists natively in these missions). Staging library only. Frames that extend off the map are replaced by the user-approved CROP_TO_MAP crops (crops/crops.json).
// Staging library only; never the root library.
// Native block: the installed Tree18 loop contract's native (same mission/level data) with background_states=[] and
// patch_states rebuilt for every active mission patch exactly as the approved C02 restart7 generator does.
// Physical: retargeted C02-approved endpoints (holes: + terrain aperture manifest). Validated with the ROOT
// shared/app validators (validateStateDelivery, verifyNativePresentationSource, validateStateApertureManifest).
// Usage (cwd = lane): node build_contracts.mjs
import { readFile, writeFile, mkdir, copyFile } from 'node:fs/promises';
import { join, resolve, dirname } from 'node:path';
import { createHash } from 'node:crypto';
const ROOT = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood';
const LE = ROOT + '/level-editor', LIB = LE + '/library';
const { validateStateDelivery } = await import(LE + '/shared/src/state-delivery.ts');
const { validateNativeStatePresentation } = await import(LE + '/shared/src/native-state-presentation.ts');
const { verifyNativePresentationSource } = await import(LE + '/app/src/native-state-presentation.ts');
const { validateStateApertureManifest } = await import(LE + '/app/src/state-aperture-loader.ts');
const W = resolve('.'), V1 = resolve('../mission-families-oct23-v1'), STAGE = join(W, 'placeholder-publication-v1/stage/library'), ACT = LE + '/work/active/croisement03';
const crops = JSON.parse(await readFile(join(W, 'mounds-publication-v1/crops/crops.json'), 'utf8')).frames;  // same approved crop
const sha = (b) => createHash('sha256').update(b).digest('hex'), hash = (x) => sha(JSON.stringify(x));
const read = async (p) => JSON.parse(await readFile(p, 'utf8'));
const S = Math.sin(35 * Math.PI / 180);
const layers = await read(ACT + '/source-states/layers.json');
const bank = await read(ROOT + '/datadirs/fullgame_gog_hackable/Data/Animations/Day/Trapcr03.rhs.d/manifest.json');
const level = await read(LIB + '/mission-states/croisement03/tree18/level.json');
const resources = new Map(), pins = {}, cropped = [];
async function stageFile(rel, bytes) { const p = join(STAGE, rel); await mkdir(dirname(p), { recursive: true }); await writeFile(p, bytes); pins[rel] = sha(bytes); return rel; }
async function resource(bytes, ext) {
  const h = sha(bytes), rel = `mission-states/croisement03/resources/${h}.${ext}`;
  if (!resources.has(rel)) { resources.set(rel, h); await stageFile(rel, bytes); }
  return { path: rel, sha256: h, ...(ext === 'png' ? { width: bytes.readUInt32BE(16), height: bytes.readUInt32BE(20) } : {}) };
}
async function nativeFor(mission) {
  const loop = await read(`${LIB}/mission-states/croisement03/tree18/${mission}.loop.json`);
  const data = await read(`${LIB}/mission-states/croisement03/tree18/${mission}.mission.json`);
  const native = structuredClone(loop.native); native.background_states = []; native.patch_states = [];
  for (const [index, raw] of data.mission_patches.entries()) {
    if (!raw.element_fx.active) continue;
    const record = layers.mission_patches.find((r) => r.mission === mission && r.mission_patch_index === index);
    if (!record) throw Error('missing source patch ' + mission + index);
    const sprite = raw.element_fx.sprite, profile = bank.profiles.find((p) => p.name === sprite.profile_name);
    if (!profile || sprite.frame_profile_name !== 'Trapcr03') throw Error('missing profile ' + sprite.profile_name);
    const position = [sprite.position_x, sprite.position_y], center = [profile.center_x, profile.center_y];
    const frames = async (phase) => Promise.all((record.states[phase]?.frames ?? []).map(async (f) => {
      const c = crops[f.image], bbox = c ? c.new_bbox : f.bbox;
      if (c) cropped.push({ patch: record.id, mission, image: f.image, bbox: f.bbox, new_bbox: c.new_bbox });
      return { ...(await resource(await readFile(c ? c.cropped : join(ACT, 'source-states', f.image)), 'png')), offset: [bbox[0] - position[0], bbox[1] - position[1]], delay: f.delay }; }));
    const initial = await frames('initial'), transition = await frames('transition'), final = await frames('final'), all = [...initial, ...transition, ...final];
    const x = Math.min(...all.map((f) => position[0] + f.offset[0])), y = Math.min(...all.map((f) => position[1] + f.offset[1]));
    const right = Math.max(...all.map((f) => position[0] + f.offset[0] + f.width)), bottom = Math.max(...all.map((f) => position[1] + f.offset[1] + f.height));
    native.patch_states.push({ id: record.id, source: { kind: 'mission-patch', index, sha256: hash(raw) },
      profile: { ...(await resource(Buffer.from(JSON.stringify(profile, null, 2) + '\n'), 'json')), name: profile.name, center },
      integrate_in_background: raw.integrate_in_background, ...(raw.integrate_in_background ? { activation: 'initial-only', restore_bounds: [x, y, right - x, bottom - y] } : {}),
      elevation: sprite.elevation, layer: sprite.elevation === 0 ? 'background' : 'ordered', display_position: position,
      sort_position: [position[0] + center[0], position[1] + center[1]], display_order: position[1] + center[1] + sprite.elevation,
      creation_order: level.patches.length + level.animations.length + data.targets.length + index, polyline: raw.element_fx.display_polyline,
      definitive: raw.definitive, initial, transition, final, initial_loop: true, final_loop: true });
  }
  return { native, data };
}
const cache = new Map();
const families = [
  { key: 'archer01', dir: 'reviewed-archer01-placeholder-oct23-v1', suffix: 'c3-archer01-placeholder', name: 'Hidden archer 01 (south-path placeholder hidden)', scenes: {} },
];
const report = { status: 'APPROVED_C3_ARCHER01_PLACEHOLDER_STATE_STAGED_FOR_PUBLICATION', approvals: [join(V1, 'gallery/user-approval-oct23-v2.json'), join(W, 'gallery/user-approval-oct23-v1.json')], families: {}, held: [] };
for (const fam of families) {
  const sites = fam.key === 'archer01' ? [{ id: 'archer01', status: 'CANDIDATE', patches: Object.values((await read(ACT + '/state-scope.json')).profile_families['Croisement03 - hidden archer01']).map((x) => x.id), endpoint_position: [0, 0, 0] }] : (await read(join(V1, fam.key, 'sites.json'))).sites, models = {};
  const rowsStatic = (await read(join(W, 'analysis/archer01-placeholder-state.json'))).static_replacement_rows;
  for (const phase of (fam.key === 'archer01' ? [] : ['initial', 'applied'])) {
    const bytes = await readFile(join(V1, fam.key, 'candidate-v1', phase + '.glb'));
    models[phase] = { model: await stageFile(`mission-states/croisement03/${fam.dir}/${phase}/model.glb`, bytes), model_sha256: sha(bytes) };
  }
  const rows = [], controls = [];
  let aperture;
  if (fam.key === 'holes') {
    const bytes = await readFile(join(W, 'holes/aperture-v4/croisement03-terrain-apertures.glb'));
    const rel = await stageFile(`mission-states/croisement03/${fam.dir}/croisement03-terrain-apertures.glb`, bytes);
    const scene = await read(LIB + '/scenes/croisement03.rhlos-map.json'), terrain = scene.sceneAssets.find((s) => s.id === 'croisement03-terrain');
    aperture = { version: 1, map: 'Croisement03', receivers: [{ asset: 'croisement03-terrain', model_sha256: terrain.model_sha256, descriptor_sha256: terrain.descriptor_sha256,
      placement: { dx: 0, dy: 0, dz: 0, rot_deg: 0 }, parts: [], replacement: { id: 'croisement03-terrain-apertures', role: 'objects', model: rel, model_sha256: sha(bytes), model_scene: 'current-apertures', resources: [] } }],
      endpoints: Object.fromEntries(['initial', 'applied'].map((p) => [p, { id: 'hole-' + p, role: 'objects', ...models[p], model_scene: fam.scenes[p], resources: [] }])),
      sites: sites.map((s) => ({ id: s.id, patches: s.patches, endpoint_position: s.endpoint_position })), controls };
  }
  for (const site of sites) {
    for (const id of site.patches) {
      const mission = id.split('-')[1];
      if (site.status === 'HELD') { report.held.push({ id, site: site.id, reason: site.hold_reason }); continue; }
      if (!cache.has(mission)) {
        const built = await nativeFor(mission);
        try { validateNativeStatePresentation(built.native); built.error = null; } catch (e) { built.error = String(e.message ?? e); }
        cache.set(mission, built);
      }
      if (cache.get(mission).error) { report.held.push({ id, site: site.id, reason: `mission ${mission} native block rejected by root validator: ${cache.get(mission).error}` }); continue; }
      const { native: template, data } = cache.get(mission), native = structuredClone(template);
      const focus = native.patch_states.find((p) => p.id === id); if (!focus) throw Error('focus missing ' + id);
      if (focus.integrate_in_background) focus.activation = 'phases';
      const duration = focus.transition.reduce((n, f) => n + f.delay + 1, 0), terminal = Math.max(1, duration - 1);
      const familyId = `${id}-${fam.suffix}`;
      const bind = (p) => ({ id: `${id}-${p}`, role: 'objects', ...models[p], model_scene: fam.scenes[p], resources: [], position: site.endpoint_position });
      const contract = { version: 1, scope: 'controlled-state-preview', native, families: [{ id: familyId, element_ids: [], background_ids: [], patch_ids: [id], body_terminal_tick: terminal,
        physical: fam.key === 'archer01' ? { initial: { kind: 'absent' }, applied: { kind: 'absent' } } : { initial: [bind('initial')], applied: [bind('applied')] },
        ...(fam.key === 'archer01' ? { static_replacements: { initial: rowsStatic, applied: rowsStatic } } : {}) }] };
      validateNativeStatePresentation(native); validateStateDelivery(contract);
      await verifyNativePresentationSource(native, { name: mission, data, level, camera: { kind: 'oblique-orthographic', elevation_deg: 35 } });
      const rel = await stageFile(`mission-states/croisement03/${fam.dir}/contracts/${id}.json`, Buffer.from(JSON.stringify(contract, null, 1) + '\n'));
      controls.push({ id, mission, family: familyId, patches: [id], site: site.id });
      rows.push({ id: `reviewed-${fam.key}-${id}`, name: `${fam.name} — ${id.slice(-3)}`, kind: 'transition', map: 'Croisement03', mission,
        contract: { path: rel, sha256: pins[rel] }, site: site.id, terminal_tick: terminal, duration_ticks: duration,
        mission_data: { path: `mission-states/croisement03/tree18/${mission}.mission.json`, sha256: sha(await readFile(`${LIB}/mission-states/croisement03/tree18/${mission}.mission.json`)) },
        level_data: { path: 'mission-states/croisement03/tree18/level.json', sha256: sha(await readFile(`${LIB}/mission-states/croisement03/tree18/level.json`)) } });
    }
  }
  if (aperture) {
    aperture.sites = aperture.sites.filter((s) => controls.some((c) => c.site === s.id));
    validateStateApertureManifest(aperture);
    const rel = await stageFile(`mission-states/croisement03/${fam.dir}/apertures.json`, Buffer.from(JSON.stringify(aperture, null, 1) + '\n'));
    for (const r of rows) r.aperture = { path: rel, sha256: pins[rel] };
  }
  report.families[fam.key] = { contracts: rows.length, index_rows_proposed: rows };
}
report.cropped_frames = cropped; report.staged_files = pins; report.resources = resources.size;
report.validators = { root_level_editor: LE, functions: ['validateNativeStatePresentation', 'validateStateDelivery', 'verifyNativePresentationSource', 'validateStateApertureManifest'], result: 'PASS' };
await writeFile(join(W, 'placeholder-publication-v1/stage/contracts.json'), JSON.stringify(report, null, 1) + '\n');
console.log(JSON.stringify({ archer01: report.families.archer01.contracts, held: report.held.length, resources: resources.size, files: Object.keys(pins).length }));

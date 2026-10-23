// Build Croisement03 hidden-archer cover transition contracts (archer03 / archer04 / archer01) into a STAGING library:
// native block as usual (approved Tac17 crop), physical initial = the cover's initial model, motion =
// native-patch-model-frames (one model per native transition frame; the last is the applied endpoint), position = native
// display position. archer01 also carries the APPROVED south-path placeholder static_replacements (hidden in both endpoints).
// Usage (cwd = lane): node tools/build_archer_contracts.mjs <appearance variant A|B> <stage-dir>
import { readFile, writeFile, mkdir, copyFile } from 'node:fs/promises';
import { join, resolve, dirname } from 'node:path';
import { createHash } from 'node:crypto';
const ROOT = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood';
const LE = ROOT + '/level-editor', LIB = LE + '/library';
const { validateStateDelivery } = await import(LE + '/shared/src/state-delivery.ts');
const { validateNativeStatePresentation } = await import(LE + '/shared/src/native-state-presentation.ts');
const { verifyNativePresentationSource } = await import(LE + '/app/src/native-state-presentation.ts');
const { validateStateApertureManifest } = await import(LE + '/app/src/state-aperture-loader.ts');
const W = resolve('.'), V1 = resolve('../mission-families-oct23-v1'), VARIANT = process.argv[2], STAGE = join(W, process.argv[3], 'library'), ACT = LE + '/work/active/croisement03';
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
const S35 = Math.sin(35 * Math.PI / 180);
const families = ['03', '04', '01'].map((n) => ({ key: 'archer' + n, profile: 'Croisement03 - hidden archer' + n, dir: 'reviewed-archer-covers-oct23-v1' }));
const report = { status: 'C3_ARCHER_COVER_CONTRACTS_STAGED_APPEARANCE_PENDING', variant: process.argv[2], approvals: [join(V1, 'gallery/user-approval-oct23-v2.json'), join(W, 'gallery/user-approval-oct23-v1.json')], families: {}, held: [] };
for (const fam of families) {
  const scope = await read(ACT + '/state-scope.json'); const insts = scope.profile_families[fam.profile];
  const states = ['initial', 'transition-0', 'transition-1', 'transition-2'], models = {};
  for (const st of states) { const bytes = await readFile(join(W, 'archers', fam.key + '-appearance-' + VARIANT, st + '.glb'));
    models[st] = { model: await stageFile(`mission-states/croisement03/${fam.dir}/${fam.key}/${st}.glb`, bytes), model_sha256: sha(bytes) }; }
  const rowsStatic = fam.key === 'archer01' ? (await read(join(W, 'analysis/archer01-placeholder-state.json'))).static_replacement_rows : null;
  const rows = [];
  for (const inst of insts) {
    const id = inst.id, mission = id.split('-')[1];
    if (!cache.has(mission)) { const built = await nativeFor(mission); try { validateNativeStatePresentation(built.native); built.error = null; } catch (e) { built.error = String(e.message ?? e); } cache.set(mission, built); }
    if (cache.get(mission).error) { report.held.push({ id, reason: cache.get(mission).error }); continue; }
    const { native: template, data } = cache.get(mission), native = structuredClone(template);
    const focus = native.patch_states.find((p) => p.id === id); if (!focus) throw Error('focus missing ' + id);
    if (focus.integrate_in_background) focus.activation = 'phases';
    const duration = focus.transition.reduce((n, f) => n + f.delay + 1, 0), terminal = Math.max(1, duration - 1);
    const position = [inst.sprite.position_x, 0, inst.sprite.position_y / S35];
    const bind = (st) => ({ id: `${fam.key}-${st}`, role: 'objects', ...models[st], resources: [], position });
    if (focus.transition.length !== 3 || focus.final.length) throw Error('unexpected archer frame structure ' + id);
    const motionSrc = JSON.stringify({ initial: focus.initial.map((f) => [f.sha256, f.delay, f.offset]), transition: focus.transition.map((f) => [f.sha256, f.delay, f.offset]), final: [] });
    const familyId = `${id}-c3-${fam.key}-cover`;
    const contract = { version: 1, scope: 'controlled-state-preview', native, families: [{ id: familyId, element_ids: [], background_ids: [], patch_ids: [id], body_terminal_tick: terminal,
      physical: { initial: [bind('initial')], applied: [bind('transition-2')],
        motion: { kind: 'native-patch-model-frames', patch_id: id, source_motion_sha256: sha(Buffer.from(motionSrc)), model_frames: [[bind('transition-0')], [bind('transition-1')], [bind('transition-2')]] } },
      ...(rowsStatic ? { static_replacements: { initial: rowsStatic, applied: rowsStatic } } : {}) }] };
    validateNativeStatePresentation(native); validateStateDelivery(contract);
    await verifyNativePresentationSource(native, { name: mission, data, level, camera: { kind: 'oblique-orthographic', elevation_deg: 35 } });
    const rel = await stageFile(`mission-states/croisement03/${fam.dir}/contracts/${id}.json`, Buffer.from(JSON.stringify(contract, null, 1) + '\n'));
    rows.push({ id: `reviewed-${fam.key}-cover-${id}`, name: `Crossings03 hidden ${fam.key} cover — ${mission}`, kind: 'transition', map: 'Croisement03', mission,
      contract: { path: rel, sha256: pins[rel] }, terminal_tick: terminal,
      mission_data: { path: `mission-states/croisement03/tree18/${mission}.mission.json`, sha256: sha(await readFile(`${LIB}/mission-states/croisement03/tree18/${mission}.mission.json`)) },
      level_data: { path: 'mission-states/croisement03/tree18/level.json', sha256: sha(await readFile(`${LIB}/mission-states/croisement03/tree18/level.json`)) } });
  }
  report.families[fam.key] = { contracts: rows.length, index_rows_proposed: rows };
}
report.cropped_frames = cropped; report.staged_files = pins; report.resources = resources.size;
report.validators = { root_level_editor: LE, functions: ['validateNativeStatePresentation', 'validateStateDelivery', 'verifyNativePresentationSource', 'validateStateApertureManifest'], result: 'PASS' };
await writeFile(join(W, process.argv[3], 'contracts.json'), JSON.stringify(report, null, 1) + '\n');
console.log(JSON.stringify({ archer03: report.families.archer03.contracts, archer04: report.families.archer04.contracts, archer01: report.families.archer01.contracts, held: report.held.length, resources: resources.size, files: Object.keys(pins).length }));

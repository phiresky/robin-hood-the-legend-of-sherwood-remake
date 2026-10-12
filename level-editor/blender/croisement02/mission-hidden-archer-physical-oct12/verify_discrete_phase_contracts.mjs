import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {createHash} from 'node:crypto';
import {validateStateDelivery,physicalPatchPose,physicalFamilyEndpoints,physicalEndpointSources} from '../../../shared/src/state-delivery.ts';
import {verifyNativePresentationSource} from '../../../app/src/native-state-presentation.ts';
import {nativePatchBackgroundFrame,nativeTransientPatchFrame} from '../../../shared/src/native-state-presentation.ts';
const out=resolve(process.argv[2]??'level-editor/work/active/croisement02/archer03-04-discrete-delivery-v3');
const sha=b=>createHash('sha256').update(b).digest('hex');
const checked=async p=>{const b=await readFile(p.path);assert.equal(sha(b),p.sha256,p.path);return b;};
const json=async p=>JSON.parse(await checked(p));
const config=JSON.parse(await readFile(join(out,'reader-config.json')));
for(const pin of [config.phase_delta,config.approval_delta,config.saved_appearance_review,config.catalog_delta,...Object.values(config.models),...Object.values(config.native_resources)])await checked(pin);
const delta=await json(config.catalog_delta),catalog=await json(delta.base_catalog);
assert.equal(catalog.entries.length,114);assert.equal(delta.preserved_existing_entries,114);assert.equal(delta.replace_whole_index,false);
assert.equal(delta.additions.length,10);assert.equal(new Set([...catalog.entries,...delta.additions].map(e=>e.id)).size,124);
const rows=[];
for(const row of config.bindings){
 const c=await json(row.contract),original=await json(row.source_contract),family=c.families[0];validateStateDelivery(c);
 const restored=structuredClone(c.native);restored.patch_states.find(p=>p.id===row.id).activation='initial-only';assert.deepEqual(restored,original.native);
 const data=await json(row.mission_source.data),level=await json(row.mission_source.level);
 await verifyNativePresentationSource(c.native,{name:row.mission,data,level,camera:row.mission_source.camera});
 const patch=c.native.patch_states.find(p=>p.id===row.id);assert.equal(patch.definitive,true);assert.equal(patch.integrate_in_background,true);assert.equal(patch.final.length,0);
 assert.deepEqual(physicalPatchPose(c,family.id),{endpoint:'initial',translation:[0,0,0]});
 for(let tick=0;tick<=8;tick++){
  const pose=physicalPatchPose(c,family.id,tick);
  assert.deepEqual(pose,tick<5?{endpoint:'initial',translation:[0,0,0],model_frame:Math.floor(tick/2)}:{endpoint:'applied',translation:[0,0,0]});
 }
 assert.deepEqual(family.physical.motion.model_frames[2],family.physical.applied);
 assert.equal(nativePatchBackgroundFrame(patch,'applied',0),patch.transition[2]);
 assert.equal(nativeTransientPatchFrame(patch,'applied',0),undefined);
 for(const binding of physicalFamilyEndpoints(family).flatMap(physicalEndpointSources)){
  assert.deepEqual(binding.position,[0,0,0]);assert.equal(config.models[binding.model].sha256,binding.model_sha256);
 }
 rows.push({id:row.id,mission:row.mission,profile:row.profile,source_contract_preserved_except_focus_activation:true,
  native_source_verified:true,ticks_checked:9,terminal_tick:5,retained_terminal_exact:true,
  trigger_present:row.retained_trigger!==null,runtime_patch_index:row.runtime_patch_index});
}
assert.equal(rows.length,10);assert.equal(rows.filter(r=>r.profile==='03').length,6);assert.equal(rows.filter(r=>r.profile==='04').length,4);
const result={status:'PASS_PRIVATE_DISCRETE_CONTRACTS',rows,existing_entries_preserved:114,additive_entries:10,native_resources:1178,models:8,browser_verified:false,canonical_writes:false};
await writeFile(join(out,'cpu-verification.json'),JSON.stringify(result,null,2)+'\n',{flag:'wx'});
console.log(JSON.stringify({status:result.status,occurrences:rows.length,tick_cases:90}));

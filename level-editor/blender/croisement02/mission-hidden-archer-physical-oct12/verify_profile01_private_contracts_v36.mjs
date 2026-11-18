import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {createHash} from 'node:crypto';
import {validateStateDelivery,physicalPatchPose} from '../../../shared/src/state-delivery.ts';
import {verifyNativePresentationSource} from '../../../app/src/native-state-presentation.ts';
const out=resolve('level-editor/work/active/croisement02/profile01-current-input-v1/private-discrete-contracts-v36');
const sha=b=>createHash('sha256').update(b).digest('hex');
const checked=async p=>{const b=await readFile(p.path);assert.equal(sha(b),p.sha256);return JSON.parse(b);};
const config=JSON.parse(await readFile(join(out,'reader-config.json'))),results=[];
await checked(config.source_motion);
for(const model of config.models) assert.equal(sha(await readFile(model.source_file)),model.binding.model_sha256);
for(const row of config.bindings){
 const c=await checked(row.contract),old=await checked(row.source_contract);validateStateDelivery(c);
 const restored=structuredClone(c.native);
 for(const change of row.activation_changes){const p=restored.patch_states.find(p=>p.id===change.id);assert.equal(p.activation,change.after);if(change.before===null)delete p.activation;else p.activation=change.before;}
 assert.deepEqual(restored,old.native);
 await verifyNativePresentationSource(c.native,{name:row.mission,data:await checked(row.mission_source.data),level:await checked(row.mission_source.level),camera:row.mission_source.camera});
 const family=c.families[0];assert.deepEqual(family.physical.motion.model_frames[2],family.physical.applied);
 const cases=[undefined,0,1,2,3,4,5,6,20,0,undefined];
 for(const tick of [-1,.5,1.999,2.001,3.999,4.999,5.5,NaN,Infinity])assert.throws(()=>physicalPatchPose(c,family.id,tick),/Invalid physical motion tick/);
 for(const tick of cases){const expected=tick===undefined?{endpoint:'initial',translation:[0,0,0]}:tick<5?{endpoint:'initial',translation:[0,0,0],model_frame:Math.floor(tick/2)}:{endpoint:'applied',translation:[0,0,0]};assert.deepEqual(physicalPatchPose(c,family.id,tick),expected);}
 results.push({mission:row.mission,patch_index:row.patch_index,source_verified:true,phase_reset_clamp_cases:cases.length});
}
await writeFile(join(out,'cpu-verification.json'),JSON.stringify({status:'PASS_PRIVATE_SOURCE_AND_PHASE_SELECTION',results,limits:['No actual loader, browser, full-scene receiver or GPU qualification.','No geometry, texture or motion approval implied.']},null,2)+'\n',{flag:'wx'});
console.log(JSON.stringify(results));

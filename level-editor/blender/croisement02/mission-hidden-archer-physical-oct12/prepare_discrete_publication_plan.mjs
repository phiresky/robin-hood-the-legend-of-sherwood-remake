/** Prepare an additive package and root-only publication plan; never write the live library. */
import assert from 'node:assert/strict';
import {readFile,writeFile,mkdir,copyFile} from 'node:fs/promises';
import {resolve,join,dirname} from 'node:path';
import {createHash} from 'node:crypto';
import {validateStateDelivery,physicalFamilyEndpoints,physicalEndpointSources} from '../../../shared/src/state-delivery.ts';
import {loadMissionStatePreview,parseMissionStateCatalog} from '../../../app/src/mission-state-catalog.ts';
const root=resolve('.'),base=join(root,'level-editor/work/active/croisement02/archer03-04-discrete-delivery-v3'),out=join(base,'publication-plan-v2'),lib=join(root,'level-editor/library');
const hash=b=>createHash('sha256').update(b).digest('hex'),read=async p=>JSON.parse(await readFile(p)),pin=async p=>({path:p,sha256:hash(await readFile(p))});
const checked=async p=>{const b=await readFile(p.path);assert.equal(hash(b),p.sha256,p.path);return b};
const save=async(p,v)=>{await mkdir(dirname(p),{recursive:true});await writeFile(p,JSON.stringify(v,null,2)+'\n',{flag:'wx'})};
await mkdir(out);
const config=await read(join(base,'reader-config.json')),reviewPath=join(base,'browser-packet-v5/root-review-v1.json'),review=await read(reviewPath);
assert.equal(review.status,'ROOT_DISCRETE_LIFECYCLE_AND_CAPTURE_REVIEW_PASS');for(const [path,sha256]of Object.entries(review.pins))await checked({path,sha256});
const catalogPath=join(lib,'mission-states/index.json'),catalog=await read(catalogPath),originalCatalog=await read(join(base,'catalog-additions.json'));
assert.equal((await pin(catalogPath)).sha256,originalCatalog.base_catalog.sha256);assert.equal(catalog.entries.length,114);
const backup=join(out,'backups/mission-states-index.json');await mkdir(dirname(backup),{recursive:true});await copyFile(catalogPath,backup);assert.equal((await pin(backup)).sha256,(await pin(catalogPath)).sha256);
const prefix='mission-states/croisement02/reviewed-archer03-04-v1',files=[],routes=new Map(),additions=[],rows=[];
for(const [logical,source]of Object.entries(config.models)){
 const bytes=await checked(source),relative=prefix+'/models/'+logical.split('/').at(-1),destination=join(out,'package',relative);
 await mkdir(dirname(destination),{recursive:true});await writeFile(destination,bytes,{flag:'wx'});
 files.push({destination:relative,staged:await pin(destination),previous:'absent',kind:'approved-model'});routes.set(relative,destination);
}
for(const row of config.bindings){
 const original=JSON.parse(await checked(row.contract)),c=structuredClone(original);
 for(const binding of physicalFamilyEndpoints(c.families[0]).flatMap(physicalEndpointSources))binding.model=prefix+'/models/'+binding.model.split('/').at(-1);
 validateStateDelivery(c);assert.deepEqual(c.native,original.native);
 const reverted=structuredClone(c);for(const binding of physicalFamilyEndpoints(reverted.families[0]).flatMap(physicalEndpointSources))binding.model=binding.model.replace('reviewed-archer03-04-v1','private-archer03-04-v1');assert.deepEqual(reverted,original);
 const relative=prefix+'/contracts/'+row.family_id+'.json',file=join(out,'package',relative);await save(file,c);
 const entry={...structuredClone(row.entry),id:'reviewed-'+row.family_id,contract:{path:relative,sha256:(await pin(file)).sha256}};
 assert.ok(!catalog.entries.some(e=>e.id===entry.id));additions.push(entry);routes.set(relative,file);files.push({destination:relative,staged:await pin(file),previous:'absent',kind:'reviewed-contract'});
 rows.push({id:entry.id,mission:row.mission,profile:row.profile,private_contract:row.contract,published_contract:await pin(file),native_context_exact:true,path_only_rebinding:true,trigger:row.retained_trigger,runtime_patch_index:row.runtime_patch_index});
}
const prospective={...structuredClone(catalog),entries:[...structuredClone(catalog.entries),...additions]};parseMissionStateCatalog(prospective);assert.deepEqual(prospective.entries.slice(0,114),catalog.entries);
function directory(prefix=''){return {async getDirectoryHandle(name){return directory(prefix+name+'/')},async getFileHandle(name){const logical=prefix+name;return {async getFile(){return new File([await readFile(routes.get(logical)??join(lib,logical))],name)}}}}}
for(const entry of additions){const loaded=await loadMissionStatePreview(directory(),entry);assert.equal(loaded.kind,'transition');assert.equal(loaded.contract.families[0].physical.motion.kind,'native-patch-model-frames');}
const sourceGuards=new Map(),deferredSourceGuards=[];
for(const entry of catalog.entries)for(const pin of [entry.contract,entry.mission_data,entry.level_data,...(entry.aperture?[entry.aperture]:[])]){try{const bytes=await readFile(join(lib,pin.path));assert.equal(hash(bytes),pin.sha256);}catch(error){if(error.code!=='ENOENT')throw error;deferredSourceGuards.push(pin.path);}sourceGuards.set(pin.path,pin.sha256);}
for(const [logical,pin]of Object.entries(config.native_resources)){await checked(pin);sourceGuards.set(logical,pin.sha256);}
const transaction={status:'ROOT_REVIEW_REQUIRED_PRIVATE_PLAN_ONLY',live_writes:0,baseline_catalog:await pin(catalogPath),backup:await pin(backup),existing_entries_preserved:114,added_entries:10,approved_models:8,
 catalog_update:{mode:'append-exact-rows-with-baseline-hash-guard',destination:'mission-states/index.json',additions,expected_result_sha256:hash(JSON.stringify(prospective,null,2)+'\n'),whole_index_replacement_from_stale_copy:false},
 files,source_guards:Object.fromEntries(sourceGuards),deferred_source_guard_checks:[...new Set(deferredSourceGuards)],rows,
 evidence:{root_browser_review:await pin(reviewPath),private_cpu:await pin(join(base,'cpu-verification.json')),user_approval_scope:config.approval_delta,saved_appearance_review:config.saved_appearance_review},
 transaction_requirements:['Root owns live library writer and authoritative publication/browser locks.','Recheck baseline catalog hash, all source guards, staged hashes and target absence under locks before any write.','Copy exact live catalog bytes to a new backup and record absent prior state of all eighteen targets.','Write eight approved models and ten contracts to fresh paths, verify them, then append ten rows to the re-read live catalog; do not substitute a stale complete index.','Atomically replace only the guarded catalog; read back every existing row and new row plus all eighteen hashes.','On failure remove only newly created targets whose hashes still match this plan, and restore the exact backup only if the catalog still matches this transaction. Record failure.'],
 remaining_gates:['Root review and publication permission within authorized scope.','Whole-map neighbor/contact and actor/gameplay integration remain separate; publication does not mark the map complete.','Tac06 archer03 retains no known trigger; no trigger is fabricated.']};
await save(join(out,'plan.json'),transaction);console.log(JSON.stringify({out,files:files.length,additions:additions.length,existing:catalog.entries.length,source_guards:sourceGuards.size,source_contract_validation:'PASS'}));

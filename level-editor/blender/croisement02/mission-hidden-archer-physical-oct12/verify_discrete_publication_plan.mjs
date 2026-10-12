import assert from 'node:assert/strict';
import {readFile,access} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {parseMissionStateCatalog} from '../../../app/src/mission-state-catalog.ts';
export const digest=bytes=>createHash('sha256').update(bytes).digest('hex');
export function checkCatalog(bytes,plan){
 assert.equal(digest(bytes),plan.baseline_catalog.sha256,'Live catalog changed');
 const catalog=JSON.parse(bytes);assert.equal(catalog.entries.length,plan.existing_entries_preserved);
 const additions=plan.catalog_update.additions;
 assert.equal(additions.length,10);assert.equal(plan.files.length,18);
 const ids=new Set(catalog.entries.map(e=>e.id)),destinations=new Set();
 for(const entry of additions){assert.ok(!ids.has(entry.id),'Existing or duplicate entry');ids.add(entry.id);}
 for(const file of plan.files){assert.match(file.destination,/^mission-states\/croisement02\/reviewed-archer03-04-v1\/(models|contracts)\/[A-Za-z0-9_.-]+$/);assert.ok(!destinations.has(file.destination),'Duplicate target');destinations.add(file.destination);assert.equal(file.previous,'absent');}
 for(const entry of additions){const file=plan.files.find(f=>f.destination===entry.contract.path);assert.ok(file,'Contract target absent');assert.equal(file.staged.sha256,entry.contract.sha256);}
 const after={...catalog,entries:[...catalog.entries,...additions]};parseMissionStateCatalog(after);
 assert.equal(digest(JSON.stringify(after,null,2)+'\n'),plan.catalog_update.expected_result_sha256,'Prospective catalog drift');
 assert.deepEqual(after.entries.slice(0,catalog.entries.length),catalog.entries);
 return after;
}
export async function verify(plan,library){
 checkCatalog(await readFile(join(library,'mission-states/index.json')),plan);
 for(const file of plan.files){assert.equal(digest(await readFile(file.staged.path)),file.staged.sha256,'Staged bytes changed');try{await access(join(library,file.destination));assert.fail('Target already exists: '+file.destination)}catch(e){if(e.code!=='ENOENT')throw e}}
 for(const [relative,expected]of Object.entries(plan.source_guards))assert.equal(digest(await readFile(join(library,relative))),expected,'Existing context changed: '+relative);
 assert.equal(digest(await readFile(plan.backup.path)),plan.baseline_catalog.sha256,'Backup changed');
 return {status:'PASS_ROOT_PUBLICATION_PREFLIGHT_NO_WRITES',existing_entries:114,new_entries:10,files:18,source_guards:Object.keys(plan.source_guards).length};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 const [planPath,library]=process.argv.slice(2);assert.ok(planPath&&library,'Provide plan.json and exact live library');
 console.log(JSON.stringify(await verify(JSON.parse(await readFile(planPath)),resolve(library))));
}

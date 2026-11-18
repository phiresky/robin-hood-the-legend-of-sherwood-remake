import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {checkCatalog} from './verify_discrete_publication_plan.mjs';
const out=resolve('level-editor/work/active/croisement02/archer03-04-discrete-delivery-v3/publication-plan-v2');
const plan=JSON.parse(await readFile(join(out,'plan.json'))),bytes=await readFile(plan.backup.path);
checkCatalog(bytes,plan);const checks=[];
for(const kind of ['stale-index','duplicate-entry','overwrite-existing','unsafe-target','duplicate-target','changed-contract-pin','wrong-result-hash']){
 const p=structuredClone(plan);let b=bytes;
 if(kind==='stale-index')b=Buffer.concat([bytes,Buffer.from(' ')]);
 if(kind==='duplicate-entry')p.catalog_update.additions[1].id=p.catalog_update.additions[0].id;
 if(kind==='overwrite-existing')p.catalog_update.additions[0].id=JSON.parse(bytes).entries[0].id;
 if(kind==='unsafe-target')p.files[0].destination='../index.json';
 if(kind==='duplicate-target')p.files[1].destination=p.files[0].destination;
 if(kind==='changed-contract-pin')p.catalog_update.additions[0].contract.sha256='0'.repeat(64);
 if(kind==='wrong-result-hash')p.catalog_update.expected_result_sha256='0'.repeat(64);
 assert.throws(()=>checkCatalog(b,p));checks.push(kind);
}
const receipt={status:'PASS_PUBLICATION_CATALOG_GUARDS',positive_existing_rows:114,negative_cases:checks,canonical_writes:false,limits:['Root live source guards and target absence must still be checked by verify_discrete_publication_plan.mjs under publication lock.']};
await writeFile(join(out,'negative-checks.json'),JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});console.log(JSON.stringify(receipt));

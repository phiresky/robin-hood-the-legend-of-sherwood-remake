import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import vm from 'node:vm';
import {createHash} from 'node:crypto';
import {createServer} from '../../../app/node_modules/vite/dist/node/index.js';
import {discreteViteConfig} from './discrete_vite_config.mjs';
const root=process.cwd(),out=path.resolve(process.argv[2]);await fs.mkdir(out,{recursive:true});
const server=await createServer(discreteViteConfig(root,out,true)),modules=new Map(),records=[];
async function load(url){
 if(modules.has(url))return modules.get(url);
 const result=await server.transformRequest(url);assert.ok(result?.code,'Missing transformed module '+url);
 const m=new vm.SourceTextModule(result.code,{identifier:url});modules.set(url,m);
 records.push({url,sha256:createHash('sha256').update(result.code).digest('hex'),imports:m.dependencySpecifiers});
 return m;
}
try{
 const entry=await load('/@fs'+path.join(root,'level-editor/blender/croisement02/mission-hidden-archer-physical-oct12/discrete_phase_browser.ts'));
 await entry.link(async(specifier,ref)=>{
  const url=specifier.startsWith('/')?specifier:path.posix.resolve(path.posix.dirname(ref.identifier),specifier);
  return load(url);
 });
 assert.ok(records.some(r=>r.url.includes('polygon-clipping')),'Polygon dependency absent');
 assert.ok(records.some(r=>r.url.includes('clipper-lib')),'Clipper dependency absent');
 const report={status:'PASS_ALL_TRANSFORMED_MODULES_LINKED_WITHOUT_EVALUATION',modules:records.length,records,browser_launched:false};
 await fs.writeFile(path.join(out,'module-closure.json'),JSON.stringify(report,null,2)+'\n',{flag:'wx'});
 console.log(JSON.stringify({status:report.status,modules:records.length}));
}finally{await server.close()}

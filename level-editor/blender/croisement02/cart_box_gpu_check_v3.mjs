/** Root-launched private standard-loader verification of the pinned box export. */
import {readFile,writeFile,mkdir,mkdtemp,rm} from 'node:fs/promises';
import {resolve,join,dirname} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {spawn} from 'node:child_process';
if(!process.argv.includes('--prepare-only')&&!process.argv.includes('--admitted'))throw Error('Use cart_box_gpu_admit_v3.py; direct browser launch is disabled');
const root=resolve('.'),wt=resolve(dirname(fileURLToPath(import.meta.url)),'../../..');
const {chromeEndpoint,socketOpen,evaluate}=await import(pathToFileURL(join(root,'level-editor/app/tests/cdp.mjs')));
const base=join(wt,'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart');
const out=join(base,'box-texture-bake-v6/actual-loader-v3');await mkdir(out,{recursive:true});
const candidate=join(base,'box-texture-bake-v6/candidate.glb');const sha=b=>createHash('sha256').update(b).digest('hex');
if(sha(await readFile(candidate))!=='0b11a73c4afbdc1cfb3cd19b6cca3eede23d15ea01154f3ce27506479f1af4fd')throw Error('Candidate hash changed');
const contract=JSON.parse(await readFile(join(wt,'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json')));const e=contract.native.elements.find(e=>e.id==='target17'),f=e.frames[99];
const cfg={baselineToCandidate:[-1330,-53.850616455078125,-471.828857421875],candidate,baseline:join(base,'box-geometry-candidate-v1/candidate.glb'),domain:join(base,'box-texture-input-v1/source-domain.png'),origin:e.display_position.map((v,i)=>v+f.offset[i]),width:f.width,height:f.height,anchor:[1330,53.850616335868835,471.82884216308594]};
if(process.argv.includes('--prepare-only'))await writeFile(join(out,'config.json'),JSON.stringify(cfg));
else if(await readFile(join(out,'config.json'),'utf8')!==JSON.stringify(cfg))throw Error('Frozen config changed');
if(process.argv.includes('--prepare-only'))await writeFile(join(out,'index.html'),`<!doctype html><body style="margin:0;background:#122337"><script type="module" src="/@fs/${join(wt,'level-editor/blender/croisement02/cart_box_gpu_fixture_v3.mjs')}"></script>`);
if(process.argv.includes('--prepare-only')){console.log(JSON.stringify({prepared:out}));process.exit(0);}
const profile=await mkdtemp('/home/phire/.cache/c2box-');const chrome=spawn('/usr/lib/chromium/chromium',['--headless','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader','--remote-debugging-port=0','--user-data-dir='+profile,'http://localhost:5180/@fs/'+join(out,'index.html')],{stdio:['ignore','ignore','pipe']});let logs='',ws;chrome.stderr.on('data',d=>logs+=d);const closed=new Promise(r=>chrome.on('close',r));let id=0;
try{const endpoint=new URL(await chromeEndpoint(chrome));const pages=await(await fetch('http://'+endpoint.host+'/json/list')).json();ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);await socketOpen(ws);let status;for(let n=0;n<120;n++){status=await evaluate(ws,++id,'window.boxProof||null');if(status)break;await new Promise(r=>setTimeout(r,500));}if(!status?.ready){const diagnostic=await evaluate(ws,++id,'window.boxComparisonDiagnostics||null');await writeFile(join(out,'comparison-failure.json'),JSON.stringify({status,diagnostic},null,2));throw Error(JSON.stringify(status));}const report=await evaluate(ws,++id,'window.runBoxProof()');for(const [name,url]of Object.entries(report.images)){await writeFile(join(out,name+'.png'),Buffer.from(url.split(',')[1],'base64'));}delete report.images;await writeFile(join(out,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));if(report.status!=='PASS')process.exitCode=1;
}catch(error){await writeFile(join(out,'failure.json'),JSON.stringify({error:String(error),logs:logs.slice(-4000)},null,2));throw error;}finally{ws?.close();chrome.kill('SIGTERM');await closed;await rm(profile,{recursive:true,force:true});}

"""Root-only preparation: pin real virtual scene discovery, no canonical writes."""
from pathlib import Path
import json,hashlib,shutil,subprocess
I=Path(__file__).resolve().parent
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for kind in ['eight-mission','library']:
 S=I/f'postinstall-{kind}-v3';D=I/f'postinstall-{kind}-v4';D.mkdir(exist_ok=False)
 pins=json.loads((S/'packet-pins.json').read_text())
 for name in pins:
  if name=='root-input/overrides.json':continue
  src=S/name;dst=D/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
 deps=json.loads((D/'root-input/dependencies.json').read_text());virtual=deps.pop('scenes/index.json');library=Path(virtual['path']).parent.parent
 (D/'root-input/dependencies.json').write_text(json.dumps(deps,indent=2)+'\n')
 listing=subprocess.check_output(['node','--input-type=module','-e',"import{readdir}from'node:fs/promises';const names=(await readdir(process.argv[1])).filter(n=>n.endsWith('.rhlos-map.json')).sort((a,b)=>a.localeCompare(b));process.stdout.write(JSON.stringify(names)+'\\n')",str(library/'scenes')])
 runtime=json.loads((D/'root-input/runtime.json').read_text());config=Path(runtime['root'])/'level-editor/app/vite.config.ts'
 scope={'library':str(library),'handler':str(config),'handler_sha256':h(config),'names':json.loads(listing),'response_sha256':hashlib.sha256(listing).hexdigest(),'semantics':'Production serve-library readdir, suffix filter, localeCompare, JSON.stringify + newline; no synthetic index file'}
 (D/'scene-discovery.json').write_text(json.dumps(scope,indent=2)+'\n')
 helper="""import{readFile,readdir}from'node:fs/promises';import{createHash}from'node:crypto';import{join}from'node:path';
const hash=b=>createHash('sha256').update(b).digest('hex');
export async function sceneDiscovery(packet){const p=JSON.parse(await readFile(join(packet,'scene-discovery.json')));if(hash(await readFile(p.handler))!==p.handler_sha256)throw Error('Production scene handler drift');const names=(await readdir(join(p.library,'scenes'))).filter(n=>n.endsWith('.rhlos-map.json')).sort((a,b)=>a.localeCompare(b));if(hash(JSON.stringify(names)+'\\n')!==p.response_sha256)throw Error('Canonical scene listing drift');return p}
export async function checkSceneHTTP(origin,proof){for(const method of ['GET','HEAD']){const r=await fetch(origin+'/library/scenes/index.json',{method});const body=await r.text();if(r.status!==200||!r.headers.get('content-type')?.includes('application/json')||r.headers.get('cache-control')!=='no-cache'||(method==='GET'?hash(body)!==proof.response_sha256:body!==''))throw Error('Production scene route mismatch '+method)}return{status:'PASS_PRODUCTION_FULL_SCENE_DISCOVERY',count:proof.names.length,sha256:proof.response_sha256,handler_sha256:proof.handler_sha256}}
"""
 (D/'scene-discovery.mjs').write_text(helper)
 p=D/'run.mjs';s=p.read_text();s="import{sceneDiscovery,checkSceneHTTP}from'./scene-discovery.mjs';\n"+s
 needle="const dependencyProof=await browserDependencies(root);";assert needle in s;s=s.replace(needle,needle+"\nconst discovery=await sceneDiscovery(packet);process.env.EDITOR_LIBRARY=discovery.library;")
 s=s.replace("if(process.env.CANOPY05_ADMITTED!=='1')", "if(!process.argv.includes('--http-preflight')&&process.env.CANOPY05_ADMITTED!=='1')")
 s=s.replace("await mkdir(out);", "if(!process.argv.includes('--http-preflight'))await mkdir(out);")
 s=s.replace("cacheDir:join(out,'vite-cache')", "cacheDir:join(packet,process.argv.includes('--http-preflight')?'http-preflight-cache':'browser-v1/vite-cache')")
 needle="if(routes[p])";assert needle in s;s=s.replace(needle,"if(p==='/library/scenes/index.json'){next();return}"+needle)
 needle="const origin='http://127.0.0.1:'+server.httpServer.address().port,chrome=spawn";assert needle in s
 s=s.replace(needle,"const origin='http://127.0.0.1:'+server.httpServer.address().port;let sceneReceipt;try{sceneReceipt=await checkSceneHTTP(origin,discovery);await writeFile(join(packet,process.argv.includes('--http-preflight')?'scene-http-preflight.json':'browser-v1/scene-discovery.json'),JSON.stringify(sceneReceipt,null,2))}catch(e){await server.close();throw e}if(process.argv.includes('--http-preflight')){await server.close();console.log(JSON.stringify({...sceneReceipt,server_closed:true,browser_launched:false}));process.exit(0)}const chrome=spawn")
 needle="for(const[path,sha256]of consumed)";assert needle in s;s=s.replace(needle,"await sceneDiscovery(packet);await checkSceneHTTP(origin,discovery);"+needle,1)
 p.write_text(s)
 newpins={str(p.relative_to(D)):h(p) for p in D.rglob('*') if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(newpins,indent=2)+'\n');subprocess.run(['node','--check',str(D/'run.mjs')],check=True)
 print('node '+str(D/'run.mjs')+' --http-preflight',flush=True)
 print('python3 '+str(D/'admit.py'),flush=True)

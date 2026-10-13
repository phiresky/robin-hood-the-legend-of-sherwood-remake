from pathlib import Path
import json,hashlib,shutil,subprocess
L=Path(__file__).resolve().parent.parent;S=L/'root-input';C=L/'collected-v1';D=L/'browser-packet-v1';D.mkdir(exist_ok=False)
I=L.parent/'tree42-source1-current-v1/canonical-integration-v1';T=I/'postinstall-eight-mission-v4'
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for name in json.loads((T/'packet-pins.json').read_text()):
 if name=='root-input/overrides.json':continue
 dst=D/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(T/name,dst)
shutil.copyfile(C/'dependencies.json',D/'root-input/dependencies.json')
cases=json.loads((S/'grouped-scene-integration-cases.json').read_text());missions=[];trace_evidence=[]
for entry in cases['new_contract_entries']:
 contract=json.loads((S/'contracts'/Path(entry['contract']['path']).name).read_text());native=contract['native'];family=contract['families'][0];patch=next(p for p in native['patch_states'] if p['id']==family['patch_ids'][0]);assert len(patch['transition'])==1 and patch['transition'][0]['delay']==1
 trace=C/'traces'/f"{entry['mission']}.jsonl";rows={r['tick']:r for r in map(json.loads,trace.read_text().splitlines())};ticks=[0] if entry['mission']=='Tac02_FoB_EC' else [0,68,69,70,71];batches=[]
 for seq,tick in enumerate(ticks):
  row=rows[tick];p=next(p for p in row['patches'] if p['source_index']==patch['source']['index']);phase='forward' if p['in_transition'] else 'applied' if p['applied'] else 'initial';assert p['sprite']['frame']==0
  expected='initial' if tick<69 else 'forward' if tick<71 else 'applied';assert phase==expected
  # The authored transition has exactly one frame. Both observed transition samples select that frame.
  batch={'mission':entry['mission'],'mission_data_sha256':native['mission_data_sha256'],'level_data_sha256':native['level_data_sha256'],'sequence':seq,'simulation_tick':tick,'samples':[{'kind':'patch','id':patch['id'],'source':patch['source'],'phase':phase,'tick':0}]};batches.append(batch);trace_evidence.append({'mission':entry['mission'],'trace_sha256':h(trace),'native_row':row,'sample':batch,'clock_scope':'Exact observed single frame and phase; no claim of reconstructing subframe counter 65535'})
 missions.append({'mission':entry['mission'],'entry':entry['id'],'contract':contract,'contract_sha256':entry['contract']['sha256'],'batches':batches})
(D/'config.json').write_text(json.dumps({'missions':missions,'static_descriptor_sha256':'f4c6f3b8b26c472825f4e963343695c7b5c8acc18d68b19e91657439559ffcea','static_model_sha256':'a93a08eef15e8b680ff1d2dd7084724d199183430884c2eadd29d8e85b9a8ecb','cart_passage':'PENDING_SEPARATE_WORKER'},separators=(',',':'))+'\n');(D/'trace-samples.json').write_text(json.dumps(trace_evidence,indent=2)+'\n')
shutil.copyfile(L/'recipes/check-fullscene-v1.js',D/'check.js')
p=D/'run.mjs';s=p.read_text();start=s.index(" await command('Page.navigate',{url:origin});let ready=false;");end=s.index("}catch(e){",start)
body=""" const rounds=[];
 for(let round=0;round<2;round++){
  if(round===0)await command('Page.navigate',{url:origin});else await command('Page.reload');let ready=false;
  for(let i=0;i<2400;i++){await new Promise(r=>setTimeout(r,500));const x=await evaluate('({state:document.querySelector("#result")?.textContent,error:window.samplerError})');await writeFile(join(out,'readiness.json'),JSON.stringify({round,...x}));if(x.error||x.state?.startsWith('FAIL'))throw Error(x.error||x.state);if(x.state==='READY'){ready=true;break}}if(!ready)throw Error('Editor timeout');
  await evaluate('void ('+await readFile(join(packet,'check.js'),'utf8')+').then(r=>{window.samplerResult=r;window.samplerDone=true},e=>{window.samplerError=String(e.stack||e);window.samplerDone=true})');let done=false;
  for(let i=0;i<7200;i++){await new Promise(r=>setTimeout(r,500));const x=await evaluate('({done:window.samplerDone,error:window.samplerError,progress:window.samplerProgress,capture:window.combinedCaptureRequested})');await writeFile(join(out,'progress.json'),JSON.stringify({round,...x}));if(x.error)throw Error(x.error);if(x.capture){if(!/^fence-r[01]-[A-Za-z0-9_]+-[0-9]+-(original|contact)$/.test(x.capture.name))throw Error('Capture name');const shot=await command('Page.captureScreenshot',{format:'png',clip:x.capture.clip,captureBeyondViewport:false});await writeFile(join(out,x.capture.name+'.png'),Buffer.from(shot.data,'base64'));await evaluate('window.combinedCaptureRequested=null')}if(x.done){done=true;break}}if(!done)throw Error('Fence full scene timeout');
  const result=await evaluate('window.samplerResult');if(result.status!=='FENCE_FULLSCENE_ROUND_PASS_REQUIRES_ROOT_VISUAL_REVIEW'||result.round!==round)throw Error('Unexpected result');rounds.push(result);await writeFile(join(out,'round-'+round+'.json'),JSON.stringify(result,null,2));
 }
 await sceneDiscovery(packet);await checkSceneHTTP(origin,discovery);for(const[p,sha256]of consumed)if(hash(await readFile(p))!==sha256)throw Error('Consumed resource drift '+p);if(JSON.stringify(await browserDependencies(root))!==JSON.stringify(dependencyProof))throw Error('Browser dependency drift');
 const cfg=JSON.parse(await readFile(join(packet,'config.json')));for(const row of cfg.missions){const found=Object.values(deps).find(r=>r.sha256===row.contract_sha256);if(!found||consumed.get(found.path)!==row.contract_sha256)throw Error('Contract not actually consumed '+row.mission)}
 const result={status:'FENCE_FULLSCENE_AND_RELOAD_PASS_PENDING_ROOT_VISUAL_REVIEW',rounds,cart_passage:'PENDING_SEPARATE_CART_WORKER_NOT_TESTED'};await writeFile(join(out,'result.json'),JSON.stringify(result,null,2));await writeFile(join(out,'consumed-pins.json'),JSON.stringify(Object.fromEntries(consumed),null,2));await writeFile(join(out,'module-pins.json'),JSON.stringify(Object.fromEntries(modules),null,2));console.log(JSON.stringify({status:result.status,rounds:rounds.length}));
"""
s=s[:start]+body+s[end:];p.write_text(s)
(D/'packet-scope.json').write_text(json.dumps({'status':'PREPARED_READ_ONLY_FULLSCENE_FENCE','canonical_writes':False,'source_runtime':str(I/'postinstall-production-runtime-v1'),'overrides':['mission-states/index.json']+[e['contract']['path'] for e in cases['new_contract_entries']],'source_case_manifest_sha256':h(S/'grouped-scene-integration-cases.json'),'cart_passage':'Explicitly excluded; separate worker pending','receiver_contact':'Actual loaded world bounds and source-camera contact captures require root visual review'},indent=2)+'\n')
# Remove stale Tree42 scope metadata before freezing this distinct packet.
(D/'postinstall-scope.json').unlink(missing_ok=True)
pins={str(p.relative_to(D)):h(p) for p in D.rglob('*') if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n')
for f in ['check.js','run.mjs']:subprocess.run(['node','--check',str(D/f)],check=True)
print(D)

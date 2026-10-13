from pathlib import Path
import json,hashlib,shutil
R=Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';P=B/'runtime-actor-preparation-v1';S=B/'runtime-static-receiver-proof-v2';O=B/'runtime-actor-gpu-proof-v1';O.mkdir(exist_ok=False)
def h(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(n,x):(O/n).write_text(json.dumps(x,indent=2)+'\n')
for n in ['run.mjs','admit.py','shared_admission.py','bounded-cdp.mjs','bounded-cdp.test.mjs','dev-dependencies.mjs','dev-dependencies.json','source-snapshot.json','request.json','requests.json']:shutil.copyfile(S/n,O/n)
shutil.copyfile(P/'actor-entry.ts',O/'sampler-entry.ts')
code=(O/'run.mjs').read_text().replace('/home/phire/.cache/c2-tree42-static2','/home/phire/.cache/c2-tree42-actors1').replace("result.status!=='PHYSICAL_MODEL_SAMPLES_EXECUTED_PENDING_VISUAL_AND_RECEIVER_QUALIFICATION'","result.status!=='ACTOR_GPU_DIAGNOSTIC_PASS_PENDING_ROOT_REVIEW'")
start=code.index('for(const[path,b64]of Object.entries(result.files))');end=code.index('for(const[file,expected]of Object.entries(pins))',start)
code=code[:start]+'''for(const[path,b64]of Object.entries(result.files)){if(!/^case-\\d{3}\\.png$/.test(path))throw Error('Unsafe actor result path');await writeFile(join(out,path),Buffer.from(b64,'base64'));}delete result.files;
for(const card of result.cards)if(hash(await readFile(join(out,card.path)))!==card.sha256)throw Error('Saved actor output pin mismatch');
if(result.cards.length!==84||result.checks.some(c=>!c.pass))throw Error('Incomplete actor cases');
await writeFile(join(out,'qualification-result.json'),JSON.stringify(result,null,2));await writeFile(join(out,'production-module-loads.json'),JSON.stringify(modules,null,2));
const cards=result.cards.map(c=>'<figure><figcaption>Phase '+c.phase+' / '+c.probe+'</figcaption><img src="'+c.path+'"></figure>').join('');await writeFile(join(out,'index.html'),'<!doctype html><meta charset="utf-8"><title>Tree42 explicit actor probes</title><style>body{background:#444;color:white;font:14px sans-serif}main{display:grid;grid-template-columns:repeat(3,1fr)}img{max-width:100%;image-rendering:pixelated}figure{margin:8px}</style><h1>Tree42 explicit actor probes</h1><p>Deliberately translated source actor, not a live mission snapshot. S03 audited construction ranks; no Emb05 actor qualification.</p><main>'+cards+'</main>');
'''+code[end:]
code=code.replace('frames:result.manifest.rows.reduce((n,row)=>n+row.frames.length,0)','frames:result.cards.length');(O/'run.mjs').write_text(code)
rootinputs=R/'work/active/croisement02/c2-approved-loops-integration-v1/input/level-editor/library/mission-states/croisement02'
files={'level':P/'level.json','mission':rootinputs/'source/S03_FoB_MP.rhm.json','contract':rootinputs/'reviewed-tree42-motion-v1/contracts/S03_FoB_MP.json','fixture':P/'fixture.json'}
sm=json.loads((S/'browser-v1/manifest.json').read_text());files['static']=S/'browser-v1'/sm['rows'][0]['frames'][0]['color']['path']
for i in range(14):files['native'+str(i)]=B/f'review-v1/native-{i:02}.png'
inputs={key:{'path':'actor-input-'+key,'sha256':h(p)}for key,p in files.items()}
cfg={'version':1,'scope':'Private GPU diagnostic of unchanged actor composition with exact Tree42 source/static images. Explicit translated actor probes use S03 full construction ranks; they are not recorded actor positions or Emb05 qualification.','limits':['V27 geometry pending user approval.','Actor fixture pixels are unchanged Archer art; soldiers:0 provides an audited preview identity/rank, not a claim that its current live sprite equals the fixture.','Source ticks are explicitly supplied phase probes, not delivered native event-clock qualification.','Pixel blend oracle is independent; actor masking is covered by the prior independent packed fixture and explicit boundary checks, not a new independent whole-mission actor oracle.','No live actor AI, shadow policy selection, epoch synchronization or mission-wide composition completion claimed.'],'inputs':inputs};save('actor-config.json',cfg)
routes=json.loads((S/'input-routes.json').read_text());routes['requests.json']=str(O/'requests.json');routes['actor-config.json']=str(O/'actor-config.json');routes.update({inputs[k]['path']:str(p)for k,p in files.items()});save('input-routes.json',routes)
pins={p:v for p,v in json.loads((S/'frozen-inputs.json').read_text()).items()if not p.startswith(str(S)+'/')};pins.update({p:h(p)for p in routes.values()});pins.update({str(p):h(p)for p in O.iterdir()if p.is_file()});save('frozen-inputs.json',pins);save('packet-pins.json',{p.name:h(p)for p in O.iterdir()if p.is_file()});print(O)

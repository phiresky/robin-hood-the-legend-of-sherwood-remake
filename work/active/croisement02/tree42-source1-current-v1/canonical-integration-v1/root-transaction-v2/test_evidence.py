from pathlib import Path
import importlib.util,json,copy,hashlib
D=Path(__file__).resolve().parent;spec=importlib.util.spec_from_file_location('pub',D/'publish.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
T=D/'evidence-fixtures-v3';T.mkdir(exist_ok=False)
def save(path,x):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(x));return path
success=[{'event':'queued'},{'event':'admitted'},{'event':'child-started','detail':{'pid':123}},{'event':'attempt-terminal','detail':{'exit_code':0}},{'event':'released'},{'event':'terminal','detail':{'exit_code':0}}]
results=[]
def case(name,fn,accept):
 try:fn();passed=True
 except RuntimeError:passed=False
 assert passed==accept,name;results.append({'case':name,'status':'PASS'})
case('actual-array-null-SIGTERM-closure',lambda:p.terminal_schema(success,{'server_closed':True,'browser_exit':None}),True)
case('actual-zero-browser-closure',lambda:p.terminal_schema(success,{'server_closed':True,'browser_exit':0}),True)
for name,events,terminal in [('old-JSONL-style',[{'event':'released'}],{'serverClosed':True}),('missing-release',success[:-2]+success[-1:],{'server_closed':True,'browser_exit':None}),('failed-child',[*success[:3],{'event':'attempt-terminal','detail':{'exit_code':1}},*success[4:]],{'server_closed':True,'browser_exit':None}),('missing-browser-status',success,{'server_closed':True}),('unclosed-server',success,{'server_closed':False,'browser_exit':None}),('browser-boolean-status',success,{'server_closed':True,'browser_exit':False}),('browser-crash',success,{'server_closed':True,'browser_exit':1}),('interrupted',[{'event':'signal'},*success],{'server_closed':True,'browser_exit':None})]:case(name,lambda e=events,t=terminal:p.terminal_schema(e,t),False)
# Exercise complete resource/module/publication-catalog closure with private fixtures.
packet=T/'packet';out=packet/'browser-v1';out.mkdir(parents=True);runtime=T/'runtime';(runtime/'level-editor/app/src').mkdir(parents=True);module=runtime/'level-editor/app/src/Editor3D.tsx';module.write_text('fixture');catalog=T/'index.json';catalog.write_text('{}');dep=T/'dependency.js';dep.write_text('fixture');
for n in ['run.mjs','admit.py']:(packet/n).write_text('fixture')
save(packet/'packet-pins.json',{n:p.sha(packet/n)for n in ['run.mjs','admit.py']});save(packet/'root-input/runtime.json',{'root':str(runtime)});save(packet/'admission.json',success);save(out/'terminal.json',{'server_closed':True,'browser_exit':None});save(out/'result.json',{'status':'TREE42_LIBRARY_SELECTION_PALETTE_SAVE_RELOAD_PASS','checks':[{'pass':True}]});save(out/'consumed-pins.json',{str(catalog):p.sha(catalog)});save(out/'module-pins.json',{'level-editor/app/src/Editor3D.tsx':p.sha(module)});save(out/'dependency-preflight.json',{'default_export_shapes':['function']*3,'pins':{str(dep):p.sha(dep)}})
for n in ['library-inserted.png','library-reloaded.png','phase1-result.json']:(out/n).write_text('fixture')
evidence={f'palette_{key}':{'path':str(path),'sha256':p.sha(path)}for key,path in [('admission',packet/'admission.json'),('result',out/'result.json'),('closure',out/'terminal.json')]};review={'pins':{str(f):p.sha(f)for f in packet.rglob('*')if f.is_file()}};plan={'records':[{'target':'/fixture/3d-assets/index.json','source':str(catalog),'new_sha256':p.sha(catalog)}]}
case('complete-palette-resource-closure',lambda:p.browser_gate('palette',evidence,review,plan),True)
bad=copy.deepcopy(review);bad['pins'].pop(str(out/'module-pins.json'));case('missing-root-module-pin',lambda:p.browser_gate('palette',evidence,bad,plan),False)
catalog.write_text('drift');case('consumed-resource-drift',lambda:p.browser_gate('palette',evidence,review,plan),False);catalog.write_text('{}')
(out/'failure.json').write_text('{}');case('failure-receipt-denied',lambda:p.browser_gate('palette',evidence,review,plan),False)
(out/'failure.json').unlink()
missions=[f'Mission{i}' for i in range(8)];save(packet/'config.json',{'missions':[{'mission':m}for m in missions]});model=T/'model.glb';model.write_text('fixture');save(out/'consumed-pins.json',{str(catalog):p.sha(catalog),str(model):p.sha(model)});samples=[{'mission':m,'tick':t,'phase':(t%56)//4}for m in missions for t in range(57)];save(out/'result.json',{'status':'TREE42_EIGHT_MISSION_VIEWPORT_CHECKED_PENDING_ROOT_REVIEW','checks':[{'pass':True}],'samples':samples})
for m in missions:
 for tick in [0,28,56]:(out/f'tree42-{m}-original-{tick}.png').write_text('fixture')
review={'pins':{str(f):p.sha(f)for f in packet.rglob('*')if f.is_file()}};evidence={key.replace('palette_','runtime_'):value for key,value in evidence.items()};plan['records'].append({'target':'/fixture/reviewed-tree42-motion-v1/model.glb','source':str(model),'new_sha256':p.sha(model)})
case('complete-eight-mission-resource-closure',lambda:p.browser_gate('runtime',evidence,review,plan),True)
bad=copy.deepcopy(review);bad['pins'].pop(str(out/'tree42-Mission0-original-0.png'));case('missing-reviewed-phase-capture',lambda:p.browser_gate('runtime',evidence,bad,plan),False)
samples.pop();save(out/'result.json',{'status':'TREE42_EIGHT_MISSION_VIEWPORT_CHECKED_PENDING_ROOT_REVIEW','checks':[{'pass':True}],'samples':samples});case('missing-clock-sample',lambda:p.browser_gate('runtime',evidence,review,plan),False)
report={'status':'PASS','tests':results,'canonical_writes':False};save(T/'report.json',report);print(json.dumps(report))

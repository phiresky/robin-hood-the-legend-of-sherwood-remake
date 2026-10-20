from pathlib import Path
import json,hashlib,copy
L=Path('work/active/york/tree42-worker-resume-v1');N=L/'current-context-drift-oct20-v1';O=L/'eight-house-root-publication-rebased-oct20-v1';O.mkdir(exist_ok=True);P=L/'eight-house-root-publication-oct20-v1';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();read=lambda p:json.loads(p.read_text())
def diff(a,b,p=''):
 if type(a)!=type(b):return[(p,a,b)]
 if isinstance(a,dict):return sum([diff(a.get(k),b.get(k),p+'/'+k)for k in a.keys()|b.keys()],[])
 if isinstance(a,list):return sum([diff(x,y,p+'/'+str(i))for i,(x,y)in enumerate(zip(a,b))],[])if len(a)==len(b)else[(p,a,b)]
 return []if a==b else[(p,a,b)]
T=read(N/'transfer.json');changes=[]
for r in T['changed']:
 old=L/'eight-house-browser-packet-oct20-v1/private-library'/r['frozen']['descriptor'];new=N/'level-editor/library'/r['current']['descriptor'];assert sha(old)==r['frozen']['descriptor_sha256'];assert sha(new)==r['current']['descriptor_sha256'];ds=diff(read(old),read(new));assert all(p.startswith('/gameplay/')for p,a,b in ds);changes.append({'asset':r['id'],'descriptor_changes':ds,'before_sha256':sha(old),'after_sha256':sha(new)})
source=N/'level-editor/library/scenes/york.rhlos-map.json';base=read(source);proposed=copy.deepcopy(base);plan=read(P/'transaction.json');patch=plan['scene_patch']['patch']
for r in patch:
 entries=[x for x in proposed['assetSources']if x['id']==r['asset_id']];assert len(entries)==1;assert entries[0]==r['before'];entries[0].update(r['after'])
ds=diff(base,proposed);assert len(ds)==16;assert all(p.endswith('/model_sha256')or p.endswith('/descriptor_sha256')for p,a,b in ds)
f=O/'proposed-york.rhlos-map.json';f.write_text(json.dumps(proposed,indent=2)+'\n');plan['scene_patch']['baseline_sha256']=sha(source);plan['scene_patch']['proposed_sha256']=sha(f);plan['proposed_scene']={'path':str(f),'sha256':sha(f),'bytes':f.stat().st_size};plan['status']='REBASED_READY_FOR_ROOT_REVIEW';plan['context_drift']={'changes':changes,'preserved':True,'scope':'All seven changes are gameplay descriptors; no GLB, geometry, UV, material or transform change. Existing browser proves eight-house static candidate interactions only. Changed lane/light gameplay semantics require separate installed/runtime proof, not inferred from earlier browser.'};plan['original_candidate_browser_result_sha256']='a96808489eb18f9b41fbba1c07b4e353d89fedbd08adcbfec608f19995f470b0';(O/'transaction.json').write_text(json.dumps(plan,indent=2)+'\n');print(sha(O/'transaction.json'),sha(source),sha(f))

from pathlib import Path
import json,hashlib,math,struct,subprocess
import numpy as np
R=Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';I=B/'coherent-owner-body-v26';P=B/'coherent-geometry-review-v26-v2';old=B/'coherent-owner-proof-v26';assert not P.exists();P.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns)
rootpoints=[]
for ni,p,pos,idx in ns['primitives']:
 local=np.c_[pos,np.ones(len(pos))]@ (np.linalg.inv(ns['frame']@ns['place'])@ns['world'][ni]).T;rootpoints.append(local[:,:3])
cloud=np.concatenate(rootpoints);center=(cloud.min(0)+cloud.max(0))/2;center[2]=0
base=json.loads((B/'capture/request.json').read_text());placement=np.array(base['placement']['matrix']).reshape(4,4,order='F');requests=[];labels=[];routes={};bounds=[]
for phase in [0,7]:
 for kind in ['original','candidate']:
  path=B/'input/model.glb'if kind=='original'else I/f'phase-{phase:02}.glb';raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
  def acc(i):
   a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype='<f4',count=a['count']*3,offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,3).astype(float)
  for degrees in [0,90,180,270]:
   angle=math.radians(degrees);rotation=np.eye(4);rotation[:2,:2]=[[round(math.cos(angle)), -round(math.sin(angle))],[round(math.sin(angle)),round(math.cos(angle))]];rotation[:3,3]=center-rotation[:3,:3]@center;place=placement@rotation;world={}
   def visit(i,parent):
    world[i]=parent@ns['mat'](g['nodes'][i])
    for child in g['nodes'][i].get('children',[]):visit(child,world[i])
   for i in g['scenes'][g.get('scene',0)]['nodes']:visit(i,ns['frame']@place)
   for ni,node in enumerate(g['nodes']):
    if 'mesh'not in node:continue
    for primitive in g['meshes'][node['mesh']]['primitives']:
     pos=acc(primitive['attributes']['POSITION'])
     if ni==0 and phase:pos+=acc(primitive['targets'][phase-1]['POSITION'])
     w=(np.c_[pos,np.ones(len(pos))]@world[ni].T)[:,:3];bounds.append(np.c_[w[:,0],w[:,2]*math.sin(math.radians(35))-w[:,1]*math.cos(math.radians(35))])
   req=json.loads(json.dumps(base));matrix=[int(x)if float(x).is_integer()else float(x)for x in place.flatten(order='F')];req['placement']={'matrix':matrix,'sha256':hashlib.sha256(json.dumps(matrix,separators=(',',':')).encode()).hexdigest()};alias=kind+'-'+str(phase)+'.glb';routes[alias]=str(path);req['model']={'path':alias,'sha256':sha(path)};req['rows'][0]['frames']=[base['rows'][0]['frames'][phase]];req['rows'][0]['action_done_frame']=0;requests.append(req);labels.append({'index':len(labels),'model':kind,'phase':phase,'azimuth_relative_to_original':degrees,'original_camera':degrees==0})
points=np.concatenate(bounds);lo=np.floor(points.min(0)-12).astype(int);hi=np.ceil(points.max(0)+12).astype(int);assert np.all(lo>=0)and np.all(hi<=[1792,1152]),(lo,hi);crop=[*lo.tolist(),*(hi-lo).tolist()]
for req in requests:req['crop']=crop
routes.update({k:v for k,v in json.loads((B/'capture/input-routes.json').read_text()).items()if k in[base['source']['path'],base['receiver']['path']]});save(P/'requests.json',requests);routes['requests.json']=str(P/'requests.json');save(P/'request.json',requests[0]);save(P/'input-routes.json',routes);save(P/'view-labels.json',{'views':labels,'matching_uncropped_crop':crop,'limits':['Geometry comparison only. Rotated views are not native source/receiver qualification.','Original remains frame0 artwork with original morph; candidate uses independent native perphase artwork.','3013 closed original-grid components, not one connected canopy.','21unit inferred ray translation and0.75unit staticcorner extension are unapproved.']})
for name in ['run.mjs','admit.py','shared_admission.py','dev-dependencies.mjs','dev-dependencies.json','bounded-cdp.mjs','bounded-cdp.test.mjs','sampler-entry.ts','source-snapshot.json']:(P/name).write_bytes((old/name).read_bytes())
p=P/'sampler-entry.ts';p.write_text(p.read_text().replace('requests.length!==14','requests.length!==16').replace('Expected14 phase requests','Expected16 geometry review requests').replace('action_done_frame:13','action_done_frame:15'))
p=P/'run.mjs';p.write_text(p.read_text().replace('c2-tree42-v26','c2-tree42-geometry-v26').replace('frames:14,','frames:16,').replace('Tree42 full14phase candidate','Tree42 original and coherent geometry comparison').replace("const cards=result.manifest", "const viewLabels=JSON.parse(await readPinned(join(packet,'view-labels.json'))).views;const cards=result.manifest").replace("'Source row 0 / frame '","'View '").replace("'<figure><figcaption>Source row 0 / frame '+i+' · clip '+f.provenance.clip_time_seconds+'s</figcaption>","'<figure><figcaption>'+viewLabels[i].model+' / phase '+viewLabels[i].phase+' / azimuth '+viewLabels[i].azimuth_relative_to_original+'°</figcaption>"))
pins={str(p):sha(p)for p in P.iterdir()if p.is_file()};pins.update({v:sha(Path(v))for v in routes.values()});pins[str(I/'saved-topology-and-representation-proof.json')]=sha(I/'saved-topology-and-representation-proof.json');save(P/'frozen-inputs.json',pins);save(P/'packet-pins.json',{p.name:sha(p)for p in P.iterdir()if p.is_file()and p.name!='packet-pins.json'})
print('16 geometry views, source camera first in each row, matching crop',crop,flush=True);subprocess.run(['python3',str(P/'admit.py'),'--verify-only'],cwd=R,check=True)

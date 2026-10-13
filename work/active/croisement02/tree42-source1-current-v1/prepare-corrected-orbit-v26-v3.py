from pathlib import Path
import json,hashlib,math,struct,subprocess
import numpy as np
R=Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';I=B/'coherent-owner-body-v26';P=B/'coherent-geometry-review-v26-v3';old=B/'coherent-owner-proof-v26';assert not P.exists();P.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns)
wood=[]
for ni,p,pos,idx in ns['primitives']:
 if p['material'] not in [3,4]:continue
 w=(np.c_[pos,np.ones(len(pos))]@ns['world'][ni].T)[:,:3];wood.append(w)
wood=np.concatenate(wood);bottom=wood[wood[:,1]<=np.percentile(wood[:,1],2)].mean(0);top=wood[wood[:,1]>=np.percentile(wood[:,1],98)].mean(0)
center=np.array([bottom[0],0.,bottom[2]]);assert top[1]>bottom[1]+100
orientation=[]
base=json.loads((B/'capture/request.json').read_text());placement=np.array(base['placement']['matrix']).reshape(4,4,order='F');requests=[];labels=[];routes={};bounds=[]
for phase in [0,7]:
 for kind in ['original','candidate']:
  path=B/'input/model.glb'if kind=='original'else I/f'phase-{phase:02}.glb';raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
  def acc(i):
   a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype='<f4',count=a['count']*3,offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,3).astype(float)
  for degrees in [0,90,180,270]:
   angle=math.radians(degrees);rotation=np.eye(4);c=round(math.cos(angle));sn=round(math.sin(angle));rotation[:3,:3]=[[c,0,sn],[0,1,0],[-sn,0,c]];rotation[:3,3]=center-rotation[:3,:3]@center
   # Rotate about the actual bake-world vertical Y, conjugating through the existing frame.
   place=placement.copy() if degrees==0 else np.linalg.inv(ns['frame'])@rotation@ns['frame']@placement
   effective=ns['frame']@place@np.linalg.inv(ns['frame']@placement);up=effective[:3,:3]@np.array([0.,1.,0.]);assert np.max(np.abs(up-[0,1,0]))<1e-12
   wb=effective@np.r_[bottom,1];wt=effective@np.r_[top,1];screen_delta=(wt[2]-wb[2])*math.sin(math.radians(35))-(wt[1]-wb[1])*math.cos(math.radians(35));assert screen_delta<0
   orientation.append({'index':len(orientation),'phase':phase,'model':kind,'azimuth':degrees,'world_up':up.tolist(),'trunk_base':wb[:3].tolist(),'trunk_top':wt[:3].tolist(),'trunk_vertical_height':float(wt[1]-wb[1]),'trunk_screen_top_minus_base_y':float(screen_delta),'original_placement_exact':bool(np.array_equal(place,placement))if degrees==0 else None})
   world={}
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
save(P/'orbit-cpu-proof.json',{'status':'PASS_BAKE_WORLD_Y_ORBIT','axis':[0,1,0],'axis_space':'After production bake frame, before camera projection','pivot':center.tolist(),'base_trunk_anchor':bottom.tolist(),'top_trunk_anchor':top.tolist(),'bounds':{'minimum':points.min(0).tolist(),'maximum':points.max(0).tolist(),'crop':crop,'minimum_pixel_margin':float(min((points.min(0)-lo).min(),(hi-points.max(0)).min()))},'rows':orientation,'limits':['CPU matrix/bounds proof; actual rendered views remain pending','Original angle0 placement bytes and camera are unchanged; only common review crop is wider','Geometry/artwork approval remains HOLD']})
for req in requests:
 raw=json.dumps(req['placement']['matrix']);node=subprocess.run(['node','--input-type=module','-e',"import crypto from 'node:crypto'; console.log(crypto.createHash('sha256').update(JSON.stringify(JSON.parse(process.argv[1]))).digest('hex'))",raw],check=True,text=True,capture_output=True);req['placement']['sha256']=node.stdout.strip()
routes.update({k:v for k,v in json.loads((B/'capture/input-routes.json').read_text()).items()if k in[base['source']['path'],base['receiver']['path']]});save(P/'requests.json',requests);routes['requests.json']=str(P/'requests.json');save(P/'request.json',requests[0]);save(P/'input-routes.json',routes);save(P/'view-labels.json',{'views':labels,'matching_uncropped_crop':crop,'limits':['Geometry comparison only. Rotated views are not native source/receiver qualification.','Original remains frame0 artwork with original morph; candidate uses independent native perphase artwork.','3013 closed original-grid components, not one connected canopy.','21unit inferred ray translation and0.75unit staticcorner extension are unapproved.']})
for name in ['run.mjs','admit.py','shared_admission.py','dev-dependencies.mjs','dev-dependencies.json','bounded-cdp.mjs','bounded-cdp.test.mjs','sampler-entry.ts','source-snapshot.json']:(P/name).write_bytes((old/name).read_bytes())
p=P/'sampler-entry.ts';p.write_text(p.read_text().replace('requests.length!==14','requests.length!==16').replace('Expected14 phase requests','Expected16 geometry review requests').replace('action_done_frame:13','action_done_frame:15'))
p=P/'run.mjs';p.write_text(p.read_text().replace('c2-tree42-v26','c2-tree42-orbit-v26-v3').replace('frames:14,','frames:16,').replace('Tree42 full14phase candidate','Tree42 original and coherent geometry comparison').replace("const cards=result.manifest", "const viewLabels=JSON.parse(await readPinned(join(packet,'view-labels.json'))).views;const cards=result.manifest").replace("'Source row 0 / frame '","'View '").replace("'<figure><figcaption>Source row 0 / frame '+i+' · clip '+f.provenance.clip_time_seconds+'s</figcaption>","'<figure><figcaption>'+viewLabels[i].model+' / phase '+viewLabels[i].phase+' / azimuth '+viewLabels[i].azimuth_relative_to_original+'°</figcaption>"))
pins={str(p):sha(p)for p in P.iterdir()if p.is_file()};pins.update({v:sha(Path(v))for v in routes.values()});pins[str(I/'saved-topology-and-representation-proof.json')]=sha(I/'saved-topology-and-representation-proof.json');save(P/'frozen-inputs.json',pins);save(P/'packet-pins.json',{p.name:sha(p)for p in P.iterdir()if p.is_file()and p.name!='packet-pins.json'})
print('16 geometry views, source camera first in each row, matching crop',crop,flush=True);subprocess.run(['python3',str(P/'admit.py'),'--verify-only'],cwd=R,check=True)

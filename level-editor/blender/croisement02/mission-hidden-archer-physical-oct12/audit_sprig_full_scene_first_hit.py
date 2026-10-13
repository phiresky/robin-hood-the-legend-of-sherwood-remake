"""CPU ray/coverage diagnosis of a saved local parent reconstruction."""
from pathlib import Path
import json,io,sys,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';C=BASE/(sys.argv[1] if len(sys.argv)>1 else 'connected-sprig-candidate-v4');OUT=BASE/'connected-sprig-candidate-v4/parent-context-v4';r=np.deg2rad(35)
context,cb=load(OUT/'retained-tree04-context.glb');context_nodes=[0,1,2]
if len(sys.argv)>2:
 OUT=(BASE/sys.argv[2] if '/' in sys.argv[2] else BASE/'connected-sprig-candidate-v4'/sys.argv[2]);cb=(OUT/'shared.bin').read_bytes();context_nodes=[0,1,2,3]
inputs=BASE/'temporal-v3-diagnostic-input/input';manifest=json.loads((inputs.parent/'original/browser-v1/manifest.json').read_text());yy,xx=np.mgrid[9:40,490:526];points=np.c_[xx.ravel()+.5,yy.ravel()+.5];cache={}
def trace(d,b,nodes,frame,points):
 depth=np.full(len(points),-np.inf);rgb=np.zeros((len(points),4),np.uint8);geometric=np.zeros(len(points),bool)
 sampler=d['animations'][0]['samplers'][0];times=arr(d,b,sampler['input']).ravel();weights=arr(d,b,sampler['output']).reshape(len(times),-1)[frame]
 for ni in nodes:
  node=d['nodes'][ni];W=matrix(node)
  for p in d['meshes'][node['mesh']]['primitives']:
   pos=arr(d,b,p['attributes']['POSITION']).astype(float)
   for target,w in zip(p.get('targets',[]),weights):pos+=arr(d,b,target['POSITION'])*w
   world=(np.c_[pos,np.ones(len(pos))]@W.T)[:,:3];q=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r),world[:,1]*np.sin(r)+world[:,2]*np.cos(r)]
   ids=arr(d,b,p['indices']).reshape(-1,3) if 'indices'in p else np.arange(len(pos)).reshape(-1,3);t=q[ids];uv=arr(d,b,p['attributes']['TEXCOORD_0'])[ids];lo=t[:,:,:2].min(1);hi=t[:,:,:2].max(1)
   raw=image_bytes(d,b,p['material']);key=hash(raw)
   if key not in cache:cache[key]=np.asarray(Image.open(io.BytesIO(raw)).convert('RGBA'))
   im=cache[key];mat=d['materials'][p['material']];cut=mat.get('alphaCutoff',.5) if mat.get('alphaMode')=='MASK' else 0
   for pi,point in enumerate(points):
    use=np.flatnonzero((lo[:,0]<=point[0])&(hi[:,0]>=point[0])&(lo[:,1]<=point[1])&(hi[:,1]>=point[1]))
    if not len(use):continue
    tri=t[use];u=tri[:,1,:2]-tri[:,0,:2];v=tri[:,2,:2]-tri[:,0,:2];z=point-tri[:,0,:2];den=u[:,0]*v[:,1]-u[:,1]*v[:,0];valid=(abs(den)>1e-12)&(True if ('--respect-sidedness' not in sys.argv or mat.get('doubleSided',False)) else den*np.sign(np.linalg.det(W[:3,:3]))<0)
    a=np.divide(z[:,0]*v[:,1]-z[:,1]*v[:,0],den,out=np.zeros_like(den),where=valid);c=np.divide(u[:,0]*z[:,1]-u[:,1]*z[:,0],den,out=np.zeros_like(den),where=valid);inside=valid&(a>=-1e-7)&(c>=-1e-7)&(a+c<=1+1e-7)
    if not inside.any():continue
    geometric[pi]=True;use=use[inside];bary=np.c_[1-a[inside]-c[inside],a[inside],c[inside]];dist=(t[use,:,2]*bary).sum(1);tex=(uv[use]*bary[:,:,None]).sum(1);xy=np.floor(tex*[im.shape[1],im.shape[0]]).astype(int);xy[:,0]=np.clip(xy[:,0],0,im.shape[1]-1);xy[:,1]=np.clip(xy[:,1],0,im.shape[0]-1);rgba=im[xy[:,1],xy[:,0]];ok=(rgba[:,3]/255>cut)&(dist>depth[pi])
    if ok.any():j=np.flatnonzero(ok)[np.argmax(dist[ok])];depth[pi]=dist[j];rgb[pi]=rgba[j]
 return depth,rgb,geometric
background=np.asarray(Image.open(ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png').convert('RGBA'))
rows=[]
for frame in range(14):
 if len(sys.argv)>2:context=json.loads((OUT/f'frame-{frame:02}.gltf').read_text())
 d,b=load(C/f'frame-{frame:02}.glb');original=np.array(Image.open(inputs.parent/'original/browser-v1'/manifest['rows'][0]['frames'][frame]['color']['path']));scope=original[9:40,490-104:526-104,3].ravel()>0;native=np.array(Image.open(inputs/f'independent-native-windows/frame-{frame:02}-source-window.png')).reshape(-1,4);owner=scope&(native[:,3]>0);receiver=scope&~owner
 # Analyze the fixed original scope; also inspect the entire proposed neighborhood.
 selected=scope|((points[:,0]>=497)&(points[:,0]<515)&(points[:,1]>=14)&(points[:,1]<29));sp=points[selected]
 od,oc,og=trace(d,b,[0],frame,sp);ld,lc,lg=trace(context,cb,[0],frame,sp);oc=np.where((od>=ld)[:,None],oc,lc);od=np.maximum(od,ld);og|=lg;rd,rc,rg=trace(d,b,[1],frame,sp);pd,pc,pg=trace(context,cb,[1,2,3],frame,sp);sd=np.maximum(rd,pd);o=owner[selected];re=receiver[selected]
 row=dict(frame=frame,owner_extra_after_alpha=int((re&np.isfinite(od)).sum()),owner_extra_positions=sp[re&np.isfinite(od)].tolist(),owner_missing_positions=sp[o&~og].tolist(),owner_missing_geometry=int((o&~og).sum()),receiver_missing_geometry=int((re&~(rg|pg)).sum()),receiver_missing_after_alpha=int((re&~np.isfinite(sd)).sum()),owner_occluded_by_static=int((o&np.isfinite(od)&(sd>od+1e-5)).sum()),owner_missing_after_alpha=int((o&~np.isfinite(od)).sum()),owner_occluded_positions=sp[o&np.isfinite(od)&(sd>od+1e-5)].tolist(),receiver_missing_positions=sp[re&~np.isfinite(sd)].tolist(),neighborhood_geometry_uncovered=sp[~(og|rg|pg)].tolist())
 expected=background[sp[:,1].astype(int),sp[:,0].astype(int)];static_rgba=np.where((rd>=pd)[:,None],rc,pc);row['background_rgba_difference_positions']=sp[re&np.isfinite(sd)&(static_rgba!=expected).any(1)].tolist();row['cpu_nearest_background_rgba_differences']=int((re&np.isfinite(sd)&(static_rgba!=expected).any(1)).sum());row['cpu_nearest_owner_rgba_differences']=int((o&np.isfinite(od)&(oc!=native[selected]).any(1)).sum());visible_owner=np.isfinite(od)&(od>=sd);full_depth=np.maximum(od,sd);full_rgba=np.where(visible_owner[:,None],oc,static_rgba);expected_full=np.where(o[:,None],native[selected],expected);valid=o|re
 row['full_scene_visible_role_mismatches']=int((valid&(visible_owner!=o)).sum());row['full_scene_rgba_mismatches']=int((valid&(full_rgba!=expected_full).any(1)).sum());row['full_scene_missing']=int((valid&~np.isfinite(full_depth)).sum())
 extra=re&np.isfinite(od);row['isolated_owner_extra_witnesses']=[dict(art_pixel=sp[i].tolist(),owner_camera_depth=float(od[i]),receiver_camera_depth=float(sd[i]),visible_role='source-owner' if visible_owner[i] else 'static-receiver',full_rgba=full_rgba[i].tolist(),native_background_rgba=expected[i].tolist())for i in np.flatnonzero(extra)]
 row['scope_pixels']=int(valid.sum());rows.append(row);print(frame,row['receiver_missing_geometry'],row['owner_occluded_by_static'],flush=True)
(C/'cpu-full-scene-first-hit-witnesses.json').write_text(json.dumps(dict(status='CPU_FULL_SCENE_FIRST_HIT_EVIDENCE_NOT_BROWSER',respects_material_sidedness=True,rows=rows,limits=['Camera-ray depth selects nearest visible surface; this is not map-ground depth PNG sorting.','Isolated extra surfaces may be legitimately hidden; they are preserved.','Nearest texture CPU results require actual production sampler confirmation.','Independent native source/background attribution and untouched comparator scope remain fixed.']),indent=2)+'\n')

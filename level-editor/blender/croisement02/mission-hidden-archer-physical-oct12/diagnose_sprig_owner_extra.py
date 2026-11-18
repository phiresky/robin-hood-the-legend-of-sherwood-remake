"""CPU ray/coverage diagnosis of a saved local parent reconstruction."""
from pathlib import Path
import json,io,sys,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';C=BASE/(sys.argv[1] if len(sys.argv)>1 else 'connected-sprig-candidate-v4');OUT=C/'parent-context-v5';r=np.deg2rad(35)
cb=(OUT/'shared.bin').read_bytes();inputs=BASE/'temporal-v3-diagnostic-input/input';manifest=json.loads((inputs.parent/'original/browser-v1/manifest.json').read_text());yy,xx=np.mgrid[9:40,490:526];points=np.c_[xx.ravel()+.5,yy.ravel()+.5];cache={}
def trace(d,b,nodes,frame,points):
 depth=np.full(len(points),-np.inf);rgb=np.zeros((len(points),4),np.uint8);geometric=np.zeros(len(points),bool);identity=np.full((len(points),3),-1,int)
 sampler=d['animations'][0]['samplers'][0];times=arr(d,b,sampler['input']).ravel();weights=arr(d,b,sampler['output']).reshape(len(times),-1)[frame]
 for ni in nodes:
  node=d['nodes'][ni];W=matrix(node)
  for primitive_id,p in enumerate(d['meshes'][node['mesh']]['primitives']):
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
    tri=t[use];u=tri[:,1,:2]-tri[:,0,:2];v=tri[:,2,:2]-tri[:,0,:2];z=point-tri[:,0,:2];den=u[:,0]*v[:,1]-u[:,1]*v[:,0];valid=(abs(den)>1e-12)&(True if mat.get('doubleSided',False) else den*np.sign(np.linalg.det(W[:3,:3]))<0)
    a=np.divide(z[:,0]*v[:,1]-z[:,1]*v[:,0],den,out=np.zeros_like(den),where=valid);c=np.divide(u[:,0]*z[:,1]-u[:,1]*z[:,0],den,out=np.zeros_like(den),where=valid);inside=valid&(a>=-1e-7)&(c>=-1e-7)&(a+c<=1+1e-7)
    if not inside.any():continue
    geometric[pi]=True;use=use[inside];bary=np.c_[1-a[inside]-c[inside],a[inside],c[inside]];dist=(t[use,:,2]*bary).sum(1);tex=(uv[use]*bary[:,:,None]).sum(1);xy=np.floor(tex*[im.shape[1],im.shape[0]]).astype(int);xy[:,0]=np.clip(xy[:,0],0,im.shape[1]-1);xy[:,1]=np.clip(xy[:,1],0,im.shape[0]-1);rgba=im[xy[:,1],xy[:,0]];ok=(rgba[:,3]/255>cut)&(dist>depth[pi])
    if ok.any():j=np.flatnonzero(ok)[np.argmax(dist[ok])];depth[pi]=dist[j];rgb[pi]=rgba[j];identity[pi]=[ni,primitive_id,int(use[j])]
 return depth,rgb,geometric,identity
rows=[]
for frame in range(14):
 context=json.loads((OUT/f'frame-{frame:02}.gltf').read_text());d,b=load(C/f'frame-{frame:02}.glb');points=np.array([[513.5,25.5],[506.5,20.5],[513.5,24.5],[506.5,26.5]])
 row=dict(frame=frame,hits=[])
 for label,doc,raw,nodes in [('new_owner',d,b,[0]),('retained_crown',context,cb,[0])]:
  depth,rgba,geometry,identity=trace(doc,raw,nodes,frame,points)
  for i,point in enumerate(points):
   node,primitive,triangle=identity[i];material=None
   if node>=0:material=doc['materials'][doc['meshes'][doc['nodes'][node]['mesh']]['primitives'][primitive]['material']].get('name')
   row['hits'].append(dict(point=point.tolist(),source=label,depth=float(depth[i]) if np.isfinite(depth[i]) else None,rgba=rgba[i].tolist(),identity=identity[i].tolist(),material=material))
 rows.append(row)
(C/'owner-extra-culled-hit-diagnosis.json').write_text(json.dumps(dict(status='CPU_CULLED_SOURCE_OWNER_EXTRA_ATTRIBUTION',rows=rows),indent=2)+'\n');print(json.dumps(rows))

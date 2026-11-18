"""Audit centerline crossings of actual projected/cambered foliage alpha."""
from pathlib import Path
import sys,json,io
import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_retained_receiver_leaf_proof import load,arr
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';phase=sys.argv[1];OUT=B/'remaining-state-geometry-v31'/phase;frame=next(r['frame'] for r in json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())['rows'] if r['phase']==phase);ox,oy=np.array(frame['top_left'])-1;sw,sh=np.array(frame['size'])+2
d=np.load(OUT/'art-depth-mesh.npz');v=d['vertices'];f=d['triangles'];a=f.ravel();bb=f[:,[1,2,0]].ravel();n,labels=connected_components(coo_matrix((np.ones(len(a)),(a,bb)),shape=(len(v),len(v))),directed=False);assert n>=32
controls=json.loads((OUT/'support-spec.json').read_text())['controls'];source=np.array(Image.open(B/f'four-reference-state-inputs-v26/{phase}-known-source.png').convert('RGBA'))[:,:,3];rows=[]
for k in range(8):
 ref=['leicester-southeast-cottage-tree','leicester-moat-bank-tree'][k%2];g,z=load(B.parent/'permitted-reference-transfer-oct13-v1/models'/ref/'model.glb');prim=next(p for m in g['meshes'] for p in m['primitives'] if f'lobe{k:02} source' in g['materials'][p['material']]['name']);keys={}
 for uv in arr(g,z,prim['attributes']['TEXCOORD_0']):
  key=tuple(np.round(uv,6))
  if key not in keys:keys[key]=len(keys)
 local=np.array(list(keys));local[:,1]=1-local[:,1]
 ids=np.where(labels==3*k)[0];assert len(ids)==162;offset=ids[0];triids=f[np.all(labels[f]==3*k,axis=1)]-offset;q=v[ids];tri=q[triids];nfront=128;uvloops=[];materials=[]
 for j,face in enumerate(triids):
  if j<nfront:uv=np.c_[(q[face,0]-ox)/sw,1-(q[face,1]-oy)/sh];material=0
  elif j<2*nfront:uv=local[face-81];material=1
  else:
   base=np.unique(face%81);assert len(base)==2;along_x=abs(q[base[0],0]-q[base[1],0])>abs(q[base[0],1]-q[base[1],1]);uv=[]
   for index in face:
    u,t=local[index%81];uv.append((u,1 if index<81 else 0) if along_x else (1 if index<81 else 0,t))
   uv=np.array(uv);material=1
  uvloops.append(uv);materials.append(material)
 uvloops=np.array(uvloops);rear=np.array(Image.open(OUT/f'lobe-{k}-inferred-alpha.png').convert('RGBA'))[:,:,3];hits=[]
 for ci,control in enumerate(controls):
  start=np.array(control['start']);direction=np.array(control['end'])-start;e1=tri[:,1]-tri[:,0];e2=tri[:,2]-tri[:,0];h=np.cross(np.broadcast_to(direction,e2.shape),e2);det=np.einsum('ij,ij->i',e1,h);valid=np.abs(det)>1e-10;inv=np.divide(1,det,out=np.zeros_like(det),where=valid);s=start-tri[:,0];u=inv*np.einsum('ij,ij->i',s,h);cross=np.cross(s,e1);w=inv*(cross@direction);t=inv*np.einsum('ij,ij->i',e2,cross);ok=valid&(u>=-1e-8)&(w>=-1e-8)&(u+w<=1+1e-8)&(t>=0)&(t<=1)
  for j in np.where(ok)[0]:
   uv=uvloops[j,0]*(1-u[j]-w[j])+uvloops[j,1]*u[j]+uvloops[j,2]*w[j];im=source if materials[j]==0 else rear;x=int(np.floor(uv[0]*im.shape[1]));y=int(np.floor((1-uv[1])*im.shape[0]));alpha=int(im[y,x]) if 0<=x<im.shape[1] and 0<=y<im.shape[0] else 0;hits.append(dict(control=ci,face=int(j),alpha=alpha,point=(start+t[j]*direction).tolist(),surface='source' if materials[j]==0 else 'inferred'))
 rows.append(dict(lobe=k,opaque_axis_crossings=sum(h['alpha']>=128 for h in hits),nonzero_axis_crossings=sum(h['alpha']>0 for h in hits),crossings=hits))
r=dict(scope='Support-axis boundary crossings sampled against actual per-face alpha; branch radius and transverse surfaces excluded. This is not GPU or animation qualification.',rows=rows,all_lobes_have_opaque_axis_crossing=all(r['opaque_axis_crossings'] for r in rows));(OUT/'alpha-contact-audit.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps([{k:r[k] for k in ['lobe','opaque_axis_crossings','nonzero_axis_crossings']} for r in rows]))

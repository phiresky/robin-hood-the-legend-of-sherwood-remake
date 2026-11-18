"""Derive front separation from exact projected triangle-overlap vertices.

This is a private depth bound, not permission to move any model. Edge-on
triangles are excluded; adjacent nondegenerate faces still bound closed solids.
"""
import argparse,hashlib,json
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,load
from cart_panel_source_occlusion import BASIS

def cross(a,b):return a[...,0]*b[...,1]-a[...,1]*b[...,0]
def maximum_gap(av,af,bv,bf):
 a=(av@BASIS.T)[af];b=(bv@BASIS.T)[bf];a=a[np.abs(cross(a[:,1,:2]-a[:,0,:2],a[:,2,:2]-a[:,0,:2]))>1e-8];b=b[np.abs(cross(b[:,1,:2]-b[:,0,:2],b[:,2,:2]-b[:,0,:2]))>1e-8];centers=b[:,:,:2].mean(1);radii=np.linalg.norm(b[:,:,:2]-centers[:,None,:],axis=2).max(1);bmin=b[:,:,:2].min(1);bmax=b[:,:,:2].max(1);buckets=np.ceil(np.log2(np.maximum(radii,1e-10))).astype(int);groups=[]
 for bucket in np.unique(buckets):ids=np.flatnonzero(buckets==bucket);groups.append((ids,cKDTree(centers[ids]),radii[ids].max()))
 best=-np.inf;witness=None;pairs=0;overlaps=0
 for start in range(0,len(a),128):
  ai=[];bi=[]
  for i in range(start,min(start+128,len(a))):
   center=a[i,:,:2].mean(0);radius=np.linalg.norm(a[i,:,:2]-center,axis=1).max();ids=[]
   for group,tree,r in groups:
    near=tree.query_ball_point(center,radius+r)
    if near:ids.extend(group[near])
   if not ids:continue
   ids=np.array(ids);keep=(bmax[ids]>=a[i,:,:2].min(0)-1e-8).all(1)&(bmin[ids]<=a[i,:,:2].max(0)+1e-8).all(1);ids=ids[keep];ai.extend([i]*len(ids));bi.extend(ids)
  if not ai:continue
  aa=a[ai];bb=b[bi];pairs+=len(ai)
  def record(gap,valid,point):
   nonlocal best,witness,overlaps
   overlaps+=int(valid.sum())
   if valid.any():
    values=np.where(valid,gap,-np.inf);k=int(values.argmax())
    if values[k]>best:best=float(values[k]);witness=dict(panel_triangle=a[int(ai[k])].tolist(),receiver_triangle=b[int(bi[k])].tolist(),source_point=point[k].tolist(),gap=best)
  def at_vertices(vertices,other,invert):
   e1=other[:,1,:2]-other[:,0,:2];e2=other[:,2,:2]-other[:,0,:2];det=cross(e1,e2)
   for k in range(3):
    point=vertices[:,k];d=point[:,:2]-other[:,0,:2];u=cross(d,e2)/det;v=cross(e1,d)/det;valid=(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9);depth=other[:,0,2]+u*(other[:,1,2]-other[:,0,2])+v*(other[:,2,2]-other[:,0,2]);gap=point[:,2]-depth if invert else depth-point[:,2];record(gap,valid,point[:,:2])
  at_vertices(aa,bb,False);at_vertices(bb,aa,True)
  for i in range(3):
   p=aa[:,i];r=aa[:,(i+1)%3]-p
   for j in range(3):
    q=bb[:,j];s=bb[:,(j+1)%3]-q;den=cross(r[:,:2],s[:,:2]);valid=np.abs(den)>1e-10;delta=q[:,:2]-p[:,:2];t=np.divide(cross(delta,s[:,:2]),den,out=np.zeros_like(den),where=valid);u=np.divide(cross(delta,r[:,:2]),den,out=np.zeros_like(den),where=valid);valid&=(t>=-1e-9)&(t<=1+1e-9)&(u>=-1e-9)&(u<=1+1e-9);gap=q[:,2]+u*s[:,2]-p[:,2]-t*r[:,2];record(gap,valid,p[:,:2]+t[:,None]*r[:,:2])
 return dict(maximum_receiver_minus_panel_depth=best,witness=witness,candidate_triangle_pairs=pairs,overlap_vertex_samples=overlaps)

def main():
 p=argparse.ArgumentParser();p.add_argument('--all-native',action='store_true');p.add_argument('--folder',default='panel-exact-ray-contact-v1');args=p.parse_args();root=OUT/'south-cart';scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};candidate=root/'canopy-structural-cut-v4';cm=json.loads((candidate/'manifest.json').read_text());canopy=next((v,f)for n,v,f in load(dict(model=str((candidate/'candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))if n=='Tipped barrel canopy shell');panel=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());receiver=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());dest=root/args.folder;dest.mkdir(exist_ok=False);rows=[]
 for frame in (range(73,100) if args.all_native else [73,75,78,99]):
  pk=next(k for k in panel['keys']if k['native_frame']==frame);rk=next(k for k in receiver['keys']if k['native_frame']==frame);cv,cf=canopy;cv=Rotation.from_quat(rk['rotation']).apply(cv-receiver['pivot'])+rk['translation'];pv=[];pf=[];offset=0
  for name in panel['parts']:
   v,f=objects[name];v=Rotation.from_quat(pk['rotation']).apply(v-panel['pivot'])+pk['translation'];pv.append(v);pf.append(f+offset);offset+=len(v)
  row=dict(native_frame=frame,**maximum_gap(np.concatenate(pv),np.concatenate(pf),cv,cf));rows.append(row);print(frame,row['maximum_receiver_minus_panel_depth'],row['candidate_triangle_pairs'],flush=True);(dest/'report.json').write_text(json.dumps(dict(status='PRIVATE geometric depth bound, not an adopted pose',pending_endpoint_sha256=cm['model_sha256'],panel_sha256=panel['model_sha256'],receiver_sha256=receiver['model_sha256'],rows=rows,limits=['Pending endpoint geometry is read only; its approval is not assumed.','Maximum is over vertices of projected triangle intersections, not just raster samples.','Front-separation can alter physical support and occlusion by other parts; independent full-surface verification required.','No model, endpoint, texture or motion binding changed.']),indent=2)+'\n')
if __name__=='__main__':main()

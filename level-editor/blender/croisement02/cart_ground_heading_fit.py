"""Check whether source roof landmarks support a ground-plane heading change."""
import hashlib,json,sys,numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
sys.path.insert(0,'level-editor/blender/croisement02')
from cart_motion_glb_survey import load,OUT,SIN,COS
from cart_cask_tree_rays import hits
scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];parts=[]
for name,v,f in load(scope['family']['physical']['initial'][0]):
 p=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS];parts.append(dict(asset='cart',node=name,tri=p[f],world=v[f],material={'doubleSided':True},image=None))
e=json.loads((OUT/'south-cart/source-landmarks-v2.json').read_text());anchor={}
for p in e['samples'][0]['points']:
 h=hits(parts,p['initial_pixel'])[0];assert h['node']=='Straw canopy shell';anchor[p['name']]=np.array(h['world'])
r=json.loads((OUT/'south-cart/rolling-approach-prototype-v2/manifest.json').read_text());pivot=np.mean([w['center']for w in r['wheels']],axis=0);pivot[1]=0;axis=np.array(r['wheels'][0]['axis']);rows=[]
for sample in e['samples'][:61]:
 good=[p for p in sample['points']if p['accepted']];assert len(good)>=2
 src=np.array([anchor[p['name']]for p in good]);target=np.array([p['source_pixel']for p in good])
 def projected(params):
  yaw,dx,dz=params;v=Rotation.from_rotvec([0,yaw,0]).apply(src-pivot)+pivot+[dx,0,dz];return np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS]
 def fun(params):return (projected(params)-target).ravel()
 fit=least_squares(fun,[0,0,0],bounds=([-np.pi/12,-200,-200],[np.pi/12,200,200]),loss='soft_l1',f_scale=1)
 residual=np.linalg.norm(fun(fit.x).reshape(-1,2),axis=1);rows.append(dict(frame=sample['frame'],yaw_degrees=float(np.degrees(fit.x[0])),translation=[float(fit.x[1]),0,float(fit.x[2])],maximum_source_residual=float(residual.max()),source_points=[p['name']for p in good]))
side=[]
for a,b in zip(rows,rows[1:]):
 d=np.array(b['translation'])-a['translation'];ax=Rotation.from_rotvec([0,np.radians((a['yaw_degrees']+b['yaw_degrees'])/2),0]).apply(axis);side.append(float(d@ax))
report=dict(source_model_sha256=scope['family']['physical']['initial'][0]['model_sha256'],source_landmarks_sha256=hashlib.sha256((OUT/'south-cart/source-landmarks-v2.json').read_bytes()).hexdigest(),status='Private ground-constrained source heading fit; diagnostic only',anchors={k:v.tolist()for k,v in anchor.items()},pivot=pivot.tolist(),rows=rows,maximum_source_residual=max(r['maximum_source_residual']for r in rows),yaw_range=[min(r['yaw_degrees']for r in rows),max(r['yaw_degrees']for r in rows)],net_axial_drift=sum(side),absolute_axial_drift=sum(abs(v)for v in side),limits=['Roof texture correspondence does not establish source wheel phase.','No geometry authored or endpoint changed.','Per-frame source fit is unsmoothed and may reflect pixel quantization.'])
(OUT/'south-cart/ground-heading-fit-v1.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items()if k not in ['rows','anchors']})

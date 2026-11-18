"""Test a geometry-derived depth proposal against every overlapping receiver part."""
import json
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,load
from cart_panel_source_occlusion import BASIS
from cart_panel_receiver_surface_contact import crossings

def main():
 root=OUT/'south-cart';scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};folder=root/'canopy-structural-cut-v4';cm=json.loads((folder/'manifest.json').read_text());objects['Tipped barrel canopy shell']=next((v,f)for n,v,f in load(dict(model=str((folder/'candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))if n=='Tipped barrel canopy shell');receiver=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());panel=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());depth=json.loads((root/'panel-exact-ray-contact-v1/report.json').read_text());dest=root/'panel-ray-contact-verification-v1';dest.mkdir(exist_ok=False);rows=[]
 for frame in [75,73,78,99]:
  pk=next(k for k in panel['keys']if k['native_frame']==frame);rk=next(k for k in receiver['keys']if k['native_frame']==frame);gap=next(k for k in depth['rows']if k['native_frame']==frame)['maximum_receiver_minus_panel_depth'];shift=max(0,gap+.001);pt=np.asarray(np.array(pk['translation'])+BASIS[2]*shift,dtype='f4').astype(float);pr=Rotation.from_quat(np.asarray(pk['rotation'],dtype='f4'));rr=Rotation.from_quat(np.asarray(rk['rotation'],dtype='f4'));rt=np.asarray(rk['translation'],dtype='f4');pv=[];pf=[];offset=0
  for name in panel['parts']:
   v,f=objects[name];v=pr.apply(v-panel['pivot'])+pt;pv.append(v);pf.append(f+offset);offset+=len(v)
  v=np.concatenate(pv);f=np.concatenate(pf);lo=v.min(0);hi=v.max(0);pairs=[];separated=[]
  for name in receiver['parts']:
   other,of=objects[name];other=rr.apply(other-receiver['pivot'])+rt
   if not((other.max(0)>=lo).all()and(other.min(0)<=hi).all()):separated.append(name);continue
   a=crossings(v,f,other,of);b=crossings(other,of,v,f);pairs.append(dict(receiver_part=name,panel_edges=a,receiver_edges=b));print(frame,name,a['strict_edge_triangle_crossings'],b['strict_edge_triangle_crossings'],flush=True)
  row=dict(native_frame=frame,proposed_ray_shift=shift,quantized_translation=pt.tolist(),quantized_rotation=np.asarray(pk['rotation'],dtype='f4').astype(float).tolist(),minimum_panel_y=float(v[:,1].min()),pairs=pairs,separated=separated);rows.append(row);(dest/'report.json').write_text(json.dumps(dict(status='PRIVATE quantized contact proposal; not a saved motion binding',endpoint_geometry_approval_pending=True,endpoint_sha256=cm['model_sha256'],rows=rows,limits=['All overlapping receiver parts checked at four native poses.','No cask/loose-board interaction or continuous motion proof.','Depth follows exact projected triangle front-separation with0.001clearance; source projection unchanged before float32 rounding.','No production models or animation bindings changed.']),indent=2)+'\n')
if __name__=='__main__':main()

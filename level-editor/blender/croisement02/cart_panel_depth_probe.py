"""Probe rigid camera-ray separation at confirmed early panel/canopy crossings."""
import json
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT, load, SIN, COS
from cart_panel_receiver_surface_contact import crossings

def main():
 root=OUT/'south-cart';p=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());r=json.loads((root/'receiver-subframe-support-v3/manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};rows=[];direction=np.array([0,COS,SIN])
 for frame in [75,78]:
  transformed={}
  for m in [p,r]:
   k=next(k for k in m['keys']if k['native_frame']==frame)
   for name in m['parts']:
    v,f=objects[name];transformed[name]=(Rotation.from_quat(k['rotation']).apply(v-m['pivot'])+k['translation'],f)
  b,bf=transformed['Tipped barrel canopy shell'];a,af=transformed['Physical window frame']
  for shift in [2,4,8,16]:
   result=crossings(a+direction*shift,af,b,bf);row=dict(native_frame=frame,camera_ray_shift=shift,window_edge_crossings=result['strict_edge_triangle_crossings']);rows.append(row);print(row,flush=True)
   if row['window_edge_crossings']==0:break
 dest=root/'panel-camera-depth-probe-v1';dest.mkdir(exist_ok=False);(dest/'report.json').write_text(json.dumps(dict(status='Private diagnostic only; no motion modified',rows=rows,limits=['Window edge tests only; zero hits does not prove collision-free panels or continuous motion.','Any chosen shift remains hidden-depth inference requiring full source/contact review.']),indent=2)+'\n')
if __name__=='__main__':main()

"""Inspect saved receiver wheel silhouettes against the native artwork."""
import json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 folder=OUT/'south-cart/receiver-roll-hypothesis-v1';d=json.loads((folder/'manifest.json').read_text());model=folder/'candidate.glb';assert hashlib.sha256(model.read_bytes()).hexdigest()==d['model_sha256'];meshes=load(dict(model=str(model),model_sha256=d['model_sha256'],position=d['position']));s=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];c=json.loads((LIB/s['contract']['path']).read_text());owner=next(o for o in c['native']['elements']if o['id']=='target31');pivot=np.array(d['pivot']);box=np.array([1020,785,1180,975]);scale=3;sheet=Image.new('RGB',(960,1180),(18,27,43));rows=[]
 for i,frame in enumerate([73,76,84,99]):
  key=next(k for k in d['keys']if k['native_frame']==frame);r=Rotation.from_quat(key['rotation']).as_matrix();t=np.array(key['translation']);f=owner['frames'][frame];im=Image.open(LIB/f['path']).convert('RGBA');canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(np.array(owner['display_position'])+f['offset']));crop=canvas.crop(tuple(box)).resize((480,570),Image.Resampling.NEAREST);x=i%2*480;y=i//2*590;sheet.paste(crop,(x,y+20),crop);draw=ImageDraw.Draw(sheet);draw.text((x+3,y+3),f'{frame}: green upper wheels / pink occluded pair',fill='white')
  for name,v,_ in meshes:
   if not name.startswith('Wheel'):continue
   p=(v-pivot)@r.T+t;uv=np.c_[p[:,0],p[:,2]*SIN-p[:,1]*COS];hull=uv[ConvexHull(uv).vertices];poly=(hull-box[:2])*scale+[x,y+20];draw.line([tuple(p)for p in np.r_[poly,poly[:1]]],fill=(40,255,170)if name.endswith(' 1')else(255,100,210),width=2);rows.append(dict(native_frame=frame,name=name,projected_bounds=[*uv.min(0).tolist(),*uv.max(0).tolist()]))
 sheet.save(folder/'source-wheel-projection.png');(folder/'source-wheel-projection.json').write_text(json.dumps(dict(model_sha256=d['model_sha256'],rows=rows,limits=['Wheel outer convex hull is exact for rigid circular rims; source occlusion is not applied.','Pink lower pair may be fully obscured by body/terrain and is shown for physical review only.']),indent=2)+'\n')
if __name__=='__main__':main()

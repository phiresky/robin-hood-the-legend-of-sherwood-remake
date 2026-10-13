import sys,json,numpy as np
from PIL import Image

from cart_cask_tree_rays import BASE,OUT,primitives,hits,SIN,COS
from cart_motion_glb_survey import load,LIB
folder=OUT/'south-cart/hidden-support-proposal-v2';m=json.loads((folder/'manifest.json').read_text());parts=[]
for name,v,f in load({'model':str(folder/'candidate.glb'),'model_sha256':m['model_sha256'],'position':m['position']}):
 if name!='Inferred cart-trap suspension cord':continue
 screen=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS];parts.append(dict(asset='cord',node=name,tri=screen[f],world=v[f],material={'doubleSided':True},image=None))
context=json.loads((BASE/'context.json').read_text());trees=[p for a in context['assets']for p in primitives(a)];scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(e for e in contract['native']['elements']if e['id']=='target33');f=owner['frames'][-1];alpha=np.array(Image.open(LIB/f['path']).convert('RGBA'))[:,:,3]>0;offset=np.array(owner['display_position'])+f['offset'];allp=np.concatenate([p['tri'].reshape(-1,2)for p in parts]);lo=np.floor(allp.min(0)).astype(int);hi=np.ceil(allp.max(0)).astype(int);unmatched=[];visible=0;hidden=0
for y in range(lo[1],hi[1]+1):
 for x in range(lo[0],hi[0]+1):
  point=[x,y];cord=hits(parts,point)
  if not cord:continue
  occluders=hits(trees,point)
  if any(o['camera_depth']>cord[0]['camera_depth']+.001 for o in occluders):hidden+=1;continue
  visible+=1;ix,iy=np.rint(np.array(point)-offset).astype(int)
  if not(0<=iy<alpha.shape[0]and 0<=ix<alpha.shape[1]and alpha[iy,ix]):unmatched.append(point)
result={'status':'PASS source alpha support'if not unmatched else'HOLD projected cord has unsupported visible samples','model_sha256':m['model_sha256'],'visible_native_pixel_samples':visible,'hidden_native_pixel_samples':hidden,'unsupported_visible_samples':unmatched,'limitations':['Integer source rays with nearest foliage opacity; filtered render and RGB audit still required.','No masking workaround has been applied to the geometry.']};(folder/'cord-source-coverage.json').write_text(json.dumps(result,indent=2)+'\n');print(result)

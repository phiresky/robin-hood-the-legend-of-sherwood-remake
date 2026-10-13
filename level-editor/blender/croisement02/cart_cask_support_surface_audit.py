import sys,json,numpy as np

from cart_cask_tree_rays import BASE,OUT,primitives,hits,SIN,COS
from cart_motion_glb_survey import load
folder=OUT/'south-cart/hidden-support-proposal-v2';m=json.loads((folder/'manifest.json').read_text());parts=[]
for name,v,f in load({'model':str(folder/'candidate.glb'),'model_sha256':m['model_sha256'],'position':m['position']}):
 if not name.startswith('Inferred hidden suspension brace'):continue
 screen=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS];parts.append(dict(asset='support',node=name,tri=screen[f],world=v[f],material={'doubleSided':True},image=None))
context=json.loads((BASE/'context.json').read_text());trees=[p for a in context['assets']for p in primitives(a)];allp=np.concatenate([p['tri'].reshape(-1,2)for p in parts]);lo=np.floor(allp.min(0)).astype(int);hi=np.ceil(allp.max(0)).astype(int);visible=[];total=0
for y in range(lo[1],hi[1]+1):
 for x in range(lo[0],hi[0]+1):
  for dx,dy in [(.25,.25),(.25,.75),(.75,.25),(.75,.75)]:
   point=[x+dx,y+dy];support=hits(parts,point)
   if not support:continue
   total+=1;occluders=hits(trees,point)
   if not any(o['camera_depth']>support[0]['camera_depth']+.001 for o in occluders):visible.append({'screen':point,'support_depth':support[0]['camera_depth'],'tree_first_hit':occluders[0]if occluders else None})
result={'status':'PASS hidden support finite projected surface samples'if not visible else'HOLD finite support visibility leak','model_sha256':m['model_sha256'],'covered_samples':total,'visible_samples':visible,'sampling':'Four subpixel rays per native pixel; retained tree texture-alpha sampled nearest. Production filtered render remains required.'};(folder/'finite-support-occlusion.json').write_text(json.dumps(result,indent=2)+'\n');print({k:v if k!='visible_samples'else len(v)for k,v in result.items()})

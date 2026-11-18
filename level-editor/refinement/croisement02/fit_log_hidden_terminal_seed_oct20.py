"""Infer retained endpoint positions behind the established foreground tree domain."""
from pathlib import Path
import json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.signal import fftconvolve
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'eighteen-terminal-hidden-seed-oct20-v1';O.mkdir(exist_ok=False);f=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());fit=json.loads((D/'eighteen-terminal-tree-context-oct20-v1/fit.json').read_text());P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]]);domains=np.load(D/'root-native-composition-transfer-oct20-v1/mask30/temporal-domain.npz');occ=domains['never_native_wood'];taken=[];rows=[]
for i in [3,4]:
 v=np.array(f['custom_vertices'][i]);center=v.mean(0);v-=center;candidates=[]
 for degrees in range(0,180,10):
  rr=Rotation.from_euler('y',degrees,degrees=True).as_matrix();rv=v@rr.T;xy=rv@P.T;lo=np.floor(xy.min(0)).astype(int)-1;hi=np.ceil(xy.max(0)).astype(int)+1;size=hi-lo;im=Image.new('1',tuple(size));h=ConvexHull(xy);ImageDraw.Draw(im).polygon([tuple(p-lo) for p in xy[h.vertices]],fill=1);template=np.asarray(im,dtype=float);scores=fftconvolve(occ.astype(float),template[::-1,::-1],mode='valid');outside=template.sum()-scores
  for flat in np.argsort(outside.ravel())[:30]:
   y,x=np.unravel_index(flat,outside.shape);native=np.array([x,y])-lo
   if any(abs(native[0]-c[0])<20 for c in taken):continue
   candidates.append((float(outside[y,x]),degrees,native,rr,rv))
 score,degrees,native,rr,rv=min(candidates,key=lambda r:r[0]);taken.append(native);height=8.2;world=np.array([native[0]+390,height,(native[1]+441-P[1,1]*height)/P[1,2]]);pose=dict(fit['poses'][i]);pose.update(rotation=rr.tolist(),center=world.tolist(),vertices=(rv+world).tolist(),parameters=None,hidden_endpoint_inference={'native_center':native.tolist(),'yaw_degrees':degrees,'projected_pixels_outside_never_wood_tree_domain':score});fit['poses'][i]=pose;rows.append(pose['hidden_endpoint_inference']);print(i,rows[-1],flush=True)
fit['status']='PRIVATE_HIDDEN_ENDPOINT_SEED_REQUIRES_ACTUAL_TREE_DEPTH_AND_SUPPORT';fit['hidden_seed_replacements']=rows;fit['limitations']+=['Pieces 3 and 4 retained behind the foreground domain as explicit unobserved endpoint hypotheses; no invisibility, masking or deletion applied. Actual tree geometry depth must prove occlusion.','World height seed 8.2 is not certified terrain support; contact fitting remains required.'];(O/'fit.json').write_text(json.dumps(fit,indent=2)+'\n')

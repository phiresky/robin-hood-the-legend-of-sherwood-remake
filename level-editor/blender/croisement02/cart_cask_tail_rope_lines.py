import sys,json
import numpy as np
from PIL import Image
from scipy.ndimage import binary_opening,label

from cart_motion_glb_survey import OUT,LIB
scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];c=json.loads((LIB/scope['contract']['path']).read_text());e=next(e for e in c['native']['elements']if e['id']=='target33');rows=[]
for i,f in enumerate(e['frames'][1:]):
 alpha=np.array(Image.open(LIB/f['path']).convert('RGBA'))[:,:,3]>0;cc,n=label(binary_opening(alpha,structure=np.ones((3,3),bool)));sizes=np.bincount(cc.ravel());sizes[0]=0;body=cc==sizes.argmax();by,bx=np.nonzero(body);points=[];offset=np.array(e['display_position'])+f['offset']
 for y in range(int(by.min())):
  xs=np.nonzero(alpha[y])[0]
  if 0<len(xs)<=4:points.append([float(xs.mean()+offset[0]),float(y+offset[1])])
 points=np.array(points);assert len(points)>25
 matrix=np.c_[points[:,1],np.ones(len(points))];a,b=np.linalg.lstsq(matrix,points[:,0],rcond=None)[0];errors=matrix@[a,b]-points[:,0];contact=None
 for y in range(int(by.min()),int(by.max())+1):
  x=int(round(a*(y+offset[1])+b-offset[0]))
  if 0<=x<alpha.shape[1]and body[y,max(0,x-1):x+2].any():contact=[float(a*(y+offset[1])+b),float(y+offset[1])];break
 rows.append(dict(native_frame=i,line_x_equals_a_y_plus_b=[float(a),float(b)],maximum_line_residual=float(abs(errors).max()),samples=len(points),screen_contact=contact))
A=np.array([[1,-r['line_x_equals_a_y_plus_b'][0]]for r in rows]);B=np.array([r['line_x_equals_a_y_plus_b'][1]for r in rows]);anchor=np.linalg.lstsq(A,B,rcond=None)[0];result=dict(status='Extended visible-line intersection hypothesis, not branch attachment proof',anchor_screen=anchor.tolist(),maximum_anchor_line_residual=float(abs(A@anchor-B).max()),condition_number=float(np.linalg.cond(A)),samples=rows)
(OUT/'south-cart/cask-tree-ray-audit-v1/extended-line-intersection.json').write_text(json.dumps(result,indent=2)+'\n');print({k:v for k,v in result.items()if k!='samples'});print(rows[::7])

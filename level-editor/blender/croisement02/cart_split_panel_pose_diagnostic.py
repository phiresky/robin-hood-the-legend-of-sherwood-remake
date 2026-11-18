"""Compare an explicitly inferred split rotation with native source silhouettes."""
import json
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS

def clip(vertices,a,normal,positive):
 out=[]
 for i,p in enumerate(vertices):
  q=vertices[(i+1)%len(vertices)];x=(p-a)@normal;y=(q-a)@normal;inside=x>=0 if positive else x<=0
  if inside:out.append(p)
  if (x>0 and y<0)or(x<0 and y>0):out.append(p+(q-p)*x/(x-y))
 return np.array(out)
def main():
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];meshes=load(scope['family']['physical']['applied'][0]);contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');fit=json.loads((OUT/'south-cart/early-panel-corners-v1/fit.json').read_text());seam=json.loads((OUT/'south-cart/panel-hinge-hypothesis-v1/report.json').read_text());hinge=np.array(seam['hinge_world']);axis=np.array(seam['hinge_axis']);pivot=np.array(fit['pivot']);a,b=np.array(seam['seam_screen']);d=b-a;normal=BASIS.T@np.array([-d[1],d[0],0]);triangles=[]
 for name,vertices,faces in meshes:
  if name not in ['Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1']:continue
  for face in faces:
   v=vertices[face]
   if name=='Broken cabin panel':
    for right in [False,True]:
     poly=clip(v,hinge[0],normal,not right)
     if len(poly)>=3:triangles.append((poly,right))
   else:triangles.append((v,False))
 box=np.array([1035,795,1145,895]);scale=3;size=tuple((box[2:]-box[:2])*scale);sheet=Image.new('RGB',(size[0]*4,(size[1]+25)*2),(18,27,43));rows=[]
 for row,frame in enumerate([73,76]):
  source=owner['frames'][frame];im=Image.open(LIB/source['path']).convert('RGBA');canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(np.array(owner['display_position'])+source['offset']));crop=canvas.crop(tuple(box)).resize(size,Image.Resampling.NEAREST);bg=Image.new('RGB',size,(18,27,43));bg.paste(crop,mask=crop.getchannel('A'));pose=next(p for p in fit['samples']if p['native_frame']==frame);r=BASIS.T@Rotation.from_rotvec(pose['view_rotation_vector']).as_matrix()@BASIS;t=pivot+BASIS.T@np.r_[pose['screen_translation'],0]
  for col,angle in enumerate([None,0,-45,-85]):
   image=bg.copy()
   if angle is not None:
    masks=[Image.new('L',size),Image.new('L',size)];draws=[ImageDraw.Draw(m)for m in masks];hr=Rotation.from_rotvec(axis*np.deg2rad(angle)).as_matrix()
    for points,right in triangles:
     if right:points=(points-hinge[0])@hr.T+hinge[0]
     p=((points-pivot)@r.T+t)@BASIS.T;draws[int(right)].polygon([tuple(x)for x in (p[:,:2]-box[:2])*scale],fill=255)
    array=np.array(image)
    for mask,color in zip(masks,[(40,255,170),(255,80,200)]):edge=np.array(mask)>np.array(mask.filter(ImageFilter.MinFilter(3)));array[edge]=color
    image=Image.fromarray(array)
   sheet.paste(image,(col*size[0],row*(size[1]+25)+25));ImageDraw.Draw(sheet).text((col*size[0]+4,row*(size[1]+25)+4),f'{frame}: '+('source'if angle is None else f'{angle}deg test; pink adjacent'),fill='white')
 dest=OUT/'south-cart/panel-hinge-hypothesis-v1';sheet.save(dest/'source-boundary-tests.png')
if __name__=='__main__':main()

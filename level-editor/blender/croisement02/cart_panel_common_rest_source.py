"""Check a rigid common-rest panel against native art, without depth offsets."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import map_coordinates,gaussian_filter
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_source_occlusion import BASIS

def main():
 root=OUT/'south-cart';scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];p=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());r=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());fit=json.loads((root/'window-panel-motion-v1/fit.json').read_text());points=np.array(fit['reference_world_points']);screen=(points@BASIS.T)[:,:2];owner=next(o for o in json.loads((LIB/scope['contract']['path']).read_text())['native']['elements']if o['id']=='target31');meshes={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};corners=np.array(json.loads((root/'early-panel-corners-v1/fit.json').read_text())['reference_world_corners']);dest=root/'panel-common-rest-source-v1';dest.mkdir(exist_ok=False);box=np.array([1010,830,1120,930]);scale=3;w,h=(box[2:]-box[:2])*scale;sheet=Image.new('RGB',(w*3,(h+23)*6),(18,27,43));rows=[]
 def source(frame):
  f=owner['frames'][frame];path=LIB/f['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256'];im=Image.open(path).convert('RGBA');a=np.array(im);return gaussian_filter(a[:,:,:3].mean(2),.6),a[:,:,3],np.array(owner['display_position'])+f['offset'],im,f['sha256']
 g,a,o,_,_=source(99);ref=map_coordinates(g,[(screen-o)[:,1],(screen-o)[:,0]],order=1)
 for frame in range(84,100):
  pk=next(k for k in p['keys']if k['native_frame']==frame);rk=next(k for k in r['keys']if k['native_frame']==frame);g,a,o,im,sha=source(frame);rr=Rotation.from_quat(rk['rotation']);pr=Rotation.from_quat(pk['rotation']);poses={'fitted':lambda v:pr.apply(v-p['pivot'])+pk['translation'],'common_rest':lambda v:rr.apply(v-r['pivot'])+rk['translation']};scores={};projections={}
  for name,pose in poses.items():
   uv=(pose(points)@BASIS.T)[:,:2];xy=uv-o;val=map_coordinates(g,[xy[:,1],xy[:,0]],order=1);opaque=map_coordinates(a.astype(float),[xy[:,1],xy[:,0]],order=1)>250;scores[name]=dict(ncc=float(np.corrcoef(ref[opaque],val[opaque])[0,1]),opaque_fraction=float(opaque.mean()),samples=int(opaque.sum()));projections[name]=(pose(corners)@BASIS.T)[:,:2]
  error=np.linalg.norm(projections['fitted']-projections['common_rest'],axis=1);rows.append(dict(native_frame=frame,source_sha256=sha,**scores,maximum_corner_delta=float(error.max()),mean_corner_delta=float(error.mean())))
  if frame in [84,86,88,90,94,99]:
   row=[84,86,88,90,94,99].index(frame);canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(o));crop=canvas.crop(tuple(box)).resize((w,h),Image.Resampling.NEAREST);bg=Image.new('RGB',(w,h),(18,27,43));bg.paste(crop,mask=crop.getchannel('A'))
   for col,name in enumerate(['source','fitted','common_rest']):
    img=bg.copy();d=ImageDraw.Draw(img)
    if name!='source':
     poly=(projections[name]-box[:2])*scale;d.line([tuple(q)for q in np.r_[poly,poly[:1]]],fill=(50,255,170),width=2)
    sheet.paste(img,(col*w,row*(h+23)+23));ImageDraw.Draw(sheet).text((col*w+3,row*(h+23)+3),f'{frame}: {name}',fill='white')
  print(frame,scores['fitted']['ncc'],scores['common_rest']['ncc'],float(error.max()),flush=True)
 sheet.save(dest/'source-corners.png');(dest/'report.json').write_text(json.dumps(dict(status='PRIVATE source comparison for a shared rigid rest pose',rows=rows,panel_sha256=p['model_sha256'],receiver_sha256=r['model_sha256'],limits=['Photometric samples originate on terminal source-facing panel, not a segmentation mask.','Corner deltas compare the prior fit, not independently observed corners at late frames.','Shared rest is a physical construction hypothesis; no early-to-rest transition is established.','No geometry, material, endpoint or canonical motion binding changed.']),indent=2)+'\n')
if __name__=='__main__':main()

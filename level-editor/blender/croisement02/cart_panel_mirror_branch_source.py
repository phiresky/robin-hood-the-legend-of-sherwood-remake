"""Test the alternate planar-pose tilt against independent canopy source evidence."""
import hashlib,json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import map_coordinates,gaussian_filter
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
import cart_panel_source_occlusion as occ

def main():
 root=OUT/'south-cart';scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];meshes={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};p=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());r=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());meshes['Tipped barrel canopy shell']=next((v,f)for n,v,f in load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))if n=='Tipped barrel canopy shell');owner=next(o for o in json.loads((LIB/scope['contract']['path']).read_text())['native']['elements']if o['id']=='target31');dest=root/'panel-mirror-branch-source-v1';dest.mkdir(exist_ok=False);occ.BOX=np.array([1000,820,1160,970]);occ.SCALE=1;box=occ.BOX;roof=occ.raster(*meshes['Tipped barrel canopy shell']);others=np.full_like(roof,-np.inf)
 for n,(v,f)in meshes.items():
  if n!='Tipped barrel canopy shell':np.maximum(others,occ.raster(v,f),out=others)
 valid=np.isfinite(roof)&(roof>others+.001);yy,xx=np.where(valid);screen=np.c_[xx+.5+box[0],yy+.5+box[1]];points=np.c_[screen,roof[yy,xx]]@occ.BASIS;allv=np.concatenate([meshes[n][0]for n in r['parts']+p['parts']]);rows=[];scale=2;w,h=(box[2:]-box[:2])*scale;shown=[73,76,80,84,90,99];sheet=Image.new('RGB',(w*4,(h+23)*len(shown)),(18,27,43));panel_points=np.array(json.loads((root/'window-panel-motion-v1/fit.json').read_text())['reference_world_points']);anchor=panel_points.mean(0);normal=np.linalg.svd(panel_points-anchor,full_matrices=False)[2][-1];world_reflection=np.eye(3)-2*np.outer(normal,normal);depth_reflection=np.eye(3)-2*np.outer(occ.BASIS[2],occ.BASIS[2]);plane_residual=float(np.max(np.abs((panel_points-anchor)@normal)))
 def source(frame):
  f=owner['frames'][frame];path=LIB/f['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256'];im=Image.open(path).convert('RGBA');a=np.array(im);return gaussian_filter(a[:,:,:3].mean(2),.6),a[:,:,3],np.array(owner['display_position'])+f['offset'],im,f['sha256']
 g,a,o,_,_=source(99);ref=map_coordinates(g,[(screen-o)[:,1],(screen-o)[:,0]],order=1);keep=map_coordinates(a.astype(float),[(screen-o)[:,1],(screen-o)[:,0]],order=1)>250;points=points[keep];ref=ref[keep]
 for frame in range(73,100):
  pk=next(k for k in p['keys']if k['native_frame']==frame);rk=next(k for k in r['keys']if k['native_frame']==frame);pr=Rotation.from_quat(pk['rotation']);rr=Rotation.from_quat(rk['rotation']);translation=np.array(pk['translation']);minimum=(pr.apply(allv-p['pivot'])+translation)[:,1].min();translation-=occ.BASIS[2]*minimum/occ.BASIS[2,1];mirror=Rotation.from_matrix(depth_reflection@pr.as_matrix()@world_reflection);mirror_translation=pr.apply(anchor-p['pivot'])+translation-mirror.apply(anchor-p['pivot']);mirror_min=(mirror.apply(allv-p['pivot'])+mirror_translation)[:,1].min();mirror_translation-=occ.BASIS[2]*mirror_min/occ.BASIS[2,1];poses={'mirror':lambda v:mirror.apply(v-p['pivot'])+mirror_translation,'old_receiver':lambda v:rr.apply(v-r['pivot'])+rk['translation'],'panel_led':lambda v:pr.apply(v-p['pivot'])+translation};g,a,o,im,sha=source(frame);scores={}
  for name,pose in poses.items():
   uv=(pose(points)@occ.BASIS.T)[:,:2];xy=uv-o;val=map_coordinates(g,[xy[:,1],xy[:,0]],order=1);opaque=map_coordinates(a.astype(float),[xy[:,1],xy[:,0]],order=1)>250;scores[name]=dict(ncc=float(np.corrcoef(ref[opaque],val[opaque])[0,1]),opaque_fraction=float(opaque.mean()),samples=int(opaque.sum()))
  panel_delta=np.linalg.norm(((poses['mirror'](panel_points)-poses['panel_led'](panel_points))@occ.BASIS.T)[:,:2],axis=1);rows.append(dict(mirror_rotation=mirror.as_quat().tolist(),mirror_translation=mirror_translation.tolist(),panel_projection_max_delta=float(panel_delta.max()),native_frame=frame,source_sha256=sha,**scores,panel_ground_ray_adjustment=float(-minimum/occ.BASIS[2,1]),rotation=pr.as_quat().tolist(),translation=translation.tolist(),ground_minimum=float((pr.apply(allv-p['pivot'])+translation)[:,1].min())))
  if frame in shown:
   row=shown.index(frame);canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(o));crop=canvas.crop(tuple(box)).resize((w,h),Image.Resampling.NEAREST);bg=Image.new('RGB',(w,h),(18,27,43));bg.paste(crop,mask=crop.getchannel('A'))
   for col,name in enumerate(['source','old_receiver','panel_led','mirror']):
    img=bg.copy()
    if name!='source':
     uv=(poses[name](points)@occ.BASIS.T)[:,:2];d=ImageDraw.Draw(img)
     for q in ((uv[::5]-box[:2])*scale):d.point(tuple(q),fill=(50,255,170))
    sheet.paste(img,(col*w,row*(h+23)+23));ImageDraw.Draw(sheet).text((col*w+3,row*(h+23)+3),f'{frame}: {name}',fill='white')
  print(frame,scores['panel_led']['ncc'],scores['mirror']['ncc'],float(panel_delta.max()),flush=True)
 sheet.save(dest/'source-canopy-samples.png');(dest/'report.json').write_text(json.dumps(dict(status='PRIVATE alternate planar-pose branch; source diagnostic only',reference_plane_max_residual=plane_residual,rows=rows,panel_sha256=p['model_sha256'],receiver_sha256=r['model_sha256'],conditional_canopy_sha256=cm['model_sha256'],canopy_sample_count=len(points),pivot=p['pivot'],parts=r['parts']+p['parts'],limits=['Canopy V4 remains pending approval; no production edit.','Canopy samples are terminal visible geometry, not independently traced masks at each frame.','A shared rigid pose preserves relative joints but may fail early silhouette and physical separation.','Ground is flat and known baseline carpentry intersections remain.','No cask or adjacent board motion is inferred from this test.']),indent=2)+'\n')
if __name__=='__main__':main()

"""Review transparent-domain failures on pinned native wheel artwork."""
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.ndimage import distance_transform_edt,map_coordinates
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS

def main():
 root=OUT/'south-cart';folder=root/'corrected-rim-wheel-domain-fit-v1';report=json.loads((folder/'report.json').read_text());fit=next(r for r in report['rows']if r['native_frame']==78);source_folder=root/'independent-observation-input-oct20-v1';meta=json.loads((source_folder/'source-metadata.json').read_text());source=next(r for r in meta['frames']if r['native_frame']==78);path=source_folder/source['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==source['sha256'];im=Image.open(path).convert('RGBA');absence=distance_transform_edt(np.array(im)[:,:,3]==0);canvas=im.convert('RGB').resize((im.width*4,im.height*4),Image.Resampling.NEAREST);draw=ImageDraw.Draw(canvas);m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));rotation=Rotation.from_quat(fit['rotation']);rows=[]
 for name,v,f in objects:
  if name not in ['Wheel 0 1','Wheel 71.1439847602045 1']:continue
  uv=(rotation.apply(v-report['pivot'])@BASIS.T)[:,:2]+fit['projected_pivot']-source['full_map_origin'];hull=uv[ConvexHull(uv).vertices];closed=np.vstack([hull,hull[0]]);cumulative=np.r_[0,np.cumsum(np.linalg.norm(np.diff(closed,axis=0),axis=1))];t=np.arange(96)*cumulative[-1]/96;points=np.array([np.interp(t,cumulative,closed[:,i])for i in range(2)]).T;errors=map_coordinates(absence,[points[:,1],points[:,0]],order=1,mode='constant',cval=100);draw.line([tuple(q*4)for q in closed],fill=(0,255,255),width=2)
  for q,e in zip(points,errors):
   if e>2:draw.ellipse((q[0]*4-3,q[1]*4-3,q[0]*4+3,q[1]*4+3),fill=(255,30,120))
  rows.append(dict(part=name,max_clear_background_distance_px=float(errors.max()),failed_boundary_samples=int(np.sum(errors>2)),worst_sprite_xy=points[int(np.argmax(errors))].tolist()))
 canvas.save(folder/'wheel-domain-failures.png');(folder/'wheel-domain-diagnostic.json').write_text(json.dumps(dict(status='PRIVATE failed source-domain diagnostic; no geometry change',native_frame=78,source_sha256=source['sha256'],rows=rows,legend='Cyan model wheel outline; pink samples more than2px into clear native transparency',limits=['Opaque native pixels are not taken as ownership or positive wheel evidence.','Sampling96 boundary positions per wheel; hidden front/back wheel boundaries are not separated here.','Local failed fit does not prove all rigid poses impossible.']),indent=2)+'\n');print(rows)
if __name__=='__main__':main()

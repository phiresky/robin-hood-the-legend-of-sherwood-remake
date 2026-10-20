"""Measure source-ray occlusion of the panel by the actual canopy surface.

Unlike triangle intersection counts, this distinguishes a visible source defect
from a construction joint hidden behind the panel. It is diagnostic only.
"""
import json
import numpy as np
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS
BASIS=np.array([[1,0,0],[0,-COS,SIN],[0,SIN,COS]])
BOX=np.array([1000,790,1180,960]);SCALE=2

def raster(vertices,faces,depth_sign=1):
    uv=vertices@BASIS.T;uv[:,2]*=depth_sign;w,h=(BOX[2:]-BOX[:2])*SCALE;depth=np.full((h,w),-np.inf)
    for face in faces:
        t=uv[face];lo=np.maximum(np.floor((t[:,:2].min(0)-BOX[:2])*SCALE).astype(int),0);hi=np.minimum(np.ceil((t[:,:2].max(0)-BOX[:2])*SCALE).astype(int),[w-1,h-1])
        if (lo>hi).any():continue
        a=t[0,:2];b=t[1,:2]-a;c=t[2,:2]-a;det=b[0]*c[1]-b[1]*c[0]
        if abs(det)<1e-10:continue
        yy,xx=np.mgrid[lo[1]:hi[1]+1,lo[0]:hi[0]+1];qx=(xx+.5)/SCALE+BOX[0]-a[0];qy=(yy+.5)/SCALE+BOX[1]-a[1];u=(qx*c[1]-qy*c[0])/det;v=(b[0]*qy-b[1]*qx)/det;z=t[0,2]+u*(t[1,2]-t[0,2])+v*(t[2,2]-t[0,2]);keep=(u>=0)&(v>=0)&(u+v<=1);old=depth[lo[1]:hi[1]+1,lo[0]:hi[0]+1];np.maximum(old,np.where(keep,z,-np.inf),out=old)
    return depth

def main():
 root=OUT/'south-cart';pm=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());rm=json.loads((root/'receiver-subframe-support-v3/manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');width,height=(BOX[2:]-BOX[:2])*SCALE;sheet=Image.new('RGB',(width*2,(height+25)*3),(18,27,43));rows=[]
 for row,frame in enumerate([75,78,99]):
  transformed={}
  for m in [pm,rm]:
   k=next(k for k in m['keys']if k['native_frame']==frame)
   for name in m['parts']:
    v,f=objects[name];transformed[name]=(Rotation.from_quat(k['rotation']).apply(v-m['pivot'])+k['translation'],f)
  canopy=raster(*transformed['Tipped barrel canopy shell']);source=Image.new('RGBA',(1792,1152));elements=[owner]if frame!=99 else [e for e in contract['native']['elements']if e['id']in scope['family']['element_ids']]
  for e in elements:
   f=e['frames'][frame]if frame!=99 else e['frames'][-1];source.alpha_composite(Image.open(LIB/f['path']).convert('RGBA'),tuple(np.array(e['display_position'])+f['offset']))
  source=source.crop(tuple(BOX)).resize((width,height),Image.Resampling.NEAREST);bg=Image.new('RGB',source.size,(18,27,43));bg.paste(source,mask=source.getchannel('A'));overlay=np.array(bg);stats=[]
  for name in pm['parts']:
   panel=raster(*transformed[name]);covered=np.isfinite(panel);both=covered&np.isfinite(canopy);difference=np.zeros_like(panel);np.subtract(canopy,panel,out=difference,where=both);hidden=both&(difference>.001);overlay[hidden]=(255,70,170)if name!='Broken cabin panel'else(255,140,40);stats.append(dict(part=name,projected_samples=int(covered.sum()),canopy_front_samples=int(hidden.sum()),max_front_depth=float(difference[hidden].max())if hidden.any()else 0,source_pixel_area=float(hidden.sum()/SCALE**2)))
  sheet.paste(bg,(0,row*(height+25)+25));sheet.paste(Image.fromarray(overlay),(width,row*(height+25)+25));d=ImageDraw.Draw(sheet);d.text((3,row*(height+25)+3),f'{frame}: native',fill='white');d.text((width+3,row*(height+25)+3),'Canopy ahead of panel orange / window pink',fill='white');rows.append(dict(frame=frame,parts=stats));print(frame,stats,flush=True)
 dest=root/'panel-source-occlusion-v1';dest.mkdir(exist_ok=False);sheet.save(dest/'source-occlusion.png');(dest/'report.json').write_text(json.dumps(dict(panel_sha256=pm['model_sha256'],receiver_sha256=rm['model_sha256'],pixel_step=1/SCALE,rows=rows,limits=['Only canopy versus panel/window surfaces; other occluders not included.','Projected panel geometry is not independently qualified native ownership; orange samples may include legitimate concealed construction regions.','No geometry or motion modified.']),indent=2)+'\n')
if __name__=='__main__':main()

"""Separate endpoint source pixels from the legacy mesh names receiving them."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];objects=load(binding);lo=np.array([945,820]);shape=(180,220);depth=np.full(shape,-np.inf);owners=np.full(shape,-1,int)
 for index,(name,v,faces)in enumerate(objects):
  p=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS]-lo;d=v[:,2]*COS+v[:,1]*SIN
  for face in faces:
   t=p[face];lower=np.maximum(np.ceil(t.min(0)).astype(int),[0,0]);upper=np.minimum(np.floor(t.max(0)).astype(int),[shape[1]-1,shape[0]-1])
   if (lower>upper).any():continue
   a=t[0];b=t[1]-a;c=t[2]-a;det=b[0]*c[1]-b[1]*c[0]
   if abs(det)<1e-10:continue
   yy,xx=np.mgrid[lower[1]:upper[1]+1,lower[0]:upper[0]+1];q=np.stack([xx-a[0],yy-a[1]],-1);u=(q[:,:,0]*c[1]-q[:,:,1]*c[0])/det;w=(b[0]*q[:,:,1]-b[1]*q[:,:,0])/det;z=(1-u-w)*d[face[0]]+u*d[face[1]]+w*d[face[2]];keep=(u>=-1e-6)&(w>=-1e-6)&(u+w<=1+1e-6)&(z>depth[yy,xx]);depth[yy[keep],xx[keep]]=z[keep];owners[yy[keep],xx[keep]]=index
 contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');frame=owner['frames'][99];raw=(LIB/frame['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==frame['sha256'];canvas=Image.new('RGBA',(shape[1],shape[0]));canvas.alpha_composite(Image.open(LIB/frame['path']).convert('RGBA'),tuple(np.array(owner['display_position'])+frame['offset']-lo));source=np.array(canvas);alpha=source[:,:,3]>0;sheet=Image.new('RGB',(880,780),(18,27,43));draw=ImageDraw.Draw(sheet);rows=[]
 for panel,name in enumerate(['Native terminal source','Tipped barrel canopy shell','Broken cabin panel','Side board 1']):
  display=Image.new('RGBA',canvas.size,(18,27,43,255));display.alpha_composite(canvas)
  if panel:
   selected=np.isin(owners,[i for i,(n,_,_)in enumerate(objects)if n==name]);pixels=np.array(display);pixels[selected&alpha,:3]=(.4*pixels[selected&alpha,:3]+.6*np.array([20,240,140])).astype(np.uint8);display=Image.fromarray(pixels);rows.append(dict(node=name,first_hit_pixels=int(selected.sum()),native_opaque_first_hit_pixels=int((selected&alpha).sum())))
  x=panel%2*440;y=panel//2*390;sheet.paste(display.resize((440,360),Image.Resampling.NEAREST),(x,y+24));draw.text((x+5,y+5),name,fill='white')
 dest=OUT/'south-cart/terminal-receiver-source-v1';dest.mkdir(exist_ok=True);sheet.save(dest/'source-receivers.png');
 phases=[]
 for frame_index in range(60,100):
  f=owner['frames'][frame_index];data=(LIB/f['path']).read_bytes();assert hashlib.sha256(data).hexdigest()==f['sha256'];image=Image.new('RGBA',(shape[1],shape[0]));image.alpha_composite(Image.open(LIB/f['path']).convert('RGBA'),tuple(np.array(owner['display_position'])+f['offset']-lo));pixels=np.array(image);measurements=[]
  for row in rows:
   mask=np.isin(owners,[i for i,(n,_,_)in enumerate(objects)if n==row['node']])&alpha&(pixels[:,:,3]>0);a=source[mask,:3].astype(float);b=pixels[mask,:3].astype(float);ac=a-a.mean()if a.size else a;bc=b-b.mean()if b.size else b;denominator=float(np.linalg.norm(ac)*np.linalg.norm(bc));measurements.append(dict(node=row['node'],common_pixels=int(mask.sum()),rgb_ncc=float(np.sum(ac*bc)/denominator)if denominator else None,mean_absolute_rgb_error=float(np.mean(abs(a-b)))if a.size else None,exact_rgb_pixels=int(np.all(a==b,axis=1).sum())))
  phases.append(dict(native_frame=frame_index,source_sha256=f['sha256'],measurements=measurements))
 (dest/'terminal-region-phase-comparison.json').write_text(json.dumps(dict(status='Fixed terminal-region RGB comparison; not tracked geometry or a kinematic fit',samples=phases,limits=['Early samples may contain unrelated source features in the fixed terminal region.','Lighting and moving shadows can alter RGB while physical geometry is stationary.','Interpret together with the native source survey.']),indent=2)+'\n');(dest/'survey.json').write_text(json.dumps(dict(status='CPU first-hit source interpretation; labels are not proven moving-part identities',model_sha256=binding['model_sha256'],source_sha256=frame['sha256'],source_native_frame=99,source_owner='target31',crop_origin=lo.tolist(),rows=rows,limits=['Opaque source intersection is not a semantic role mask.','Generic canopy is an endpoint reconstruction surface; continuous roof-panel correspondence remains unproved.','Secondary-owner wheels are absent from the primary source endpoint shown here.']),indent=2)+'\n');print(rows)
if __name__=='__main__':main()

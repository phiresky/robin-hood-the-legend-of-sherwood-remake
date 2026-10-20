"""Audit source-facing aperture visibility on the saved shared rigid motion."""
import argparse,hashlib,json,struct,sys
import numpy as np
from scipy.spatial.transform import Rotation,Slerp
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,ROOT,load
import cart_panel_source_occlusion as occ
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);parser.add_argument('--folder',default='independent-aperture-shared-body-candidate-v2');parser.add_argument('--frames',nargs='+',type=int,default=[73,76,80,84,88,99]);args=parser.parse_args();acquire(directory=args.pool)
 try:
  folder=OUT/'south-cart'/args.folder;m=json.loads((folder/'manifest.json').read_text());raw=(folder/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['model_sha256'];objects={n:(v,f)for n,v,f in load(dict(model=str((folder/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))};assert set(objects)==set(m['parts']);size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);binary=raw[28+size:]
  def read(index,width):
   a=doc['accessors'][index];view=doc['bufferViews'][a['bufferView']];return np.frombuffer(binary,'<f4',a['count']*width,view.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,width).astype(float)
  ch={c['target']['path']:doc['animations'][0]['samplers'][c['sampler']]for c in doc['animations'][0]['channels']};ts=read(ch['translation']['input'],1)[:,0];pos=read(ch['translation']['output'],3);rt=read(ch['rotation']['input'],1)[:,0];rot=Slerp(rt,Rotation.from_quat(read(ch['rotation']['output'],4)));scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];owner=next(o for o in json.loads((LIB/scope['contract']['path']).read_text())['native']['elements']if o['id']=='target31');occ.BOX=np.array([1000,780,1160,970]);occ.SCALE=2;w,h=(occ.BOX[2:]-occ.BOX[:2])*occ.SCALE;sheet=Image.new('RGB',(w*2,(h+23)*len(args.frames)),(18,27,43));rows=[]
  for row,frame in enumerate(args.frames):
   t=float(np.clip((frame-73)/25,rt[0],rt[-1]));rotation=rot(t);translation=np.array([np.interp(t,ts,pos[:,j])for j in range(3)]);transformed={n:(rotation.apply(v-m['pivot'])+translation,f)for n,(v,f)in objects.items()};roof=occ.raster(*transformed['Tipped barrel canopy shell']);f=owner['frames'][frame];path=LIB/f['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256'];canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(Image.open(path).convert('RGBA'),tuple(np.array(owner['display_position'])+f['offset']));crop=canvas.crop(tuple(occ.BOX)).resize((w,h),Image.Resampling.NEAREST);bg=Image.new('RGB',(w,h),(18,27,43));bg.paste(crop,mask=crop.getchannel('A'));overlay=np.array(bg);parts=[]
   for name in ['Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1']:
    panel=occ.raster(*transformed[name]);both=np.isfinite(panel)&np.isfinite(roof);hidden=np.zeros_like(both);hidden[both]=roof[both]>panel[both]+.001;overlay[hidden]=(255,100,160);parts.append(dict(part=name,projected_samples=int(np.isfinite(panel).sum()),canopy_front_samples=int(hidden.sum())))
   body=np.full_like(roof,-np.inf)
   for name,(v,faces)in transformed.items():np.maximum(body,occ.raster(v,faces),out=body)
   mask=np.isfinite(body);edge=mask.copy();edge[1:-1,1:-1]=mask[1:-1,1:-1]&~(mask[:-2,1:-1]&mask[2:,1:-1]&mask[1:-1,:-2]&mask[1:-1,2:]);overlay[edge]=(50,255,150)
   rows.append(dict(native_frame=frame,parts=parts));sheet.paste(bg,(0,row*(h+23)+23));sheet.paste(Image.fromarray(overlay),(w,row*(h+23)+23));d=ImageDraw.Draw(sheet);d.text((3,row*(h+23)+3),f'{frame}: native art',fill='white');d.text((w+3,row*(h+23)+3),'Body outline green / canopy ahead pink',fill='white');print(frame,parts,flush=True)
  sheet.save(folder/'saved-aperture-visibility.png');(folder/'saved-aperture-visibility.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],rows=rows,actual_saved_geometry=True,actual_saved_float32_animation=True,limits=['Half-pixel source-ray sampling of requested poses, not every continuous view.','Shared rigid transform preserves full-surface relative geometry; source-facing visibility is separately measured here.','No complete motion or entry-transition qualification.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

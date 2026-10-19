"""Focused source projection of pinned receiver surfaces; not a render replacement."""
import hashlib,json
import numpy as np
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw,ImageFilter
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 root=OUT/'south-cart';m=json.loads((root/'receiver-subframe-support-v3/manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');box=np.array([1000,760,1210,1000]);scale=2;size=tuple((box[2:]-box[:2])*scale);frames=[73,75,78,84,99];sheet=Image.new('RGB',(size[0]*3,(size[1]+22)*len(frames)),(18,27,43));records=[]
 for row,frame in enumerate(frames):
  source=Image.new('RGBA',(1792,1152));elements=[owner]if frame!=99 else [e for e in contract['native']['elements']if e['id']in scope['family']['element_ids']]
  for e in elements:
   f=e['frames'][frame]if frame!=99 else e['frames'][-1];p=LIB/f['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256'];source.alpha_composite(Image.open(p).convert('RGBA'),tuple(np.array(e['display_position'])+f['offset']))
  source=source.crop(tuple(box)).resize(size,Image.Resampling.NEAREST);src=Image.new('RGB',size,(18,27,43));src.paste(source,mask=source.getchannel('A'));mask=Image.new('L',size);md=ImageDraw.Draw(mask);solid=Image.new('RGB',size,(18,27,43));sd=ImageDraw.Draw(solid);key=next(k for k in m['keys']if k['native_frame']==frame);triangles=[]
  for index,name in enumerate(m['parts']):
   v,f=objects[name];v=Rotation.from_quat(key['rotation']).apply(v-m['pivot'])+key['translation'];uv=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS];depth=v[:,2]*COS+v[:,1]*SIN
   for tri in f:
    poly=[tuple(x)for x in (uv[tri]-box[:2])*scale];color=(160,175,195)if name=='Tipped barrel canopy shell'else(90+(index*37)%130,90+(index*23)%130,90+(index*17)%130);triangles.append((depth[tri].mean(),poly,color))
    if name=='Tipped barrel canopy shell':md.polygon(poly,fill=255)
  for _,poly,color in sorted(triangles,key=lambda r:r[0]):sd.polygon(poly,fill=color)
  array=np.array(src);edge=np.array(mask)>np.array(mask.filter(ImageFilter.MinFilter(3)));array[edge]=(40,255,170)
  for col,im in enumerate([src,solid,Image.fromarray(array)]):sheet.paste(im,(col*size[0],row*(size[1]+22)+22));ImageDraw.Draw(sheet).text((col*size[0]+4,row*(size[1]+22)+4),f'{frame}: '+['native','triangle-sort receiver','canopy boundary'][col],fill='white')
  records.append({'frame':frame,'canopy_projected_pixels':int((np.array(mask)>0).sum())})
 dest=root/'receiver-source-cpu-v1';dest.mkdir(exist_ok=True);sheet.save(dest/'source-solid-canopy.png');(dest/'report.json').write_text(json.dumps({'receiver_sha256':m['model_sha256'],'records':records,'limits':['Triangle-average painter order is diagnostic only; actual saved-model render remains required.','Green canopy projected boundary includes surfaces occluded by other receiver parts and panel.','No models changed.']},indent=2)+'\n')
if __name__=='__main__':main()

"""Record exact rigid wheel projections against early native artwork without edits."""
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 root=OUT/'south-cart';scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');m=json.loads((root/'receiver-early-pose-candidate-v1/manifest.json').read_text());key=m['keys'][0];box=np.array([1040,730,1230,910]);scale=3;size=tuple((box[2:]-box[:2])*scale);sheet=Image.new('RGB',(size[0]*2,size[1]+24),(18,27,43));f=owner['frames'][64];assert hashlib.sha256((LIB/f['path']).read_bytes()).hexdigest()==f['sha256'];canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(Image.open(LIB/f['path']).convert('RGBA'),tuple(np.array(owner['display_position'])+f['offset']));crop=canvas.crop(tuple(box)).resize(size,Image.Resampling.NEAREST);rows=[]
 for col in range(2):sheet.paste(crop,(col*size[0],24),crop)
 d=ImageDraw.Draw(sheet);r=Rotation.from_quat(key['rotation']);t=np.array(key['translation'])
 for i,(name,(v,faces))in enumerate((x for x in objects.items()if x[0].startswith('Wheel'))):
  q=r.apply(v-m['pivot'])+t;uv=np.c_[q[:,0],q[:,2]*SIN-q[:,1]*COS];h=uv[ConvexHull(uv).vertices];center=(uv.min(0)+uv.max(0))/2;color=[(255,70,130),(50,240,255),(150,255,60),(255,200,30)][i];poly=(h-box[:2])*scale+[size[0],24];d.line([tuple(x)for x in np.r_[poly,poly[:1]]],fill=color,width=2);c=(center-box[:2])*scale+[size[0],24];d.text(tuple(c),str(i),fill=color);rows.append(dict(label=i,name=name,screen_center=center.tolist(),screen_bounds=[*uv.min(0),*uv.max(0)]))
 d.text((3,3),'Native frame64, source pixels',fill='white');d.text((size[0]+3,3),'Rigid fitted receiver: full wheel hulls, no occlusion',fill='white');dest=root/'early-wheel-source-diagnostic-v1';dest.mkdir(exist_ok=False);sheet.save(dest/'source-wheel-hulls.png');(dest/'report.json').write_text(json.dumps(dict(source_sha256=f['sha256'],receiver_sha256=m['model_sha256'],rows=rows,limits=['Hull outlines include occluded wheel surfaces; identify source-visible wheel arcs before fitting.','This is a diagnostic, not saved-model review or a motion approval.']),indent=2)+'\n');print(rows)
if __name__=='__main__':main()

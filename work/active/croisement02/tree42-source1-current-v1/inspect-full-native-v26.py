from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v26';D=O/'full-attribution-review';D.mkdir(exist_ok=True)
receiver=np.array(Image.open(B/'input/receiver-color.png'))[659:1016,594:962]
rows=[]
for phase in range(14):
 z=np.load(O/f'outside-attribution-{phase:02}.npz');a=z['after'];bg=z['native_background'];known=z['changed']&~z['possible_other'];comp=a.copy();comp[a[:,:,3]==0]=receiver[a[:,:,3]==0];bad=known&np.any(comp!=bg,2);opaque=bad&(a[:,:,3]>0);exposed=bad&(a[:,:,3]==0)
 rows.append({'phase':phase,'opaque_retained_mismatch_count':int(opaque.sum()),'exposed_approved_ground_differs_from_original_background':int(exposed.sum()),'exposed_approved_ground_coordinates':[[int(x),int(y)]for y,x in np.argwhere(exposed)],'opaque_mismatches':[{'xy':[int(x),int(y)],'native_background':bg[y,x].tolist(),'model':a[y,x].tolist(),'approved_ground':receiver[y,x].tolist()}for y,x in np.argwhere(opaque)]})
 if phase in [0,7]:
  overlay=bg.copy();overlay[:,:,:3]=(overlay[:,:,:3].astype(float)*.45).astype(np.uint8);overlay[exposed]=[255,80,80,255];overlay[opaque]=[255,220,0,255];overlay[z['changed']&z['possible_other']]=[120,100,255,255]
  panels=[('Independent original background',bg),('New saved model CPU / phase '+str(phase),a),('Approved ground under transparent model',comp),('Red: exposed ground; yellow: opaque; blue: other possible',overlay)]
  sheet=Image.new('RGB',(736,2*(357+36)),(30,30,30));draw=ImageDraw.Draw(sheet)
  for i,(title,im)in enumerate(panels):
   x=(i%2)*368;y=(i//2)*393;draw.text((x+5,y+7),title,fill='white');sheet.paste(Image.fromarray(im).convert('RGB'),(x,y+36))
  sheet.save(D/f'phase-{phase:02}-classification.png')
ns={'__file__':str(B/'audit-coherent-owner-body-v25.py')};exec((B/'audit-coherent-owner-body-v25.py').read_text().split('rows=[]\nfor phase')[0],ns)
a,z,owner=ns['raster'](7,True)
for pt in rows[7]['opaque_mismatches']:
 x,y=pt['xy'];code=int(owner[y,x]);pt.update(material=code//100000,triangle=code%100000,ray_depth=float(z[y,x]))
wood={'xy':[245,130],'actual_rgba':a[130,245].tolist(),'material_triangle_code':int(owner[130,245]),'encoded_depth':round(((130+.5+659)*np.sin(np.radians(35))**2+z[130,245]*np.sin(np.radians(35))*np.cos(np.radians(35)))/1152*65535)}
assert wood['encoded_depth']==55094,wood
(D/'report.json').write_text(json.dumps({'status':'UNRESOLVED_FULL_SCOPE_DIAGNOSIS_NOT_APPROVAL','cpu_not_actual_gpu':True,'wood':wood,'rows':rows,'limits':['Source1 alpha/domain is unchanged. No exception or comparator waiver is made.','Ground-only composition is a diagnostic: approval of the receiver image does not prove depth/occlusion composition.','Static background artwork may contain trees or shadows removed by approved ground filling; this report does not assert semantic identity from RGB.','Other contributor labels conservatively union all possible native frames.','New geometry has 3013 closed cell components, not one connected canopy.']},indent=2)+'\n')
print(json.dumps({'wood':wood,'opaque_materials':sorted(set(p['material']for p in rows[7]['opaque_mismatches'])),'rows':[{'phase':r['phase'],'opaque':r['opaque_retained_mismatch_count'],'exposed':r['exposed_approved_ground_differs_from_original_background']}for r in rows]},indent=2))

from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v26';index=json.loads((O/'native-context-index.json').read_text());R=O/'native-context';pins={};cache={}
def image(ref):
 sha=ref['sha256']
 if sha not in cache:
  p=R/Path(ref['path']).name;b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==sha;im=np.array(Image.open(p).convert('RGBA'));assert(im.shape[1],im.shape[0])==(ref['width'],ref['height']);cache[sha]=im;pins[str(p)]=sha
 return cache[sha]
bg=image(index['background'])[659:1016,594:962];other=np.zeros((357,368),bool);layer_counts=[]
for entry in index['entries']:
 mask=np.zeros_like(other)
 for f in entry['frames']:
  im=image(f['ref']);x,y=f['map_position'];x-=594;y-=659;lo=[max(0,x),max(0,y)];hi=[min(368,x+im.shape[1]),min(357,y+im.shape[0])];mask[lo[1]:hi[1],lo[0]:hi[0]]|=im[lo[1]-y:hi[1]-y,lo[0]-x:hi[0]-x,3]>0
 other|=mask;layer_counts.append({'kind':entry['kind'],'id':entry['id'],'possible_opaque_pixels_any_state':int(mask.sum())})
receiver=np.array(Image.open(B/'input/receiver-color.png'))[659:1016,594:962];rows=[]
for phase in range(14):
 old=np.array(Image.open(B/f'coherent-owner-body-v25-cpu-audit/phase-{phase:02}-before-cpu.png'));new=np.array(Image.open(B/f'coherent-owner-body-v25-cpu-audit/phase-{phase:02}-after-cpu.png'));native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));changed=np.any(old!=new,axis=2)&(native[:,:,3]==0);known=changed&~other;oldexact=np.all(old==bg,axis=2);newexact=np.all(new==bg,axis=2);regressed=known&oldexact&~newexact;composite=new.copy();composite[new[:,:,3]==0]=receiver[new[:,:,3]==0];compositeexact=np.all(composite==bg,axis=2);detail=[{'xy':[int(x),int(y)],'native_background':bg[y,x].tolist(),'old':old[y,x].tolist(),'new':new[y,x].tolist(),'qualified_receiver':receiver[y,x].tolist()}for y,x in np.argwhere(regressed)];r={'phase':phase,'changed_outside_rgba':int(changed.sum()),'other_possible_contributor':int((changed&other).sum()),'independent_background_only':int(known.sum()),'new_background_exact':int((known&newexact).sum()),'old_background_exact_regressed':int(regressed.sum()),'neither_old_nor_new_matches_background':int((known&~oldexact&~newexact).sum()),'new_transparent_known_background':int((known&(new[:,:,3]==0)).sum()),'new_plus_qualified_receiver_background_exact':int((known&compositeexact).sum()),'regressions':detail};rows.append(r);np.savez_compressed(O/f'outside-attribution-{phase:02}.npz',changed=changed,possible_other=other,native_background=bg,before=old,after=new,original_source=native);print({k:v for k,v in r.items()if k!='regressions'},flush=True)
(O/'full-native-outside-attribution.json').write_text(json.dumps({'status':'CPU_NATIVE_ATTRIBUTION_NOT_PRESERVATION_PASS','all_native_bounds_examined':True,'other_layer_policy':'Union of every intersecting native frame/state; ambiguous pixels are not asserted background-only. No timing or draw-order assumption.','source_owner':'Exact original source1 alpha remains independent and unchanged.','layer_counts':layer_counts,'pins':pins,'rows':rows,'limits':['Original before/after RGBA/depth comparison remains authoritative and FAIL; this separate attribution does not waive it.','New geometry/source regrouping requires review.','Qualified receiver composite diagnostic uses color under transparent pixels only, not a new GPU depth-composition proof.']},indent=2)+'\n')

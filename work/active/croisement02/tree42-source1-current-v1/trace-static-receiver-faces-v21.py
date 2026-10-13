from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;scope=json.loads((B/'static-background-scope-v3/scope.json').read_text());points={tuple(q['xy']):q['background_rgba']for row in scope['rows']for q in row['points']};env={'__file__':str(B/'audit-observed-front-v19.py')};exec((B/'audit-observed-front-v19.py').read_text().split('rows=[]\nfor phase')[0],env);O=B/'static-receiver-face-context-v21';O.mkdir(exist_ok=True);rows=[]
for phase in range(14):
 rgba,depth,owner=env['raster'](phase,False);native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));pts=[]
 for (x,y),expected in sorted(points.items()):
  if native[y,x,3]:continue
  label=int(owner[y,x]);mat=label//100000 if label>=0 else None;tri=label%100000 if label>=0 else None;info={'xy':[x,y],'expected_background_rgba':expected,'old_rgba':rgba[y,x].tolist(),'old_matches_background':rgba[y,x].tolist()==expected,'material':mat,'triangle':tri,'ray_depth':float(depth[y,x])if np.isfinite(depth[y,x])else None}
  if mat is not None:
   p=next(p for mesh in env['g']['meshes']for p in mesh['primitives']if p['material']==mat);ids=env['acc'](p['indices']).astype(int).reshape(-1,3)[tri];info['vertex_ids']=ids.tolist();info['source_ownership_attribute']=env['acc'](p['attributes']['COLOR_0'])[ids].tolist()if'COLOR_0'in p['attributes']else None
  pts.append(info)
 rows.append({'phase':phase,'points':pts});print(phase,'background points',len(pts),'already exact',sum(p['old_matches_background']for p in pts),flush=True)
(O/'original-face-context.json').write_text(json.dumps({'status':'READ_ONLY_ORIGINAL_RECEIVER_FACE_CONTEXT','scope':'All36 independently attributed native-background points, evaluated only in phases where native source1 is absent. Exact old saved geometry and phase appearance under measured4bit CPU raster. Original face identity alone is not physical ownership approval.','rows':rows},indent=2)+'\n')

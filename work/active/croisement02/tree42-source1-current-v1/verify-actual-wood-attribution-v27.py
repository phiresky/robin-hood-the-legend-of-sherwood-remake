from pathlib import Path
import json,math
import numpy as np
B=Path(__file__).resolve().parent;O=B/'coherent-owner-full-attribution-v27';s=(B/'audit-coherent-owner-body-v25.py').read_text().split('rows=[]\nfor phase')[0];s=s.replace('coherent-owner-body-v25/phase-','coherent-owner-body-v27/phase-').replace("for ni,node in enumerate(sg['nodes']):\n", "for ni,node in enumerate(sg['nodes']):\n  if ni not in [1,3]:continue\n");ctx={'__file__':str(B/'audit-coherent-owner-body-v25.py')};exec(s,ctx);color,depth,owner=ctx['raster'](0,True);rows=[];a=math.radians(35)
for phase in json.loads((O/'report.json').read_text())['rows']:
 points=[]
 for p in phase['opaque_nonexact']:
  x,y=p['xy'];z=depth[y,x];encoded=round(((y+.5+659)*math.sin(a)**2+z*math.sin(a)*math.cos(a))/1152*65535)if np.isfinite(z)else None;points.append({**p,'retained_wood_cpu_rgba':color[y,x].tolist(),'retained_wood_cpu_depth':encoded,'material':int(owner[y,x]//100000),'triangle':int(owner[y,x]%100000),'rgba_exact':color[y,x].tolist()==p['actual_model'],'depth_exact':encoded==p['actual_depth']})
 rows.append({'phase':phase['phase'],'opaque_nonexact_count':len(points),'wood_rgba_and_depth_exact':sum(p['rgba_exact']and p['depth_exact']for p in points),'wood_rgba_exact':sum(p['rgba_exact']for p in points),'points':points})
(O/'wood-attribution.json').write_text(json.dumps({'status':'RETAINED_WOOD_PROVENANCE_CHECK','rows':rows,'limits':['Wood positions/materials/UV/images are byte-preserved by the independent V27 representation proof.','CPU source ray comparison is supplemental; discrepancies are explicit rather than assigned a relaxed depth tolerance.','Unchanged approved wood can differ from native background artwork and still needs scope disclosure; this is not full native-background parity.']},indent=2)+'\n');print([{k:v for k,v in r.items()if k!='points'}for r in rows])

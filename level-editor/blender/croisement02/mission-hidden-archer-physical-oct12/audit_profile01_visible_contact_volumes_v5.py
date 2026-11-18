"""Check source-visible retained-wood samples against each saved volume."""
from pathlib import Path
import json,hashlib,numpy as np
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';b=B/'continuous-volumes-v5';r=json.loads((B/'four-volumes-v1/visible-wood-contact-diagnostic-v1.json').read_text())
for row in r['rows']:
 path=b/row['phase']/'solid-mesh.npz';d=np.load(path);row['volume_sha256']=hashlib.sha256(path.read_bytes()).hexdigest();t=d['art_depth_vertices'][d['triangles']];u=t[:,1,:2]-t[:,0,:2];v=t[:,2,:2]-t[:,0,:2];den=u[:,0]*v[:,1]-u[:,1]*v[:,0];ok=abs(den)>1e-12
 for hit in row['nearest']:
  p=np.array(hit['point']);w=p[:2]-t[:,0,:2];a=np.divide(w[:,0]*v[:,1]-w[:,1]*v[:,0],den,out=np.zeros(len(t)),where=ok);c=np.divide(u[:,0]*w[:,1]-u[:,1]*w[:,0],den,out=np.zeros(len(t)),where=ok);inside=ok&(a>=0)&(c>=0)&(a+c<=1);depth=(t[:,0,2]+a*(t[:,1,2]-t[:,0,2])+c*(t[:,2,2]-t[:,0,2]))[inside];hit['volume_ray_depths']=sorted(depth.tolist());hit['inside_volume']=bool(len(depth)>1 and depth.min()<=p[2]<=depth.max())
 row['visible_wood_samples_inside_volume']=sum(h['inside_volume']for h in row['nearest'])
r['status']='GEOMETRIC_SOURCE_VISIBLE_CONTACT_SAMPLES';r['limits']+=['Checks nearest 20 known-pixel wood intersections; does not establish GPU opacity, native ownership, or smooth animation.']
(b/'visible-wood-contact-volume-v5.json').write_text(json.dumps(r,indent=2)+'\n');print([(row['phase'],row['visible_wood_samples_inside_volume'])for row in r['rows']])

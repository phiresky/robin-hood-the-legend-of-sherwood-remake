"""Bound swept rigid log hulls against the pinned terrain between saved poses."""
from pathlib import Path
import json,sys,hashlib,itertools
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path.insert(0,str(B));from terrain_triangle_clearance import Terrain
O=D/sys.argv[1];motion=json.loads((O/'motion.json').read_text());source=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in source['custom_vertices']];radii=[np.linalg.norm(v,axis=1).max()for v in local];bank=B/'baseline/bank-contact-all-triangles.json';terrain=Terrain(json.loads(bank.read_text())['triangles']);corners=np.array(list(itertools.product((-1,1),repeat=3)));TOL=.001;MAX_DEPTH=12

def clearance(v):
 uv=v[:,[0,2]];ids=np.flatnonzero(np.all(terrain.hi>=uv.min(0)-1e-9,axis=1)&np.all(terrain.lo<=uv.max(0)+1e-9,axis=1));height=max(0,float(terrain.t[ids,:,1].max()))if len(ids)else 0.;lower=float(v[:,1].min()-height)
 if lower>=-TOL:return lower
 h=ConvexHull(v);return float(terrain.clearance(v,h.simplices))

def check(i,ra,ca,rb,cb,depth=0):
 anglevec=Rotation.from_matrix(ra.T@rb).as_rotvec();error=radii[i]*float(anglevec@anglevec)/8;va=local[i]@ra.T+ca;vb=local[i]@rb.T+cb;ends=np.concatenate((va,vb));outer=(ends[:,None,:]+corners[None,:,:]*error).reshape(-1,3);gap=clearance(outer)
 if gap>=-TOL:return True,depth,gap,'bounded swept hull'
 # A negative conservative sweep does not itself establish a collision.
 if depth==0:
  direct=min(clearance(va),clearance(vb))
  if direct<-TOL:return False,depth,direct,'endpoint terrain penetration'
 if depth>=MAX_DEPTH:return False,depth,gap,'unresolved conservative swept bound'
 rm=ra@Rotation.from_rotvec(anglevec*.5).as_matrix();cm=(ca+cb)/2;one=check(i,ra,ca,rm,cm,depth+1)
 if not one[0]:return one
 two=check(i,rm,cm,rb,cb,depth+1);return two[0],max(one[1],two[1]),min(one[2],two[2]),two[3]
rows=[]
for a,b in zip(motion['samples'],motion['samples'][1:]):
 bodies=[]
 for i,(pa,pb)in enumerate(zip(a['poses'],b['poses'])):
  passed,depth,gap,method=check(i,np.array(pa['rotation']),np.array(pa['center']),np.array(pb['rotation']),np.array(pb['center']));bodies.append({'piece':i,'certified':passed,'max_subdivision_depth':depth,'clearance_bound':gap,'method':method})
 row={'start_tick':a['tick'],'end_tick':b['tick'],'bodies':bodies};rows.append(row);bad=[b for b in bodies if not b['certified']];print(a['tick'],b['tick'],'uncertified',bad,flush=True)
 if bad:break
result={'status':'CONTINUOUS_BANK_CLEARANCE_CERTIFIED'if len(rows)==len(motion['samples'])-1 and all(b['certified']for r in rows for b in r['bodies'])else'CONTINUOUS_BANK_CERTIFICATE_INCOMPLETE','motion_sha256':hashlib.sha256((O/'motion.json').read_bytes()).hexdigest(),'bank_sha256':hashlib.sha256(bank.read_bytes()).hexdigest(),'tolerance_source_units':TOL,'rows':rows,'method':'Convex hull of both endpoint solids enlarged in every axis by radius*angle²/8 bounds all linear-center/shortest-quaternion poses. Projected triangle intersections bound terrain clearance over this complete swept volume; adaptive subdivision reduces conservatism.','limitations':['Bank is the transferred piecewise-linear heightfield; no gravity equilibrium claim.','Failure to certify a conservative swept bound is not necessarily an actual collision.']};(O/'continuous-bank-audit.json').write_text(json.dumps(result,indent=2)+'\n')

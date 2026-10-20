"""Fit continuous rigid-body progress to native phases; no geometry clipping."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'eighteen-native-progress-oct20-v1';O.mkdir(exist_ok=False);source=D/'source-short-blunt-left-end-v46/fit.json';endpath=D/'eighteen-terminal-ray-supported-oct20-v2/fit.json';original=json.loads(source.read_text());end=json.loads(endpath.read_text());vs=[np.array(v)for v in original['custom_vertices']];starts=np.array([v.mean(0)for v in vs]);ends=np.array([p['center']for p in end['poses']]);rotvecs=np.array([Rotation.from_matrix(p['rotation']).as_rotvec()for p in end['poses']]);P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]]);tree=np.isfinite(np.load(D/'tree30-actual-wood-depth-oct20-v1/depth.npz')['depth']);cache=np.zeros((18,101,237,256),bool)
def pose(i,f):
 rot=Rotation.from_rotvec(rotvecs[i]*f).as_matrix();center=starts[i]*(1-f)+ends[i]*f;v=(vs[i]-starts[i])@rot.T+center;return v,rot,center
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 for i in range(18):
  for j in range(101):
   v,_,_=pose(i,j/100);xy=v@P.T-[390,441];h=ConvexHull(xy);im=Image.new('1',(256,237));ImageDraw.Draw(im).polygon([tuple(q)for q in xy[h.vertices]],fill=1);cache[i,j]=np.asarray(im)&~tree
 previous=np.zeros(18,dtype=int);progress=[];rows=[]
 for tick in range(0,88,3):
  src=np.array(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png'))[:,:,3]>0;linear=tick/87*100;lo=np.maximum(previous,max(0,int(linear-16)));hi=min(100,int(linear+22));current=np.clip(np.full(18,round(linear)),lo,hi)
  if tick==0:current[:]=0
  elif tick==87:current[:]=100
  else:
   for iteration in range(2):
    for i in range(18):
     other=np.any(cache[np.arange(18)!=i,current[np.arange(18)!=i]],axis=0);best=None
     for candidate in range(int(lo[i]),hi+1):
      union=other|cache[i,candidate];missing=int((src&~union).sum());extra=int((union&~src).sum());loss=missing+.8*extra+.5*(candidate-linear)**2
      if best is None or loss<best[0]:best=(loss,candidate)
     current[i]=best[1]
  union=np.any(cache[np.arange(18),current],axis=0);row={'tick':tick,'proxy_missing':int((src&~union).sum()),'proxy_extra':int((union&~src).sum()),'progress':current.tolist()};rows.append(row);progress.append(current.copy());previous=current;print(row,flush=True)
 samples=[]
 for tick in range(88):
  fs=[float(np.interp(tick,list(range(0,88,3)),np.array(progress)[:,i]))/100 for i in range(18)];poses=[]
  for i,f in enumerate(fs):
   v,rot,c=pose(i,f);poses.append({'piece':i,'center':c.tolist(),'rotation':rot.tolist(),'source_center':starts[i].tolist(),'progress':f})
  samples.append({'tick':tick,'poses':poses})
 report={'status':'PRIVATE_RIGID_KINEMATIC_SOURCE_FIT_REQUIRES_ACTUAL_DEPTH_CONTACT_AND_CONTINUITY_AUDITS','tick_rate':25,'source_geometry_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'endpoint_sha256':hashlib.sha256(endpath.read_bytes()).hexdigest(),'samples':samples,'proxy_source_rows':rows,'limitations':['All eighteen original solids persist with rigid transforms.','Progress is inferred from silhouette matching; not recovered native per-log identity.','Optimization uses projected opaque tree coverage as a proxy only; actual ray-depth comparison must validate every phase.','Endpoint gravity probe was unstable; intermediate collisions and terrain are not certified.']};(O/'motion.json').write_text(json.dumps(report,indent=2)+'\n')
finally:release()

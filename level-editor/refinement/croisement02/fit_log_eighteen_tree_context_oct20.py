"""Private source-silhouette fit of all eighteen approved rigid solids."""
from pathlib import Path
import os,sys,json,hashlib
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.optimize import differential_evolution
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'eighteen-terminal-tree-context-oct20-v1';O.mkdir(exist_ok=False)
fpath=D/'source-short-blunt-left-end-v46/fit.json';f=json.loads(fpath.read_text());base=json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/log-applied-geometry.json').read_text())['bodies'];source=D.parent/'state-target-evidence/log-trap/full-motion/087.png';im=Image.open(source).convert('RGBA');src=np.array(im)[:,:,3]>0;P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]]);ray=np.cross(P[0],P[1]);occ_image=Image.new('L',im.size);occ_image.paste(Image.open(D.parent/'baseline/masks/000030.png'),(-70,90));occ=np.array(occ_image)>0;vertices=[np.array(v) for v in f['custom_vertices']];centers=[v.mean(0) for v in vertices];axes=[]
for v in vertices:
 _,_,a=np.linalg.svd(v-v.mean(0));axes.append(a[0])
# Seeds suggest location only. The eighteen solids and their persistent identities stay exact.
long_ids=[14,12,13,10,11,5,6,7,8,2,3,4];seedmap={i:j%10 for j,i in enumerate(long_ids)};seedmap.update({0:8,1:5,9:6,15:4,16:9,17:3});seeds=[];rot=[]
for i,v in enumerate(vertices):
 b=base[seedmap[i]];target=np.array(b['principal_axes'])[0];target=target if target@axes[i]>=0 else -target
 rr,_=Rotation.align_vectors([target],[axes[i]]);rot.append(rr.as_matrix());c=np.array(b['center']).copy()
 if i in [3,4]:c+=np.array([0,17,0])
 if i in [0,1,9,15,16,17]:c+=np.array([0,8,0])
 seeds.append(c)
seeds=np.array(seeds);q=np.zeros((18,4))
def posed(i,p):
 # rigid camera-ray rotation, ground yaw, and native-image translations only
 rr=Rotation.from_rotvec(ray*np.deg2rad(p[0])).as_matrix()@Rotation.from_rotvec(np.array([0,1,0])*np.deg2rad(p[1])).as_matrix()@rot[i]
 c=seeds[i]+np.array([p[2],0,p[3]/P[1,2]]);return (vertices[i]-centers[i])@rr.T+c,rr,c
def mask(i,p):
 v,_,_=posed(i,p);xy=v@P.T-[390,441];h=ConvexHull(xy);out=Image.new('1',im.size);ImageDraw.Draw(out).polygon([tuple(x) for x in xy[h.vertices]],fill=1);return np.asarray(out,dtype=bool)
ms=[mask(i,q[i])for i in range(18)];history=[]
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 for rnd in range(3):
  for i in long_ids+[0,1,9,15,16,17]:
   others=np.any([m for j,m in enumerate(ms)if j!=i],axis=0)
   def loss(p):
    own=mask(i,p);union=others|own;missing=np.count_nonzero(src&~union);extra=np.count_nonzero(union&~src&~occ);return float(2*missing+1.8*extra+.008*np.square(p[:2]).sum()+.035*np.square(p[2:]).sum())
   r=differential_evolution(loss,[(-3,3),(-10,10),(-24,24),(-24,24)],popsize=7,maxiter=35,tol=.003,polish=False,seed=1000+rnd*18+i,x0=q[i]);q[i]=r.x;ms[i]=mask(i,q[i])
  union=np.any(ms,axis=0);history.append({'round':rnd,'missing':int((src&~union).sum()),'extra':int((union&~src).sum()),'extra_outside_tree_mask':int((union&~src&~occ).sum())});print(history[-1],flush=True)
  poses=[]
  for i,p in enumerate(q):
   v,rr,c=posed(i,p);poses.append({'piece':i,'rotation':rr.tolist(),'center':c.tolist(),'source_center':centers[i].tolist(),'vertices':v.tolist(),'triangles':ConvexHull(vertices[i]).simplices.tolist(),'parameters':p.tolist(),'seed_reference_only':seedmap[i]})
  (O/'fit.json').write_text(json.dumps({'status':'PRIVATE_18_RIGID_SOURCE_FIT_PHYSICS_AND_IDENTITIES_UNVERIFIED','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'approved_geometry_sha256':hashlib.sha256(fpath.read_bytes()).hexdigest(),'piece_count':18,'poses':poses,'history':history,'limitations':['Seed permutation is a hypothesis, not native log identity.','No scaling, deletion, fragmentation or shape change.','All eighteen bodies retained; depth, terrain and mutual contacts still require fitting.','No intermediate trajectory qualification.','Foreground mask30 placement follows historical fitter crop offset (-70,90), awaiting authoritative placement metadata. Mask affects source scoring only; solids are not clipped or erased.']},indent=2)+'\n')
  a=np.array(im);a[union&~src]=[255,70,170,255];a[src&~union]=[20,230,255,255];Image.fromarray(a).save(O/f'comparison-round-{rnd}.png')
finally:release()

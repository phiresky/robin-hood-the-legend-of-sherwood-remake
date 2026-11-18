"""Evaluate rigid log silhouettes with actual opaque foreground tree depth."""
from pathlib import Path
import json,hashlib,sys
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';T=D/'tree30-actual-wood-depth-oct20-v1';tree=np.load(T/'depth.npz')['depth'];src=np.array(Image.open(D.parent/'state-target-evidence/log-trap/full-motion/087.png'))[:,:,3]>0;S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));ray=np.array([0,S,C]);yy,xx=np.mgrid[:237,:256];base=np.stack([xx+390.5,-C*(yy+441.5),S*(yy+441.5)],axis=-1).reshape(-1,3)
def depth(vertices):
 h=ConvexHull(vertices);n=h.equations[:,:3];d=h.equations[:,3];den=n@ray;lo=np.full(len(base),-np.inf);hi=np.full(len(base),np.inf);valid=np.ones(len(base),bool)
 for normal,constant,speed in zip(n,d,den):
  q=base@normal+constant
  if abs(speed)<1e-10:valid&=q<=1e-8
  elif speed>0:hi=np.minimum(hi,-q/speed)
  else:lo=np.maximum(lo,-q/speed)
 return np.where(valid&(lo<=hi+1e-8),hi,-np.inf).reshape(237,256)
rows=[]
for name in sys.argv[1:] or ['eighteen-terminal-rigid-sourcefit-oct20-v1','eighteen-terminal-tree-context-oct20-v1','eighteen-terminal-tree-settled-oct20-v1','eighteen-terminal-hidden-seed-oct20-v1']:
 p=D/name/'fit.json';m=json.loads(p.read_text());ds=np.array([depth(np.array(q['vertices']))for q in m['poses']]);union=np.max(ds,axis=0);visible=np.isfinite(union)&(union>tree+1e-5);covered=np.isfinite(union)&~visible;row={'candidate':name,'model_pose_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'source_missing':int((src&~visible).sum()),'source_extra':int((visible&~src).sum()),'wood_occluded_pixels':int(covered.sum()),'per_piece': [{'piece':i,'projected_pixels':int(np.isfinite(ds[i]).sum()),'behind_actual_tree_pixels':int((np.isfinite(ds[i])&(ds[i]<=tree+1e-5)).sum())}for i in range(18)]};rows.append(row);a=np.array(Image.open(D.parent/'state-target-evidence/log-trap/full-motion/087.png'));a[visible&~src]=[255,70,170,255];a[src&~visible]=[20,230,255,255];Image.fromarray(a).save(D/name/'actual-tree-source-comparison.png');print({k:v for k,v in row.items()if k!='per_piece'},flush=True)
(T/('candidate-visibility-'+sys.argv[1]+'.json' if len(sys.argv)>1 else 'candidate-visibility.json')).write_text(json.dumps({'status':'EXACT_CONVEX_LOG_RAYS_AGAINST_OPAQUE_CANONICAL_TREE_WOOD','candidates':rows,'limitations':['Crown alpha surfaces excluded; no generic mask clipping.','Pixel-center geometric ray tests differ at antialias boundaries from inclusive polygon rasters.','Source agreement does not establish terrain contacts, stability or a continuous trajectory.']},indent=2)+'\n')

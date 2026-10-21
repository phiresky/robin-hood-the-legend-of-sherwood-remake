"""Check all native phases of the persistent 18-solid release hypothesis."""
from pathlib import Path
import json, hashlib, sys
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image, ImageDraw
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1')
I=D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-rigid-release-oct20-v1');O=D/sys.argv[3] if len(sys.argv)>3 else I;O.mkdir(exist_ok=True);tree_dir=sys.argv[2] if len(sys.argv)>2 else 'tree30-actual-wood-depth-oct20-v1'
source=D/'source-short-blunt-left-end-v46/fit.json'
verts=[np.asarray(v) for v in json.loads(source.read_text())['custom_vertices']]
motion=json.loads((I/'motion.json').read_text())
tree=np.load(D/tree_dir/'depth.npz')['depth']
S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));ray=np.array([0,S,C])
yy,xx=np.mgrid[:237,:256]
base=np.stack([xx+390.5,-C*(yy+441.5),S*(yy+441.5)],axis=-1).reshape(-1,3)
def depth(vertices):
 h=ConvexHull(vertices);lo=np.full(len(base),-np.inf);hi=np.full(len(base),np.inf);valid=np.ones(len(base),bool)
 for normal,constant in zip(h.equations[:,:3],h.equations[:,3]):
  speed=normal@ray;q=base@normal+constant
  if abs(speed)<1e-10:valid&=q<=1e-8
  elif speed>0:hi=np.minimum(hi,-q/speed)
  else:lo=np.maximum(lo,-q/speed)
 return np.where(valid&(lo<=hi+1e-8),hi,-np.inf).reshape(237,256)
rows=[];sheet=Image.new('RGB',(256*5,267*6),(15,25,45));draw=ImageDraw.Draw(sheet)
for tick in range(0,88,3):
 poses=next(s['poses']for s in motion['samples']if abs(s['tick']-tick)<1e-8);ds=[]
 for v,p in zip(verts,poses):
  R=np.asarray(p['rotation']);assert np.max(abs(R.T@R-np.eye(3)))<1e-5
  ds.append(depth((v-v.mean(axis=0))@R.T+np.asarray(p['center'])))
 union=np.max(ds,axis=0);visible=np.isfinite(union)&(union>tree+1e-5)
 im=np.asarray(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png')).copy();src=im[:,:,3]>0
 if tick in [0,24,39,66,87] or '--all-depth' in sys.argv[4:]:np.savez_compressed(O/f'depth-{tick:03d}.npz',depth=union,visible=visible,source_alpha=src)
 row={'tick':tick,'source_pixels':int(src.sum()),'missing':int((src&~visible).sum()),'extra':int((visible&~src).sum()),'tree_hidden':int((np.isfinite(union)&~visible).sum())};rows.append(row)
 im[visible&~src]=[255,70,170,255];im[src&~visible]=[20,230,255,255]
 frame=Image.fromarray(im);frame.save(O/f'comparison-{tick:03d}.png');i=tick//3;x=i%5*256;y=i//5*267;sheet.paste(frame,(x,y),frame);draw.text((x+4,y+240),f"{tick:03d}: missing {row['missing']} extra {row['extra']}",fill='white');print(row,flush=True)
sheet.save(O/'all-native-phase-comparison.png')
report={'status':'DIAGNOSTIC_NOT_APPROVED','motion_sha256':hashlib.sha256((I/'motion.json').read_bytes()).hexdigest(),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'phases':rows,'limitations':['Foreground depth: '+tree_dir+'. The foreground model is an explicit visibility hypothesis; no native mask clipping is applied.','Magenta is excess geometry; cyan is missing source. Native source remains unmodified.','Simulation parameters are inferred; source error and contacts must be independently reviewed.']}
(O/'source-audit.json').write_text(json.dumps(report,indent=2)+'\n')

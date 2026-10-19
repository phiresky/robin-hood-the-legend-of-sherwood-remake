"""Probe inferred log depth tilt against frozen native artwork and bank triangles.

No endpoint edits or candidate publication. A source-camera-null translation
holds the inherited absolute center-height ceiling while depth tilt varies.
"""
from pathlib import Path
import sys,json,hashlib,argparse
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[3]
D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
B=D.parent/'physical-trap-motion-oct13-v1'
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B))
import render_slots
from terrain_triangle_clearance import Terrain
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies']
motion=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text())
initial=json.loads((D/'source-fit-v1/fit.json').read_text())['poses']
terminal=json.loads((D/'terminal-rigid-contact-v8/fit.json').read_text())['poses']
terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles'])
s=np.sin(np.deg2rad(35));c=np.cos(np.deg2rad(35));view=np.array([0,s,c]);projection=np.array([[1,0,0],[0,-c,s]])
parser=argparse.ArgumentParser();parser.add_argument('--tick',type=int,default=6);parser.add_argument('--body',type=int,default=0);parser.add_argument('--center-ceiling',type=float);args=parser.parse_args();tick=args.tick;index=args.body;assert tick not in (0,87),'Endpoints are immutable';sample=motion['samples'][tick//3]
original=[(np.array(b['vertices'])-b['center'])@np.array(p['rotation']).T+p['center'] for b,p in zip(base,sample['poses'])]
pose=sample['poses'][index];body=base[index];R=np.array(pose['rotation']);relative=np.array(body['vertices'])-body['center']
axis=np.cross(view,R@np.array(body['principal_axes'][0]));axis/=np.linalg.norm(axis)
maximum=max(initial[index]['center'][1],terminal[index]['center'][1])+4
if args.center_ceiling is not None:maximum=min(maximum,args.center_ceiling)
center=np.array(pose['center'])+view*((maximum-pose['center'][1])/s)
source=Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03}.png').convert('RGBA');alpha=np.asarray(source)[:,:,3]>0
out=D/('depth-tilt-diagnosis-v1' if (tick,index)==(6,0) else f'depth-tilt-tick{tick:03}-body{index:02}-v1');out.mkdir(exist_ok=True)
def raster(vertices):
 im=Image.new('1',(256,237));draw=ImageDraw.Draw(im)
 for v in vertices:
  xy=v@projection.T-[390,441];draw.polygon([tuple(p)for p in xy[ConvexHull(xy).vertices]],fill=1)
 return np.asarray(im)
prior=raster(original);rows=[]
render_slots.acquire()
try:
 for angle in np.arange(-10,10.01,.5):
  rotated=Rotation.from_rotvec(axis*np.deg2rad(angle)).as_matrix()@R
  v=relative@rotated.T+center;vertices=list(original);vertices[index]=v
  mask=raster(vertices);delta=(v-original[index])@projection.T
  rows.append({'angle':float(angle),'bank_clearance':terrain.clearance(v,body['triangles']),'source_missing':int((alpha&~mask).sum()),'source_extra':int((mask&~alpha).sum()),'changed_silhouette_pixels':int((mask!=prior).sum()),'projected_vertex_rms':float(np.sqrt(np.square(delta).mean())),'projected_vertex_max':float(np.linalg.norm(delta,axis=1).max()),'center':center.tolist(),'rotation':rotated.tolist()})
 report={'scope':'Single body depth-tilt diagnostic; other contacts and motion continuity not qualified','tick':tick,'body':index,'native_sha256':hashlib.sha256((D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03}.png').read_bytes()).hexdigest(),'original_missing':int((alpha&~prior).sum()),'original_extra':int((prior&~alpha).sum()),'absolute_height_ceiling':maximum,'rows':rows}
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
 candidates=[r for r in rows if r['bank_clearance']>=.001]
 if candidates:
  best=min(candidates,key=lambda r:(r['source_missing'],r['projected_vertex_rms']));v=relative@np.array(best['rotation']).T+best['center'];vertices=list(original);vertices[index]=v;mask=raster(vertices)
  context=Image.open(D.parent/'baseline/covered.png').convert('RGBA').crop((390,441,646,678));context.alpha_composite(source);image=np.array(context);image[mask&~alpha]=[255,80,180,255];image[alpha&~mask]=[30,230,255,255];Image.fromarray(image).resize((768,711),Image.Resampling.NEAREST).save(out/'best-source-comparison.png')
  print(json.dumps({'original_missing':report['original_missing'],'original_extra':report['original_extra'],'best':best}))
 else:print('No qualifying tilt in probe range')
finally:render_slots.release()

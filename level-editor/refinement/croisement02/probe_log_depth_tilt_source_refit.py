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
def raster(vertices):
 im=Image.new('1',(256,237));draw=ImageDraw.Draw(im)
 for v in vertices:
  xy=v@projection.T-[390,441];draw.polygon([tuple(p)for p in xy[ConvexHull(xy).vertices]],fill=1)
 return np.asarray(im)
out=D/('depth-tilt-diagnosis-v1' if (tick,index)==(6,0) else f'depth-tilt-tick{tick:03}-body{index:02}-v1');prior=raster(original);prior_owned=alpha&prior;data=json.loads((out/'report.json').read_text());rows=[]
render_slots.acquire()
try:
 for candidate in data['rows']:
  if candidate['bank_clearance']<.001 or abs(candidate['angle'])>5:continue
  for dx in np.arange(-1.5,1.51,.25):
   for dy in np.arange(-1.5,1.51,.25):
    center=np.array(candidate['center'])+np.array([dx,0,dy/s]);v=relative@np.array(candidate['rotation']).T+center;vertices=list(original);vertices[index]=v;mask=raster(vertices)
    lost=int((prior_owned&~mask).sum());missing=int((alpha&~mask).sum());extra=int((mask&~alpha).sum())
    if lost or missing>int((alpha&~prior).sum()):continue
    gap=terrain.clearance(v,body['triangles'])
    if gap<.001:continue
    delta=(v-original[index])@projection.T
    rows.append(dict(candidate,center=center.tolist(),native_refit=[float(dx),float(dy)],bank_clearance=gap,source_missing=missing,source_extra=extra,lost_prior_native_pixels=lost,changed_silhouette_pixels=int((mask!=prior).sum()),projected_vertex_rms=float(np.sqrt(np.square(delta).mean())),projected_vertex_max=float(np.linalg.norm(delta,axis=1).max())))
 result={'scope':'Single-body geometry hypothesis only; native mask union test does not establish per-log ownership or pair contact','candidates':len(rows),'original_missing':int((alpha&~prior).sum()),'original_extra':int((prior&~alpha).sum())}
 if rows:
  best=min(rows,key=lambda r:(r['source_missing'],r['source_extra'],abs(r['angle']),np.linalg.norm(r['native_refit'])));result['best']=best
  v=relative@np.array(best['rotation']).T+best['center'];vertices=list(original);vertices[index]=v;mask=raster(vertices);context=Image.open(D.parent/'baseline/covered.png').convert('RGBA').crop((390,441,646,678));context.alpha_composite(source);image=np.array(context);image[mask&~alpha]=[255,80,180,255];image[alpha&~mask]=[30,230,255,255];Image.fromarray(image).resize((768,711),Image.Resampling.NEAREST).save(out/'refitted-source-comparison.png')
 (out/'screen-refit.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
finally:render_slots.release()

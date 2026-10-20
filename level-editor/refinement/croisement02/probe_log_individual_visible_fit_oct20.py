"""Diagnose individual rigid translations needed by the visible native motion."""
from pathlib import Path
import json,sys
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'native-individual-fit-probe-oct20-v1';O.mkdir(exist_ok=False)
# Reuse the exact native foreground frame extraction without running its probe.
helper=R/'level-editor/refinement/croisement02/probe_log_visible_translation_oct20.py';namespace={};exec(helper.read_text().split('records=[]')[0],namespace);weight=namespace['weight'];wood=namespace['wood']
source=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in source['custom_vertices']];motion=json.loads((D/'eighteen-native-shared-banklift-oct20-v2/motion.json').read_text());S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));ray=np.array([0,S,C]);yy,xx=np.mgrid[:237,:256];base=np.stack([xx+390.5,-C*(yy+441.5),S*(yy+441.5)],axis=-1).reshape(-1,3)
def depth(v):
 h=ConvexHull(v);lo=np.full(len(base),-np.inf);hi=np.full(len(base),np.inf);valid=np.ones(len(base),bool)
 for normal,constant in zip(h.equations[:,:3],h.equations[:,3]):
  speed=normal@ray;q=base@normal+constant
  if abs(speed)<1e-10:valid&=q<=1e-8
  elif speed>0:hi=np.minimum(hi,-q/speed)
  else:lo=np.maximum(lo,-q/speed)
 return np.where(valid&(lo<=hi+1e-8),hi,-np.inf).reshape(237,256)
def shift(dep,dx,dy):
 out=np.full(dep.shape,-np.inf);out[max(0,dy):min(237,237+dy),max(0,dx):min(256,256+dx)]=dep[max(0,-dy):min(237,237-dy),max(0,-dx):min(256,256-dx)];return out
records=[];acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 for tick in (24,39,66):
  poses=next(s['poses']for s in motion['samples']if s['tick']==tick);deps=np.array([depth(v@np.array(p['rotation']).T+p['center'])for v,p in zip(local,poses)]);src=np.array(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png'))[:,:,3]>0;offsets=np.zeros((18,2),int);current=deps.copy()
  def metrics(union):
   vis=np.isfinite(union)&(union>wood+1e-5);return float((weight*(src&~vis)).sum()),float((weight*(vis&~src)).sum())
  baseline=metrics(current.max(axis=0))
  for step in (4,2,1):
   for sweep in range(3):
    for i in range(18):
     others=np.delete(current,i,axis=0).max(axis=0);best=None
     for dx in (-step,0,step):
      for dy in (-step,0,step):
       offset=offsets[i]+[dx,dy]
       if max(abs(offset))>20:continue
       candidate=shift(deps[i],*offset);missing,extra=metrics(np.maximum(others,candidate));loss=missing+extra+.2*float(offset@offset)
       if best is None or loss<best[0]:best=(loss,offset,candidate)
     offsets[i]=best[1];current[i]=best[2]
  final=metrics(current.max(axis=0));row=dict(tick=tick,baseline_missing_extra=baseline,fitted_missing_extra=final,piece_screen_offsets=offsets.tolist());records.append(row);print(row,flush=True)
  vis=np.isfinite(current.max(axis=0))&(current.max(axis=0)>wood+1e-5);im=np.array(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png'));im[(src&~vis)&(weight>.5)]=[20,230,255,255];im[(vis&~src)&(weight>.5)]=[255,70,170,255];Image.fromarray(im).save(O/f'phase-{tick:03d}.png')
 (O/'probe.json').write_text(json.dumps(dict(status='DIAGNOSTIC_ONLY_NOT_CONTINUOUS_OR_COLLISION_AUDITED',phases=records,limitations=['Per-body source-plane translations only; no scaling, clipping or source alteration.','Ambient foreground average used to measure source-visible evidence.','Independent per-phase offsets require continuous trajectory, convex and terrain re-audits before adoption.']),indent=2)+'\n')
finally:release()

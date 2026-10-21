"""Fit temporally regularized rigid source trajectories against visible native motion."""
from pathlib import Path
import json,sys,shutil
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'native-visible-relative-fit-oct21-v4';O.mkdir(exist_ok=False)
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
records=[];previous=np.zeros((18,2),int);acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 available=int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024;assert min(shutil.disk_usage(R).free,available)>10*1024**3
 for tick in range(0,88,3):
  poses=next(s['poses']for s in motion['samples']if s['tick']==tick);deps=np.array([depth(v@np.array(p['rotation']).T+p['center'])for v,p in zip(local,poses)]);src=np.array(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png'))[:,:,3]>0;limit=min(40,2*tick,2*(87-tick));offsets=np.clip(previous,-limit,limit) if tick not in (0,87) else np.zeros((18,2),int);current=np.array([shift(dep,*offset)for dep,offset in zip(deps,offsets)])
  def metrics(union):
   vis=np.isfinite(union)&(union>wood+1e-5);return float((weight*(src&~vis)).sum()),float((weight*(vis&~src)).sum())
  baseline=metrics(deps.max(axis=0))
  for step in (() if tick in (0,87) else (4,2,1)):
   for sweep in range(3):
    for i in range(18):
     others=np.delete(current,i,axis=0).max(axis=0);best=None
     for dx in (-step,0,step):
      for dy in (-step,0,step):
       offset=offsets[i]+[dx,dy]
       if max(abs(offset))>limit:continue
       candidate=shift(deps[i],*offset);missing,extra=metrics(np.maximum(others,candidate));loss=missing+extra+.1*float(offset@offset)+.5*float((offset-previous[i])@(offset-previous[i]))
       if best is None or loss<best[0]:best=(loss,offset,candidate)
     offsets[i]=best[1];current[i]=best[2]
  final=metrics(current.max(axis=0));row=dict(tick=tick,baseline_missing_extra=baseline,fitted_missing_extra=final,piece_screen_offsets=offsets.tolist());records.append(row);previous=offsets.copy();print(row,flush=True)
  vis=np.isfinite(current.max(axis=0))&(current.max(axis=0)>wood+1e-5);im=np.array(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png'));im[(src&~vis)&(weight>.5)]=[20,230,255,255];im[(vis&~src)&(weight>.5)]=[255,70,170,255];Image.fromarray(im).save(O/f'phase-{tick:03d}.png')
 for sample in motion['samples']:
  for i,pose in enumerate(sample['poses']):
   offset=np.array([np.interp(sample['tick'],[r['tick']for r in records],[r['piece_screen_offsets'][i][axis]for r in records])for axis in range(2)]);translation=np.array([offset[0],-C*offset[1],S*offset[1]]);pose['center']=(np.array(pose['center'])+translation).tolist();pose['native_visible_screen_offset']=offset.tolist()
 motion['status']='PRIVATE_SOURCE_REFIT_REQUIRES_COLLISION_BANK_AND_SOURCE_AUDITS';motion['limitations'].append('Relative source-plane offsets fitted with temporal regularization; previous collision and terrain certificates are invalidated.');(O/'motion.json').write_text(json.dumps(motion,indent=2)+'\n')
 (O/'probe.json').write_text(json.dumps(dict(status='TEMPORALLY_REGULARIZED_SOURCE_FIT_NOT_COLLISION_AUDITED',phases=records,limitations=['Per-body source-plane translations only; no scaling, clipping or source alteration.','Ambient foreground average used to measure source-visible evidence.','Independent per-phase offsets require continuous trajectory, convex and terrain re-audits before adoption.']),indent=2)+'\n')
finally:release()

"""Infer smooth camera-depth clearance above the bank without altering projected paths."""
from pathlib import Path
import sys,json,hashlib,shutil
import numpy as np
from scipy.spatial import ConvexHull
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)];from terrain_triangle_clearance import Terrain
from render_slots import acquire,release
O=D/(sys.argv[2] if len(sys.argv)>2 else 'eighteen-native-banklift-oct20-v1');O.mkdir(exist_ok=False);source=D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-native-separated-oct20-v3')/'motion.json';m=json.loads(source.read_text());src=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in src['custom_vertices']];faces=[ConvexHull(v).simplices for v in local];terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);ray=np.array([0,np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35))]);times=np.array([s['tick']for s in m['samples']],float);required=np.zeros((len(times),18));history=[];shared=len(sys.argv)>3 and sys.argv[3]=="shared"
def gap(v,i):
 uv=v[:,[0,2]];ids=np.flatnonzero(np.all(terrain.hi>=uv.min(0)-1e-9,axis=1)&np.all(terrain.lo<=uv.max(0)+1e-9,axis=1));height=max(0,float(terrain.t[ids,:,1].max()))if len(ids)else 0.;lower=float(v[:,1].min()-height)
 return lower if lower>=-.00001 else float(terrain.clearance(v,faces[i]))
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 available=int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024;assert min(shutil.disk_usage(R).free,available)>10*1024**3
 for iteration in range(4):
  failures=0
  for t,sample in enumerate(m['samples']):
   for i,p in enumerate(sample['poses']):
    v=local[i]@np.array(p['rotation']).T+p['center'];amount=required[t,i]
    for step in range(12):
     g=gap(v+ray*amount,i)
     if g>=-.00001:break
     amount+=(-g+.002)/ray[1];failures+=1
    else:raise RuntimeError(f'Clearance failed at {t}/{i}')
    required[t,i]=amount
    if shared:required[t,:]=required[t].max()
  assert np.max(required[[0,-1]])<1e-7,'Endpoint would change'
  min_edge=np.minimum(times[1:-1]-times[0],times[-1]-times[1:-1]);speed=max(4.,float(np.max(required[1:-1]/min_edge[:,None]))+.001)
  for i in range(18):required[:,i]=np.max(required[:,i][None,:]-speed*np.abs(times[:,None]-times[None,:]),axis=1)
  history.append({'iteration':iteration,'negative_clearance_corrections':failures,'max_ray_shift':float(required.max()),'max_ray_speed_per_tick':speed});print(history[-1],flush=True)
  if failures==0:break
 else:raise RuntimeError('Smoothed ray clearance failed to converge')
 for t,sample in enumerate(m['samples']):
  for i,p in enumerate(sample['poses']):p['center']=(np.array(p['center'])+ray*required[t,i]).tolist();p['bank_ray_shift']=float(required[t,i])
 m['status']='PRIVATE_SMOOTH_BANK_CLEARANCE_REQUIRES_PAIR_AND_SOURCE_AUDITS';m['bank_ray_clearance']={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'history':history,'shared_rigid_group_translation':shared,'pairwise_relative_poses_preserved':shared,'camera_projection_preserved':True,'endpoints_preserved':True,'scope':'Inferred trajectory depth, not a native physical measurement'};(O/'motion.json').write_text(json.dumps(m,indent=2)+'\n')
finally:release()

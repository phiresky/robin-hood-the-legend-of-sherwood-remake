"""Probe source-ray depth placement of independently traced shaft axes."""
from pathlib import Path
import json,ast,sys,argparse
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import minimize
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);args=p.parse_args();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
source=D/'static-ready-independent-axis-probe-v1';out=D/'static-ready-independent-axis-depth-v2';out.mkdir(exist_ok=True);assert not(out/'fit.json').exists();f=json.loads((source/'fit.json').read_text());base=json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/log-applied-geometry.json').read_text())['bodies'];helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape')],type_ignores=[]),str(helper),'exec'))
vertices=[(np.array(b['vertices'])-b['center'])@np.array(q['rotation']).T+q['center']for b,q in zip(base,f['poses'])];shapes=[shape(v)for v in vertices];view=np.array([0,np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35))]);pairs=[]
for i in range(10):
 for j in range(i):
  a,b=shapes[j],shapes[i];axes=unique(np.concatenate([a['normals'],b['normals'],np.cross(a['edges'][:,None],b['edges'][None,:]).reshape(-1,3)]));x=a['v']@axes.T;y=b['v']@axes.T;pairs.append((j,i,x.min(0)-y.max(0),y.min(0)-x.max(0),axes@view))
old=json.loads((D/'static-ready-source-placement-v5/saved-contact-report.json').read_text());support_indices=[i for i,q in enumerate(old['pair_clearance'])if abs(q['gap'])<.001];free=[1,2,3,4,6,9]
def depths(x):
 d=np.zeros(10);d[free]=x;return d
def gaps(x):
 d=depths(x);return np.array([np.maximum(lo+(d[a]-d[b])*direction,hi-(d[a]-d[b])*direction).max()for a,b,lo,hi,direction in pairs])
def cost(x):
 g=gaps(x);return 1e5*np.square(np.minimum(g,0)).sum()+np.square(g[support_indices]).sum()+.001*np.square(x).sum()
render_slots.acquire(directory=args.shared_pool)
try:
 result=minimize(cost,np.zeros(len(free)),method='Powell',bounds=[(-30,30)]*len(free),options={'maxiter':150,'xtol':1e-6,'ftol':1e-8});d=depths(result.x);g=gaps(result.x)
 for i,q in enumerate(f['poses']):q['center']=(np.array(q['center'])+view*d[i]).tolist()
 f['status']='PRIVATE_DEPTH_PLACEMENT_REQUIRES_SAVED_BANK_AND_SOURCE_OWNERSHIP';f['source_ray_depth_shift']=d.tolist();f['depth_placement']={'minimum_pair_gap':float(g.min()),'original_support_pair_gaps':[{'pair':[pairs[i][0],pairs[i][1]],'gap':float(g[i])}for i in support_indices],'optimizer_success':bool(result.success),'objective':float(result.fun),'source_projection_preserved_analytically':True};f['limits']+=['Independent axes source projection unchanged by this depth probe; visibility ownership may change and must be rechecked.','Contact optimization does not certify support; inspect saved bank clearance and two supporting contacts for each upper body.'];(out/'fit.json').write_text(json.dumps(f,indent=2)+'\n');print(json.dumps(f['depth_placement'],indent=2))
finally:render_slots.release()

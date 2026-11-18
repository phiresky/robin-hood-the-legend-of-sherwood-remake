"""Joint source-null depth feasibility with exact convex-body separation intervals.

All ten offsets vary together. Fixed native projection, rigid shapes/rotations,
original height ceilings and endpoints are retained. Bank-interval discretization
is conservative and candidates receive exact triangle-clearance readback.
"""
from pathlib import Path
import argparse,json,sys,ast
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import milp,Bounds,LinearConstraint
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1'
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B))
import render_slots
from terrain_triangle_clearance import Terrain
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--reuse-bank-report',type=Path);p.add_argument('--output-name',default='joint-source-depth-tick003-v1');args=p.parse_args();assert args.shared_pool.is_dir();render_slots.POOL=args.shared_pool
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];motion=json.loads((D/'depth-tilt-support-validation-v1/motion.json').read_text());initial=json.loads((D/'source-fit-v1/fit.json').read_text())['poses'];terminal=json.loads((D/'root-endpoint-input-oct20-v1/terminal-rigid-contact-v8/export.json').read_text())['poses'];poses=motion['samples'][1]['poses'];vertices=[(np.array(b['vertices'])-b['center'])@np.array(q['rotation']).T+q['center']for b,q in zip(base,poses)];terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);s=np.sin(np.deg2rad(35));c=np.cos(np.deg2rad(35));direction=np.array([0,1,c/s]);out=D/args.output_name;assert out.parent==D;out.mkdir(exist_ok=True);assert not (out/'report.json').exists(),'Do not overwrite diagnostic output'
reuse=json.loads(args.reuse_bank_report.read_text())if args.reuse_bank_report else None
render_slots.acquire()
try:
 shapes=[shape(v)for v in vertices];bank=[];limits=[]
 for i in range(10):
  high=min(max(initial[i]['center'][1],terminal[i]['center'][1])+4,initial[i]['center'][1]+1.6)-poses[i]['center'][1];low=max(-32,-float(vertices[i][:,1].min())+.001);grid=np.linspace(low,high,129);clear=np.array([terrain.clearance(vertices[i]+h*direction,base[i]['triangles'])for h in grid])if reuse is None else np.asarray(reuse['bank_intervals'][i]['clearance']);assert reuse is None or np.array_equal(grid,reuse['bank_intervals'][i]['grid']);good=clear>=.01;groups=[];start=None
  for j,value in enumerate(good):
   if value and start is None:start=j
   if start is not None and (not value or j==len(good)-1):
    end=j if value else j-1
    if end>=start:groups.append([float(grid[start]),float(grid[end])])
    start=None
  bank.append({'body':i,'intervals':groups,'grid':grid.tolist(),'clearance':clear.tolist()});limits.append([low,high]);print('bank',i,'intervals',groups,flush=True)
 pairs=[]
 for i in range(10):
  for j in range(i):
   a=shapes[i];b=shapes[j];axes=unique(np.concatenate([a['normals'],b['normals'],np.cross(a['edges'][:,None],b['edges'][None,:]).reshape(-1,3)]));x=a['v']@axes.T;y=b['v']@axes.T;k=axes@direction;L=y.min(0)-x.max(0)-.001;U=y.max(0)-x.min(0)+.001;parallel=abs(k)<1e-10
   if np.any(parallel&((L>0)|(U<0))):continue
   active=~parallel;left=np.minimum(L[active]/k[active],U[active]/k[active]);right=np.maximum(L[active]/k[active],U[active]/k[active]);enter=float(left.max());leave=float(right.min())
   if enter<leave:pairs.append({'i':i,'j':j,'forbidden':[enter,leave]})
 report={'scope':'Private fixed-rotation joint depth feasibility only','bank_intervals':bank,'pair_intervals':pairs,'height_limits':limits,'source_projection_preserved_analytically':True,'candidate':None}
 if any(not row['intervals']for row in bank):report['status']='NO_SAMPLED_BANK_INTERVAL_WITHIN_ORIGINAL_HEIGHT_CAP'
 else:
  # Require the widest verified sampled interval for each body; disclose scope.
  bounds=[max(row['intervals'],key=lambda p:p[1]-p[0])for row in bank];n=20+len(pairs);rows=[];lower=[];upper=[]
  for i in range(10):
   r=np.zeros(n);r[i]=1;r[10+i]=-1;rows.append(r);lower.append(-np.inf);upper.append(0)
   r=np.zeros(n);r[i]=-1;r[10+i]=-1;rows.append(r);lower.append(-np.inf);upper.append(0)
  for z,pair in enumerate(pairs):
   i,j=pair['i'],pair['j'];a,b=pair['forbidden'];M=max(bounds[i][1]-bounds[j][0]-a,b-(bounds[i][0]-bounds[j][1]))+1
   r=np.zeros(n);r[i]=1;r[j]=-1;r[20+z]=-M;rows.append(r);lower.append(-np.inf);upper.append(a)
   r=np.zeros(n);r[i]=1;r[j]=-1;r[20+z]=-M;rows.append(r);lower.append(b-M);upper.append(np.inf)
  result=milp(c=np.r_[np.zeros(10),np.ones(10),np.zeros(len(pairs))],integrality=np.r_[np.zeros(20),np.ones(len(pairs))],bounds=Bounds(np.r_[[a for a,b in bounds],np.zeros(10+len(pairs))],np.r_[[b for a,b in bounds],np.full(10,np.inf),np.ones(len(pairs))]),constraints=LinearConstraint(rows,lower,upper),options={'time_limit':120})
  report['solver_status']=int(result.status);report['solver_message']=result.message;report['selected_bank_intervals']=bounds
  if result.success:
   offsets=result.x[:10];changed=[v+h*direction for v,h in zip(vertices,offsets)];checked=[shape(v)for v in changed];actual_bank=[terrain.clearance(v,base[i]['triangles'])for i,v in enumerate(changed)];actual_pairs=[{'pair':[j,i],'gap':gap(checked[j],checked[i])}for i in range(10)for j in range(i)];report['candidate']={'height_offsets':offsets.tolist(),'poses':[dict(q,center=(np.array(q['center'])+h*direction).tolist())for q,h in zip(poses,offsets)],'bank_clearance':actual_bank,'pair_clearance':actual_pairs};report['status']='EXACT_CONTACT_PASS_REQUIRES_SOURCE_OWNER_AND_TEMPORAL_REVIEW'if min(actual_bank)>=-.001 and min(r['gap']for r in actual_pairs)>=-1e-5 else'EXACT_CONTACT_RECHECK_FAILED'
  else:report['status']='JOINT_DEPTH_INFEASIBLE_IN_SAMPLED_BANK_INTERVALS'
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in ('bank_intervals','pair_intervals','candidate')}))
finally:render_slots.release()

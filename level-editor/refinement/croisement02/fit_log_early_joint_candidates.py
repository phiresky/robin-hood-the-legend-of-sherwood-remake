"""Select coupled early log poses using source coverage and physical compatibility.

Each candidate interpolates from the exact initial pose toward the inherited
first source pose, with source-null bank settling and unchanged height ceilings.
This is a bounded discrete hypothesis search, not force simulation or approval.
"""
from pathlib import Path
import argparse,json,sys,ast
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation,Slerp
from scipy.optimize import milp,Bounds,LinearConstraint
from scipy.sparse import coo_matrix
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1'
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B));import render_slots
from terrain_triangle_clearance import Terrain
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--output-name',default='early-joint-candidates-tick003-v1');p.add_argument('--depth-tilts',default='0');p.add_argument('--native-cap-guidance',action='store_true');args=p.parse_args();assert args.shared_pool.is_dir();render_slots.POOL=args.shared_pool
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];seed=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text());initial=seed['samples'][0]['poses'];target=seed['samples'][1]['poses'];terminal=json.loads((D/'root-endpoint-input-oct20-v1/terminal-rigid-contact-v8/export.json').read_text())['poses'];terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);s=np.sin(np.deg2rad(35));c=np.cos(np.deg2rad(35));direction=np.array([0,1,c/s]);ray=np.array([0,s,c]);P=np.array([[1,0,0],[0,-c,s]]);out=D/args.output_name;assert out.parent==D;out.mkdir(exist_ok=True);assert not(out/'report.json').exists();source=Image.open(D.parent/'state-target-evidence/log-trap/full-motion/003.png').convert('RGBA');alpha=np.array(source)[:,:,3]>0
fg=Image.new('L',(256,237));fg.paste(Image.open(D.parent/'baseline/masks/000030.png'),(-70,90));foreground=np.array(fg)>0

def raster(v):
 im=Image.new('1',(256,237));xy=v@P.T-[390,441];ImageDraw.Draw(im).polygon([tuple(p)for p in xy[ConvexHull(xy).vertices]],fill=1);return np.asarray(im)
prior=np.logical_or.reduce([raster((np.array(b['vertices'])-b['center'])@np.array(q['rotation']).T+q['center'])for b,q in zip(base,target)]);required=alpha&prior
guidance={}
if args.native_cap_guidance:
 observations=json.loads((D/'source-correspondence-diagnosis-v1/native-cap-frame003-trace.json').read_text())['observations'];source_trace={q['id']:q for q in json.loads((D/'source-cap-correspondence-input-oct20-v1/source-trace.json').read_text())['observations']}
 for observation in observations:
  if observation['cap']=='cap-03':continue # Mixed initial visible region does not establish persistent identity.
  i=observation['pending_model_owner_at_initial_point'];b=base[i];q=initial[i];rot=np.array(q['rotation']);center=np.array(q['center']);vertices=(np.array(b['vertices'])-b['center'])@rot.T+center;xy=vertices@P.T-[390,441];uv=np.array(source_trace[observation['cap']]['source_image_xy']);hits=[]
  for ids in b['triangles']:
   matrix=np.vstack([xy[ids].T,np.ones(3)])
   if abs(np.linalg.det(matrix))<1e-8:continue
   weights=np.linalg.solve(matrix,np.r_[uv,1])
   if weights.min()>=-1e-8:hits.append(weights@vertices[ids])
  assert hits,observation['cap'];point=max(hits,key=lambda v:v@ray);guidance[i]={'local_point':rot.T@(point-center),'target':np.array(observation['source_image_xy']),'cap':observation['cap']}
candidates=[];render_slots.acquire()
try:
 for i,b in enumerate(base):
  local=np.array(b['vertices'])-b['center'];interpolate=Slerp([0,1],Rotation.from_matrix([initial[i]['rotation'],target[i]['rotation']]))
  cap=min(max(initial[i]['center'][1],terminal[i]['center'][1])+4,initial[i]['center'][1]+1.6)
  for progress in np.linspace(0,1,5):
   for tilt in [float(value) for value in args.depth_tilts.split(',')]:
    for guided in ([False,True]if i in guidance else [False]):
     center=(1-progress)*np.array(initial[i]['center'])+progress*np.array(target[i]['center']);rot=interpolate([progress]).as_matrix()[0];axis=np.array(b['principal_axes'])[0]@rot.T;tilt_axis=np.cross(ray,axis);tilt_axis/=np.linalg.norm(tilt_axis);rot=Rotation.from_rotvec(tilt_axis*np.deg2rad(tilt)).as_matrix()@rot
     if guided:
      projected=(rot@guidance[i]['local_point']+center)@P.T-[390,441];center=center+P.T@(guidance[i]['target']-projected)
     v=local@rot.T+center;maximum=cap-center[1]
     lowering=min(0.,float(maximum))
     if lowering<0:center=center+lowering*direction;v=v+lowering*direction;maximum=0.
     clearance=terrain.clearance(v,b['triangles']);offset=0.
     if clearance < -1e-4:
      found=None;grid=np.linspace(0,maximum,17)
      for step,h in enumerate(grid[1:],1):
       if terrain.clearance(v+h*direction,b['triangles'])>=.001:found=(grid[step-1],h);break
      if found is None:continue
      lo,hi=found
      for _ in range(15):
       mid=(lo+hi)/2
       if terrain.clearance(v+mid*direction,b['triangles'])>=.001:hi=mid
       else:lo=mid
      offset=float(hi);v=v+offset*direction;center=center+offset*direction;clearance=terrain.clearance(v,b['triangles'])
     candidates.append({'body':i,'progress':float(progress),'depth_tilt_degrees':tilt,'native_cap_guidance':guidance[i]['cap']if guided else None,'pose':{'center':center.tolist(),'rotation':rot.tolist()},'bank_clearance':clearance,'source_null_height_offset':offset+lowering,'vertices':v,'shape':shape(v),'mask':raster(v)})
  print('body',i,'candidates',sum(q['body']==i for q in candidates),flush=True)
 count=len(candidates);bad=[]
 for i,a in enumerate(candidates):
  for j,b in enumerate(candidates[:i]):
   if a['body']==b['body']:continue
   if gap(a['shape'],b['shape']) < -1e-4:bad.append([j,i])
 masks=np.array([q['mask'].ravel()for q in candidates]).T;required_patterns=np.unique(masks[required.ravel()],axis=0);extra_patterns,extra_counts=np.unique(masks[(~alpha&~foreground).ravel()],axis=0,return_counts=True);nonzero=extra_patterns.any(1);extra_patterns=extra_patterns[nonzero];extra_counts=extra_counts[nonzero];n=count+len(extra_patterns);rr=[];cc=[];vv=[];low=[];high=[]
 def constraint(columns,values,lower,upper):
  r=len(low);rr.extend([r]*len(columns));cc.extend(columns);vv.extend(values);low.append(lower);high.append(upper)
 for body in range(10):
  ids=[i for i,q in enumerate(candidates)if q['body']==body];constraint(ids,[1]*len(ids),1,1)
 for a,b in bad:constraint([a,b],[1,1],-np.inf,1)
 for pattern in required_patterns:
  ids=np.flatnonzero(pattern).tolist();constraint(ids,[1]*len(ids),1,np.inf)
 for j,pattern in enumerate(extra_patterns):
  for i in np.flatnonzero(pattern):constraint([int(i),count+j],[1,-1],-np.inf,0)
 matrix=coo_matrix((vv,(rr,cc)),shape=(len(low),n)).tocsc();objective=np.r_[[.01*(1-q['progress'])for q in candidates],extra_counts.astype(float)];result=milp(c=objective,integrality=np.r_[np.ones(count),np.zeros(len(extra_patterns))],bounds=Bounds(np.zeros(n),np.ones(n)),constraints=LinearConstraint(matrix,low,high),options={'time_limit':120});report={'scope':'Private bounded candidate selection, not global feasibility proof','candidate_count':count,'incompatible_pairs':len(bad),'incompatible_candidate_pairs':bad,'required_native_pixels':int(required.sum()),'source_prior_missing':int((alpha&~prior).sum()),'solver_status':int(result.status),'solver_message':result.message,'candidates':[{k:v for k,v in q.items()if k not in ('vertices','shape','mask')}for q in candidates],'selected':None}
 if result.success:
  selected=[q for i,q in enumerate(candidates)if result.x[i]>.5];selected.sort(key=lambda q:q['body']);assert len(selected)==10;union=np.logical_or.reduce([q['mask']for q in selected]);lost=int((required&~union).sum());assert lost==0;report['selected']=[{k:v for k,v in q.items()if k not in ('vertices','shape','mask')}for q in selected];report['native_missing']=int((alpha&~union).sum());report['native_extra_outside_foreground']=int((union&~alpha&~foreground).sum());report['lost_prior_native_pixels']=lost;report['minimum_bank']=min(q['bank_clearance']for q in selected);report['minimum_pair_gap']=min(gap(a['shape'],b['shape'])for i,a in enumerate(selected)for b in selected[:i]);report['status']='CONTACT_AND_UNION_COVERAGE_PASS_REQUIRES_INDIVIDUAL_OWNERSHIP_AND_TEMPORAL_REVIEW'
 else:report['status']='NO_DISCRETE_CANDIDATE_SOLUTION_WITH_REQUIRED_NATIVE_COVERAGE'
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in ('candidates','selected','incompatible_candidate_pairs')}))
finally:render_slots.release()

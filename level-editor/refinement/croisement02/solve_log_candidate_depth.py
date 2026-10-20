"""Joint rigid pose selection and source-null depth, retaining native coverage.

Pose candidates are private hypotheses. Sampled bank intervals are conservative
search bounds, not proof; selected actual triangles and convex contacts are
independently checked before even a local-pose qualification can be reported.
"""
from pathlib import Path
import argparse,json,sys,ast
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.optimize import milp,Bounds,LinearConstraint
from scipy.sparse import coo_matrix
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--input',default='early-joint-candidates-tick003-v4');p.add_argument('--output',default='coupled-pose-depth-tick003-v1');args=p.parse_args();sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B));import render_slots
from terrain_triangle_clearance import Terrain
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];seed=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text());initial=seed['samples'][0]['poses'];target=seed['samples'][1]['poses'];terminal=json.loads((D/'root-endpoint-input-oct20-v1/terminal-rigid-contact-v8/export.json').read_text())['poses'];inputs=json.loads((D/args.input/'report.json').read_text())['candidates'];terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);s,c=np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35));direction=np.array([0,1,c/s]);P=np.array([[1,0,0],[0,-c,s]]);out=D/args.output;out.mkdir(exist_ok=True);assert not(out/'report.json').exists()
def raster(vertices):
 xy=vertices@P.T-[390,441];im=Image.new('1',(256,237));ImageDraw.Draw(im).polygon([tuple(q)for q in xy[ConvexHull(xy).vertices]],fill=1);return np.array(im)
def verts(body,pose):return(np.array(base[body]['vertices'])-base[body]['center'])@np.array(pose['rotation']).T+pose['center']
alpha=np.array(Image.open(D.parent/'state-target-evidence/log-trap/full-motion/003.png'))[:,:,3]>0;prior=np.logical_or.reduce([raster(verts(i,q))for i,q in enumerate(target)]);required=alpha&prior
render_slots.acquire(directory=args.shared_pool)
try:
 candidates=[]
 for index,q in enumerate(inputs):
  i=q['body'];v=verts(i,q['pose']);y=q['pose']['center'][1];high=min(max(initial[i]['center'][1],terminal[i]['center'][1])+4,initial[i]['center'][1]+1.6)-y;low=max(-32,-float(v[:,1].min())+.001);grid=np.unique(np.r_[np.linspace(low,high,17),0]);grid=grid[(grid>=low)&(grid<=high)];clear=np.array([terrain.clearance(v+h*direction,base[i]['triangles'])for h in grid]);good=clear>=-1e-5;groups=[];start=None
  for j,value in enumerate(good):
   if value and start is None:start=j
   if start is not None and(not value or j==len(good)-1):
    end=j if value else j-1;groups.append([float(grid[start]+y),float(grid[end]+y)]);start=None
  if groups:
   bounds=max(groups,key=lambda ab:ab[1]-ab[0]);candidates.append({'input_index':index,'body':i,'pose':q['pose'],'height_bounds':bounds,'bank_grid':grid.tolist(),'bank_clearance':clear.tolist(),'v':v,'shape':shape(v),'mask':raster(v)})
  if index%10==0:print('bank candidates',index+1,'/',len(inputs),flush=True)
 count=len(candidates);assert all(any(q['body']==i for q in candidates)for i in range(10));height_bounds=[[min(q['height_bounds'][0]for q in candidates if q['body']==i),max(q['height_bounds'][1]for q in candidates if q['body']==i)]for i in range(10)];pairs=[]
 for ia,a in enumerate(candidates):
  for ib,b in enumerate(candidates[:ia]):
   if a['body']==b['body']:continue
   A,Bs=a['shape'],b['shape'];axes=unique(np.concatenate([A['normals'],Bs['normals'],np.cross(A['edges'][:,None],Bs['edges'][None,:]).reshape(-1,3)]));x=A['v']@axes.T;yy=Bs['v']@axes.T;k=axes@direction;L=yy.min(0)-x.max(0)-.001;U=yy.max(0)-x.min(0)+.001;parallel=abs(k)<1e-10
   if np.any(parallel&((L>0)|(U<0))):continue
   active=~parallel;left=np.minimum(L[active]/k[active],U[active]/k[active]);right=np.maximum(L[active]/k[active],U[active]/k[active]);shift=a['pose']['center'][1]-b['pose']['center'][1];enter=float(left.max()+shift);leave=float(right.min()+shift);low=a['height_bounds'][0]-b['height_bounds'][1];high=a['height_bounds'][1]-b['height_bounds'][0]
   if enter<leave and high>enter and low<leave:pairs.append({'a':ia,'b':ib,'forbidden':[enter,leave],'incompatible':low>enter and high<leave})
  if ia%20==0:print('pair rows',ia+1,'/',count,flush=True)
 # Binary candidates, ten world heights, ten absolute-height costs, separation branches.
 branch_count=sum(not q['incompatible']for q in pairs);n=count+20+branch_count;rr=[];cc=[];vv=[];lo=[];hi=[]
 def row(ids,values,l,h):
  rr.extend([len(lo)]*len(ids));cc.extend(ids);vv.extend(values);lo.append(l);hi.append(h)
 for i in range(10):
  ids=[j for j,q in enumerate(candidates)if q['body']==i];row(ids,[1]*len(ids),1,1);row([count+i,count+10+i],[1,-1],-np.inf,target[i]['center'][1]);row([count+i,count+10+i],[-1,-1],-np.inf,-target[i]['center'][1])
 for j,q in enumerate(candidates):
  i=q['body'];a,b=q['height_bounds'];low,high=height_bounds[i];row([count+i,j],[1,-(a-low)],low,np.inf);row([count+i,j],[1,high-b],-np.inf,high)
 branch=0
 for pair in pairs:
  a,b=pair['a'],pair['b'];i,j=candidates[a]['body'],candidates[b]['body']
  if pair['incompatible']:row([a,b],[1,1],-np.inf,1);continue
  enter,leave=pair['forbidden'];low=height_bounds[i][0]-height_bounds[j][1];high=height_bounds[i][1]-height_bounds[j][0];M=max(high-enter,leave-low,0)+1;z=count+20+branch;branch+=1
  # Both selected: H_i-H_j <= enter OR >= leave.
  row([count+i,count+j,z,a,b],[1,-1,-M,M,M],-np.inf,enter+2*M)
  row([count+i,count+j,z,a,b],[1,-1,-M,-M,-M],leave-3*M,np.inf)
 patterns=np.unique(np.array([q['mask'][required]for q in candidates]).T,axis=0)
 for pattern in patterns:
  ids=np.flatnonzero(pattern).tolist();row(ids,[1]*len(ids),1,np.inf)
 lower=np.r_[np.zeros(count),[v[0]for v in height_bounds],np.zeros(10+branch_count)];upper=np.r_[np.ones(count),[v[1]for v in height_bounds],np.full(10,np.inf),np.ones(branch_count)];objective=np.r_[np.zeros(count+10),np.ones(10),np.zeros(branch_count)];print('MILP',n,'variables',len(lo),'rows',flush=True);result=milp(c=objective,integrality=np.r_[np.ones(count),np.zeros(20),np.ones(branch_count)],bounds=Bounds(lower,upper),constraints=LinearConstraint(coo_matrix((vv,(rr,cc)),shape=(len(lo),n)).tocsc(),lo,hi),options={'time_limit':300})
 report={'status':'COUPLED_POSE_DEPTH_NO_QUALIFIED_RESULT','scope':'Private first-released-pose hypothesis; full temporal/source ownership review still required','input':args.input,'candidate_count':count,'pair_count':len(pairs),'branch_count':branch_count,'solver_status':int(result.status),'solver_message':result.message,'candidate':None,'candidates':[{k:v for k,v in q.items()if k not in('v','shape','mask')}for q in candidates]}
 if result.x is not None:
  selected=[q for j,q in enumerate(candidates)if result.x[j]>.5];selected.sort(key=lambda q:q['body']);assert len(selected)==10;poses=[];world=[]
  for q in selected:
   i=q['body'];offset=result.x[count+i]-q['pose']['center'][1];poses.append(dict(q['pose'],center=(np.array(q['pose']['center'])+offset*direction).tolist()));world.append(q['v']+offset*direction)
  bank=[terrain.clearance(v,base[i]['triangles'])for i,v in enumerate(world)];shapes=[shape(v)for v in world];contacts=[{'pair':[j,i],'gap':gap(shapes[i],shapes[j])}for i in range(10)for j in range(i)];union=np.logical_or.reduce([raster(v)for v in world]);missing=int((required&~union).sum());report['candidate']={'poses':poses,'input_indices':[q['input_index']for q in selected],'bank_clearance':bank,'pair_clearance':contacts,'lost_prior_native_pixels':missing,'native_missing':int((alpha&~union).sum())};report['status']='LOCAL_CONTACT_AND_SOURCE_COVERAGE_PASS_REQUIRES_FULL_MOTION_REVIEW'if min(bank)>=-1e-4 and min(q['gap']for q in contacts)>=-1e-4 and missing==0 else'ACTUAL_CONTACT_OR_SOURCE_RECHECK_FAILED'
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in('candidate','candidates')}))
finally:render_slots.release()

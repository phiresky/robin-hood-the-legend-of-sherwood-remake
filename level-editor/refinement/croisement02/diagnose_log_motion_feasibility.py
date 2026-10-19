"""Diagnose infeasible linearized log contact constraints without relaxing a candidate.

This reports an unconstrained-radius feasibility test, minimum summed inequality
slack, and leave-one-constraint-family-out diagnostics. Relaxed results are never
exported as motion. Invoke with the shared render pool configured.
"""
from pathlib import Path
import sys,json
D=Path(__file__).resolve().parents[3]/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path.insert(0,str(D.parents[4]/'level-editor/refinement'));sys.path.insert(0,str(B))
import render_slots
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import minimize,LinearConstraint,linprog
from terrain_triangle_clearance import Terrain
O=D/'source-motion-full-contact-v8-feasibility-diagnosis';O.mkdir(exist_ok=True);base=json.loads((B/'baseline/log-applied-geometry.json').read_text());terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);motion=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text());initial_clearance=json.loads((D/'source-fit-v1/saved-contact-report.json').read_text())['bank_clearances'];terminal=json.loads((D/'terminal-rigid-contact-v8/fit.json').read_text());projection=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]]);H=30*projection.T@projection+.1*np.eye(3)
def shape(vertices):
 v=np.unique(np.asarray(vertices),axis=0);h=ConvexHull(v);tris=v[h.simplices];edges=np.concatenate([tris[:,1]-tris[:,0],tris[:,2]-tris[:,1],tris[:,0]-tris[:,2]]);edges/=np.linalg.norm(edges,axis=1)[:,None];return {'v':v,'normals':h.equations[:,:3],'edges':edges}
def sep(a,b):
 crossed=np.cross(a['edges'][:,None,:],b['edges'][None,:,:]).reshape(-1,3);n=np.linalg.norm(crossed,axis=1);crossed=crossed[n>1e-10]/n[n>1e-10,None];axes=np.concatenate([a['normals'],b['normals'],crossed]);x=a['v']@axes.T;y=b['v']@axes.T;gap=np.maximum(x.min(0)-y.max(0),y.min(0)-x.max(0));index=np.argmax(gap);normal=axes[index];normal=normal if (b['v'].mean(0)-a['v'].mean(0))@normal>=0 else-normal;return float(gap[index]),normal
initial_poses=json.loads((D/'source-fit-v1/fit.json').read_text())['poses'];frames=[];previous=np.zeros((10,3));previous_heights=np.array([p['center'][1]for p in initial_poses]);previous_tick=0
render_slots.acquire()
for sample in motion['samples']:
 if False:continue
 original_vertices=[(np.array(b['vertices'])-b['center'])@np.array(p['rotation']).T+p['center']for b,p in zip(base['bodies'],sample['poses'])];offsets=np.zeros((10,3));history=[]
 if sample['tick']not in[0,87]:
  for iteration in range(40):
   current=[shape(v+offsets[i])for i,v in enumerate(original_vertices)];A=[];lower=[]
   for i in range(10):
    for j in range(i):
     gap,n=sep(current[j],current[i]);row=np.zeros((10,3));row[i]=n;row[j]=-n;A.append(row.ravel());lower.append(-gap+float(n@(offsets[i]-offsets[j]))+1e-4)
   for i,body in enumerate(base['bodies']):
    v=original_vertices[i]+offsets[i];c=terrain.clearance(v,body['triangles']);g=np.array([(terrain.clearance(v+np.eye(3)[axis]*.01,body['triangles'])-c)/.01 for axis in range(3)]);row=np.zeros((10,3));row[i]=g;A.append(row.ravel());lower.append(-c+float(g@offsets[i])+.001);up=np.zeros((10,3));up[i,1]=1;maximum=min(max(initial_poses[i]['center'][1],terminal['poses'][i]['center'][1])+4,previous_heights[i]+8*(sample["tick"]-previous_tick)/15);A.append(-up.ravel());lower.append(sample['poses'][i]['center'][1]-maximum)
   objective=lambda x:float(np.einsum('bi,ij,bj->',x.reshape(10,3),H,x.reshape(10,3))+.05*np.square(x.reshape(10,3)-previous).sum())
   gradient=lambda x:(2*x.reshape(10,3)@H+.1*(x.reshape(10,3)-previous)).ravel()
   matrix=np.array(A);minimum=np.array(lower);feasible=None
   for radius in (2,4,8,16,32,64):
    bounds=[(float(v-radius),float(v+radius))for v in offsets.ravel()]
    feasibility=linprog(np.zeros(30),A_ub=-matrix,b_ub=-minimum,bounds=bounds,method='highs')
    if feasibility.success:
     feasible=feasibility.x;break
   if feasible is None:
    unbounded=linprog(np.zeros(30),A_ub=-matrix,b_ub=-minimum,bounds=[(None,None)]*30,method='highs')
    relaxed=linprog(np.r_[np.zeros(30),np.ones(len(minimum))],A_ub=np.column_stack((-matrix,-np.eye(len(minimum)))),b_ub=-minimum,bounds=[(None,None)]*30+[(0,None)]*len(minimum),method='highs')
    labels=[{'kind':'body_pair','pair':[j,i]}for i in range(10)for j in range(i)]+[{'kind':kind,'body':i}for i in range(10)for kind in ['bank','height']]
    report={'tick':sample['tick'],'iteration':iteration,'unbounded_success':bool(unbounded.success),'unbounded_message':unbounded.message,'relaxed_success':bool(relaxed.success),'constraint_labels':labels,'matrix':matrix.tolist(),'minimum':minimum.tolist()}
    if relaxed.success:
     report['relaxed_offsets']=relaxed.x[:30].reshape(10,3).tolist();report['relaxed_slacks']=[dict(labels[i],slack=float(v))for i,v in enumerate(relaxed.x[30:])if v>1e-6]
    subsets={}
    for omit in ['height','bank','body_pair']:
     keep=[i for i,r in enumerate(labels)if r['kind']!=omit];test=linprog(np.zeros(30),A_ub=-matrix[keep],b_ub=-minimum[keep],bounds=[(None,None)]*30,method='highs');subsets[omit]={'success':bool(test.success),'message':test.message}
    report['omit_constraint_kind']=subsets
    (O/'infeasible.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in ['matrix','minimum','constraint_labels','relaxed_offsets']}),flush=True)
    render_slots.release();sys.exit(0)
   result=minimize(objective,feasible,jac=gradient,method='SLSQP',constraints=[LinearConstraint(matrix,minimum,np.inf)],bounds=bounds,options={'maxiter':300,'ftol':1e-9});offsets=result.x.reshape(10,3);current=[shape(v+offsets[i])for i,v in enumerate(original_vertices)];pairs=[{'pair':[j,i],'gap':sep(current[j],current[i])[0]}for i in range(10)for j in range(i)];bank=[terrain.clearance(v+offsets[i],base['bodies'][i]['triangles'])for i,v in enumerate(original_vertices)];history.append({'iteration':iteration,'solver_success':bool(result.success),'min_pair':min(r['gap']for r in pairs),'minimum_bank':min(bank),'max_projection_shift':float(np.linalg.norm(offsets@projection.T,axis=1).max()),'bank_clearances':bank,'pair_clearances':pairs,'height_limit_violation':max(float(sample['poses'][i]['center'][1]+offsets[i,1]-min(max(initial_poses[i]['center'][1],terminal['poses'][i]['center'][1])+4,previous_heights[i]+8*(sample['tick']-previous_tick)/15))for i in range(10))});print(sample['tick'],history[-1],flush=True)
   if min(r['gap']for r in pairs)> -1e-5 and min(bank)>-.001:break
   if len(history)>3 and abs(history[-1]['min_pair']-history[-4]['min_pair'])<1e-8 and abs(history[-1]['minimum_bank']-history[-4]['minimum_bank'])<1e-8:break
 previous_tick=sample["tick"];previous=offsets.copy();previous_heights=np.array([p['center'][1]for p in sample['poses']])+offsets[:,1];poses=[dict(p,center=(np.array(p['center'])+offsets[i]).tolist(),contact_offset=offsets[i].tolist())for i,p in enumerate(sample['poses'])];frames.append({'tick':sample['tick'],'poses':poses,'history':history});(O/'motion.json').write_text(json.dumps({'status':'PRIVATE_CONTACT_CONSTRAINED_MOTION_HYPOTHESIS','tick_rate':25,'samples':frames,'limits':['Inferred depth, rolling turns and collision-free poses are not recovered force dynamics.','Height limited to max(initial, terminal) body height plus4units and previous sampled height plus8units per15ticks (source-fit kinematic bound, not recovered forces); bank-relative clearance may grow when a log passes off the bank.','Source projection changes must be inspected; source alpha and RGB were not edited.','Between-phase interpolation, neighbors and native clocks remain unqualified.']},indent=2)+'\n')

render_slots.release()

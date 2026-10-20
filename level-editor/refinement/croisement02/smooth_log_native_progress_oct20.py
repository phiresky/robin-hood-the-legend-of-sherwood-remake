"""Bound per-piece native progress without altering original solids or endpoints."""
from pathlib import Path
import json
import numpy as np
from scipy.optimize import minimize,LinearConstraint
from scipy.spatial.transform import Rotation
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/'eighteen-native-progress-oct20-v2';O.mkdir(exist_ok=False);m=json.loads((D/'eighteen-native-progress-oct20-v1/motion.json').read_text());ticks=np.arange(0,88,3);old=np.array([r['progress']for r in m['proxy_source_rows']]);A=np.diff(np.eye(30),axis=0);fixed=np.zeros((2,30));fixed[0,0]=1;fixed[1,-1]=1;out=[]
for i in range(18):
 target=old[:,i];r=minimize(lambda x:float(np.sum((x-target)**2)),np.linspace(0,100,30),jac=lambda x:2*(x-target),method='SLSQP',constraints=[LinearConstraint(A,0,5),LinearConstraint(fixed,[0,100],[0,100])],options={'ftol':1e-8,'maxiter':200});assert r.success,r.message;out.append(r.x)
progress=np.array(out).T;original=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());starts=np.array([np.array(v).mean(0)for v in original['custom_vertices']]);end=json.loads((D/'eighteen-terminal-ray-supported-oct20-v2/fit.json').read_text());ends=np.array([p['center']for p in end['poses']]);rotvec=np.array([Rotation.from_matrix(p['rotation']).as_rotvec()for p in end['poses']]);samples=[]
for t in range(88):
 poses=[]
 for i in range(18):
  f=float(np.interp(t,ticks,progress[:,i]))/100;rot=Rotation.from_rotvec(rotvec[i]*f).as_matrix();c=starts[i]*(1-f)+ends[i]*f;poses.append({'piece':i,'center':c.tolist(),'rotation':rot.tolist(),'source_center':starts[i].tolist(),'progress':f})
 samples.append({'tick':t,'poses':poses})
m.pop('proxy_source_rows');m['samples']=samples;m['status']='PRIVATE_SPEED_BOUNDED_PROGRESS_REQUIRES_CONTACT_AND_SOURCE_AUDITS';m['speed_bound']={'max_progress_per_three_ticks':.05,'observed':float(np.diff(progress,axis=0).max())/100};(O/'motion.json').write_text(json.dumps(m,indent=2)+'\n')

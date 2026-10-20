"""Private joint source-axis/support diagnostic; never a publication recipe."""
from pathlib import Path
import argparse, json, sys, hashlib
import numpy as np
from scipy.optimize import least_squares
R=Path(__file__).resolve().parents[3]
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--output',default='source-independent-upper-axes-v1');p.add_argument('--relax-supports',action='store_true');a=p.parse_args()
out=D/a.output;out.mkdir(exist_ok=True);assert not (out/'diagnostic.json').exists()
sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
base=D/'source-sized-short-support-v3/fit.json';f=json.loads(base.read_text())
S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));view=np.array([0,S,C]);P=np.array([[1,0,0],[0,-C,S]])
centers=np.array(f['centers']);lengths=np.array(f['lengths']);axes=np.tile(f['axis'],(len(centers),1));radius=f['radius'];pairs=[q['pair']for q in f['support_pairs']]
# Each observed upper log has independent source-ray depth and axial direction.
observed=[(10,[610,517],19.14814),(12,[604,507],21.80141),(14,[610,497],24.62356)]
base_ends=centers+axes*lengths[:,None]/2
if a.relax_supports:
 common_angle=float(np.rad2deg(np.arctan2(*(P@axes[0])[::-1])))
 for i in [5,6,7,8,9,11,13]:
  xy={6:[617,538],11:[623,514]}.get(i,(base_ends[i]@P.T).tolist())
  observed.append((i,xy,common_angle))
x0=[]
for i,xy,deg in observed:x0.extend([base_ends[i]@view,axes[i]@view,0.,0.])
x0=np.array(x0)
def geometry(x):
 cc=centers.copy();aa=axes.copy()
 for j,(i,xy,deg) in enumerate(observed):
  depth,k,dx,dy=x[4*j:4*j+4];t=np.deg2rad(deg);u=np.array([np.cos(t),np.sin(t)])
  aa[i]=P.T@(u*np.sqrt(1-k*k))+view*k
  cc[i]=P.T@(np.array(xy)+[dx,dy])+view*depth-aa[i]*lengths[i]/2
 return cc,aa
# Exact finite segment distance, conservative capsule proxy. Saved cylinder SAT
# and actual first-hit rays are still required before any ready candidate.
def distance(ca,ua,la,cb,ub,lb):
 w=ca-cb;b=ua@ub;d=ua@w;e=ub@w;den=1-b*b
 t=(b*e-d)/den if den>1e-10 else 0.;t=np.clip(t,-la/2,la/2)
 s=np.clip(e+b*t,-lb/2,lb/2);t=np.clip(b*s-d,-la/2,la/2)
 return np.linalg.norm(w+t*ua-s*ub),float(t),float(s)
changed={i for i,_,_ in observed};check=[(i,j)for i in range(len(centers))for j in range(i)if i in changed or j in changed]
support=[(i,j)for i,j in pairs if i in changed or j in changed]
def residual(x,full=False):
 cc,aa=geometry(x);gaps={};details=[]
 for i,j in check:
  dist,t,s=distance(cc[i],aa[i],lengths[i],cc[j],aa[j],lengths[j]);gaps[tuple(sorted((i,j)))]=dist-2*radius;details.append(dict(pair=[i,j],capsule_gap=float(dist-2*radius),closest_axis_positions=[t,s]))
 rr=[max(0,-g)*30 for g in gaps.values()]
 rr += [gaps[tuple(sorted((i,j)))]*15 for i,j in support]
 for j,(i,xy,deg) in enumerate(observed):
  depth,k,dx,dy=x[4*j:4*j+4];rr.extend([dx*.4,dy*.4,(depth-x0[4*j])*.005,(k-x0[4*j+1])*.1])
  # Reject any changed cylinder penetrating the flat supporting bank.
  bottom=cc[i,1]-abs(aa[i,1])*lengths[i]/2-radius*np.sqrt(1-aa[i,1]**2)
  rr.append(min(0,bottom-f['ground_height'])*30)
 return (cc,aa,details) if full else rr
lo=[];hi=[]
for j,(i,xy,deg) in enumerate(observed):
 allowance=2 if i in [6,10,11,12,14] else 5
 lo.extend([x0[j*4]-35,.2,-allowance,-allowance]);hi.extend([x0[j*4]+35,.85,allowance,allowance])
render_slots.acquire(directory=a.shared_pool)
try:
 runs=[]
 for seed in [x0, np.array([v if k%4!=1 else .6 for k,v in enumerate(x0)])]:
  r=least_squares(residual,seed,bounds=(lo,hi),max_nfev=600,ftol=1e-9,xtol=1e-9,gtol=1e-8);runs.append(r)
 r=min(runs,key=lambda r:np.square(r.fun).sum());cc,aa,details=residual(r.x,True)
 report=dict(status='PRIVATE_CAPSULE_SUPPORT_DIAGNOSTIC_NOT_APPROVABLE',parent_fit_sha256=hashlib.sha256(base.read_bytes()).hexdigest(),objective=float(np.square(r.fun).sum()),parameters=r.x.tolist(),centers=cc.tolist(),axes=aa.tolist(),lengths=lengths.tolist(),radius=radius,changed_bodies=sorted(changed),support_pairs=support,pair_gaps=details,source_constraints=observed,limits=['Finite axis distance uses rounded capsule ends; saved flat cylinder support and all first-hit ownership remain unverified.','This diagnoses whether source-guided upper axes admit support; it does not establish a complete pile or log count.','No textures, motion or approval.'])
 (out/'diagnostic.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'objective':report['objective'],'parameters':report['parameters'],'minimum_capsule_gap':min(q['capsule_gap']for q in details),'support_gaps':[q for q in details if tuple(sorted(q['pair'])) in {tuple(sorted(s))for s in support}]},indent=2))
finally:render_slots.release()

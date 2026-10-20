"""Private joint source-axis/support diagnostic; never a publication recipe."""
from pathlib import Path
import argparse, json, sys, hashlib
import numpy as np
from scipy.optimize import least_squares, minimize
R=Path(__file__).resolve().parents[3]
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--output',default='source-independent-upper-axes-v1');p.add_argument('--relax-supports',action='store_true');p.add_argument('--source-rays',action='store_true');p.add_argument('--seed-diagnostic');p.add_argument('--source-length-a',type=float);p.add_argument('--contact-planes',action='store_true');a=p.parse_args()
out=D/a.output;out.mkdir(exist_ok=True);assert not (out/'diagnostic.json').exists()
sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
base=D/'source-sized-short-support-v3/fit.json';f=json.loads(base.read_text())
S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));view=np.array([0,S,C]);P=np.array([[1,0,0],[0,-C,S]])
centers=np.array(f['centers']);lengths=np.array(f['lengths']);axes=np.tile(f['axis'],(len(centers),1));radius=f['radius'];pairs=[q['pair']for q in f['support_pairs']]
# Each observed upper log has independent source-ray depth and axial direction.
observed=[(10,[610,517],19.14814),(12,[604,507],21.80141),(14,[610,497],24.62356)]
base_ends=centers+axes*lengths[:,None]/2
if a.source_length_a:
 # Preserve observed near end while extending to source-supported far shaft.
 lengths[14]=a.source_length_a
 centers[14]=base_ends[14]-axes[14]*lengths[14]/2
if a.relax_supports:
 common_angle=float(np.rad2deg(np.arctan2(*(P@axes[0])[::-1])))
 for i in [5,6,7,8,9,11,13]:
  xy={6:[617,538],11:[623,514]}.get(i,(base_ends[i]@P.T).tolist())
  observed.append((i,xy,common_angle))
x0=[]
for i,xy,deg in observed:x0.extend([base_ends[i]@view,axes[i]@view,0.,0.])
x0=np.array(x0)
if a.seed_diagnostic:x0=np.array(json.loads((D/a.seed_diagnostic).read_text())['parameters'])
cap_targets=[('A',14,[610,497]),('B',12,[604,507]),('D',10,[610,517]),('E',11,[623,514]),('F',4,[629,526]),('I',6,[617,538]),('J',1,[597,546]),('K',0,[590,556])]
ray_points=[xy for name,i,xy in cap_targets];shaft_ranges=[]
for q in json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text())['observations']:
 if q['confidence']!='high':continue
 lookup={name:i for name,i,xy in cap_targets}
 if q['associated_cap']not in lookup:continue
 e=np.array(q['map_coordinates']['axis_visible']);d=e[1]-e[0];n=np.array([-d[1],d[0]])/np.linalg.norm(d);start=len(ray_points)
 ray_points.extend([e[0]+t*d+n*off for t in np.linspace(0,1,9)for off in [-q['uncertainty_px'],0,q['uncertainty_px']]])
 shaft_ranges.append((lookup[q['associated_cap']],start,len(ray_points)))
ray_origins=np.array(ray_points)@P
def geometry(x):
 cc=centers.copy();aa=axes.copy()
 for j,(i,xy,deg) in enumerate(observed):
  depth,k,dx,dy=x[4*j:4*j+4]
  if a.contact_planes and i in [6,10,11,12,14]:
   norm=np.hypot(dx,dy)
   if norm>2:dx,dy=dx*2/norm,dy*2/norm
  t=np.deg2rad(deg);u=np.array([np.cos(t),np.sin(t)])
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
def source_residual(cc,aa):
 depths=np.full((len(ray_origins),len(cc)),-1000.);cap_depths=depths.copy()
 for i,(c,u,length)in enumerate(zip(cc,aa,lengths)):
  rel=ray_origins-c;oa=rel@u;va=view@u;perp=rel-oa[:,None]*u;vp=view-va*u;qa=vp@vp;qb=2*(perp@vp);disc=qb*qb-4*qa*(np.square(perp).sum(1)-radius*radius)
  for sign in [-1,1]:
   t=(-qb+sign*np.sqrt(np.maximum(disc,0)))/(2*qa);valid=(disc>=0)&(abs(oa+t*va)<=length/2);depths[:,i]=np.maximum(depths[:,i],np.where(valid,t,-1000.))
   t=(sign*length/2-oa)/va;rad=perp+t[:,None]*vp;valid=np.square(rad).sum(1)<=radius*radius;td=np.where(valid,t,-1000.);depths[:,i]=np.maximum(depths[:,i],td);cap_depths[:,i]=np.maximum(cap_depths[:,i],td)
 rr=[]
 for row,(name,i,xy)in enumerate(cap_targets):
  other=np.max(np.delete(depths[row],i));rr.append(max(0,other+.02-cap_depths[row,i])*3)
  error=np.linalg.norm((cc[i]+aa[i]*lengths[i]/2)@P.T-xy);rr.append(max(0,error-2)*15)
 for i,start,stop in shaft_ranges:
  other=np.max(np.delete(depths[start:stop],i,axis=1),axis=1);margin=np.maximum(0,other+.02-depths[start:stop,i]);rr.extend(margin.reshape(-1,3).min(1)*3)
 return rr
planes={}
def plane_gap(ca,ua,la,cb,ub,lb,n):
 return (ca-cb)@n-la/2*abs(ua@n)-lb/2*abs(ub@n)-radius*(np.sqrt(max(0,1-(ua@n)**2))+np.sqrt(max(0,1-(ub@n)**2)))
def update_planes(x):
 cc,aa=geometry(x)
 for i,j in check:
  dist,t,ss=distance(cc[i],aa[i],lengths[i],cc[j],aa[j],lengths[j]);n=cc[i]+aa[i]*t-cc[j]-aa[j]*ss;n/=np.linalg.norm(n)
  def objective(v):
   v=v/np.linalg.norm(v);return -plane_gap(cc[i],aa[i],lengths[i],cc[j],aa[j],lengths[j],v)
  result=minimize(objective,n,method='Powell',options={'maxiter':60,'xtol':1e-8,'ftol':1e-10});v=result.x/np.linalg.norm(result.x);planes[(i,j)]=v
def residual(x,full=False):
 cc,aa=geometry(x);gaps={};details=[]
 for i,j in check:
  dist,t,s=distance(cc[i],aa[i],lengths[i],cc[j],aa[j],lengths[j]);g=plane_gap(cc[i],aa[i],lengths[i],cc[j],aa[j],lengths[j],planes[(i,j)])if a.contact_planes else dist-2*radius;gaps[tuple(sorted((i,j)))]=g;details.append(dict(pair=[i,j],capsule_gap=float(dist-2*radius),contact_plane_gap=float(g),closest_axis_positions=[t,s]))
 rr=[max(0,-g)*30 for g in gaps.values()]
 rr += [gaps[tuple(sorted((i,j)))]*15 for i,j in support]
 for j,(i,xy,deg) in enumerate(observed):
  depth,k,dx,dy=x[4*j:4*j+4];rr.extend([dx*.4,dy*.4,(depth-x0[4*j])*.005,(k-x0[4*j+1])*.1])
  # Reject any changed cylinder penetrating the flat supporting bank.
  bottom=cc[i,1]-abs(aa[i,1])*lengths[i]/2-radius*np.sqrt(1-aa[i,1]**2)
  rr.append(min(0,bottom-f['ground_height'])*30)
 if a.source_rays:rr.extend(source_residual(cc,aa))
 return (cc,aa,details) if full else rr
lo=[];hi=[]
for j,(i,xy,deg) in enumerate(observed):
 allowance=2 if i in [6,10,11,12,14] else 5
 lo.extend([x0[j*4]-35,.2,-allowance,-allowance]);hi.extend([x0[j*4]+35,.85,allowance,allowance])
render_slots.acquire(directory=a.shared_pool)
try:
 runs=[]
 if a.contact_planes:
  seed=x0
  for step in range(6):
   update_planes(seed);r=least_squares(residual,seed,bounds=(lo,hi),max_nfev=800,x_scale=np.tile([10,.1,1,1],len(observed)),diff_step=1e-6,ftol=1e-10,xtol=1e-10,gtol=1e-8);seed=r.x;print('Contact plane pass',step,float(np.square(r.fun).sum()),r.message,'evaluations',r.nfev,'optimality',r.optimality,flush=True)
  update_planes(seed)
 else:
  for seed in [x0, np.array([v if k%4!=1 else .6 for k,v in enumerate(x0)])]:
   r=least_squares(residual,seed,bounds=(lo,hi),max_nfev=600,ftol=1e-9,xtol=1e-9,gtol=1e-8);runs.append(r)
  r=min(runs,key=lambda r:np.square(r.fun).sum())
 cc,aa,details=residual(r.x,True)
 report=dict(status='PRIVATE_CAPSULE_SUPPORT_DIAGNOSTIC_NOT_APPROVABLE',parent_fit_sha256=hashlib.sha256(base.read_bytes()).hexdigest(),objective=float(np.square(r.fun).sum()),parameters=r.x.tolist(),centers=cc.tolist(),axes=aa.tolist(),lengths=lengths.tolist(),radius=radius,changed_bodies=sorted(changed),support_pairs=support,pair_gaps=details,source_constraints=observed,limits=['Finite axis distance uses rounded capsule ends; saved flat cylinder support and all first-hit ownership remain unverified.','This diagnoses whether source-guided upper axes admit support; it does not establish a complete pile or log count.','No textures, motion or approval.'])
 (out/'diagnostic.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'objective':report['objective'],'parameters':report['parameters'],'minimum_capsule_gap':min(q['capsule_gap']for q in details),'support_gaps':[q for q in details if tuple(sorted(q['pair'])) in {tuple(sorted(s))for s in support}]},indent=2))
finally:render_slots.release()

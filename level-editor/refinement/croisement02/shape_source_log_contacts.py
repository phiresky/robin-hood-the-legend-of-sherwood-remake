"""Private minimal bark-envelope shaping with exact convex support contacts."""
from pathlib import Path
import argparse,json,sys,ast,hashlib
import numpy as np
from scipy.spatial import ConvexHull,HalfspaceIntersection
from scipy.optimize import minimize,LinearConstraint,linprog
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);p.add_argument('--shared-pool',required=True);a=p.parse_args();source=D/a.candidate/'diagnostic.json';f=json.loads(source.read_text());out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'fit.json').exists();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
base=json.loads((D/'source-sized-short-support-v3/fit.json').read_text());vertices=[];theta=np.arange(48)*2*np.pi/48;contacts=[];supports={i:[]for i in range(len(f['centers']))}
for j,i in f['support_pairs']:supports[i].append(j)
for i,(c,u,length)in enumerate(zip(f['centers'],f['axes'],f['lengths'])):
 c=np.array(c);u=np.array(u);v=np.cross(u,[0,1,0]);v/=np.linalg.norm(v);w=np.cross(u,v);ring=f.get('radii',[f['radius']]*len(f['centers']))[i]*(np.cos(theta)[:,None]*v+np.sin(theta)[:,None]*w);vertices.append(np.concatenate([c-u*length/2+ring,c+u*length/2+ring]))
original=[v.copy()for v in vertices]
def separating_plane(aa,bb):
 nn=unique(np.concatenate([aa['normals'],bb['normals'],np.cross(aa['edges'][:,None],bb['edges'][None,:]).reshape(-1,3)]));pa=aa['v']@nn.T;pb=bb['v']@nn.T;forward=pa.min(0)-pb.max(0);reverse=pb.min(0)-pa.max(0)
 if forward.max()>=reverse.max():n=nn[forward.argmax()]
 else:n=-nn[reverse.argmax()]
 gap_value=float((aa['v']@n).min()-(bb['v']@n).max())
 if gap_value<1:
  shift=n*max(0,.01-gap_value);ah=ConvexHull(aa['v']);bh=ConvexHull(bb['v']);mat=np.block([[ah.equations[:,:3],np.zeros((len(ah.equations),3))],[np.zeros((len(bh.equations),3)),bh.equations[:,:3]]]);bound=np.r_[-ah.equations[:,3]+ah.equations[:,:3]@shift,-bh.equations[:,3]]
  q=minimize(lambda x:float(np.square(x[:3]-x[3:]).sum()),np.r_[aa['v'].mean(0)+shift,bb['v'].mean(0)],jac=lambda x:np.r_[2*(x[:3]-x[3:]),-2*(x[:3]-x[3:])],constraints=[LinearConstraint(mat,-np.inf,bound)],method='SLSQP',options={'maxiter':300,'ftol':1e-12});delta=q.x[:3]-q.x[3:]
  if q.success and np.linalg.norm(delta)>1e-6:
   candidate=delta/np.linalg.norm(delta)
   if float((aa['v']@candidate).min()-(bb['v']@candidate).max())>=gap_value-1e-5:n=candidate
 return n,float((bb['v']@n).max())
S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));projection=np.array([[1,0,0],[0,-C,S]]);view=np.array([0,S,C]);cap_targets=[(14,[610,497]),(12,[604,507]),(10,[610,517]),(11,[623,514]),(4,[629,526]),(6,[617,538]),(1,[597,546]),(0,[590,556])];source_points=[p for i,p in cap_targets];source_ranges=[]
for q in json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text())['observations']:
 lookup={'A':14,'B':12,'D':10,'K':0}
 if q['confidence']!='high' or q['associated_cap']not in lookup:continue
 e=np.array(q['map_coordinates']['axis_visible']);d=e[1]-e[0];nn=np.array([-d[1],d[0]])/np.linalg.norm(d);start=len(source_points);source_points.extend([e[0]+t*d+off*nn for t in np.linspace(0,1,9)for off in[-q['uncertainty_px'],0,q['uncertainty_px']]]);source_ranges.append((lookup[q['associated_cap']],start,len(source_points)))
source_origins=np.array(source_points)@projection
def source_pass(meshes):
 depths=[]
 for vv in meshes:
  eq=ConvexHull(vv).equations;den=eq[:,:3]@view;rhs=-source_origins@eq[:,:3].T-eq[:,3];quot=rhs/np.where(abs(den)>1e-10,den,1);high=np.min(np.where(den>1e-10,quot,np.inf),axis=1);low=np.max(np.where(den<-1e-10,quot,-np.inf),axis=1);depths.append(np.where(high>=low,high,-np.inf))
 depths=np.array(depths);owners=depths.argmax(0)
 return all(owners[row]==i for row,(i,p)in enumerate(cap_targets)) and all(np.all(np.any(owners[start:stop].reshape(9,3)==i,axis=1))for i,start,stop in source_ranges)
def shared_contact(i,j):
 av,bv=vertices[i],vertices[j];origin=np.r_[av,bv].mean(0);ah=np.unique(np.round(ConvexHull(av).equations,10),axis=0);bh=np.unique(np.round(ConvexHull(bv).equations,10),axis=0);mat=np.block([[ah[:,:3],np.zeros((len(ah),3))],[np.zeros((len(bh),3)),bh[:,:3]]]);bound=np.r_[-ah[:,3]-ah[:,:3]@origin,-bh[:,3]-bh[:,:3]@origin];q=minimize(lambda x:float(np.square(x[:3]-x[3:]).sum()),np.r_[av.mean(0)-origin,bv.mean(0)-origin],jac=lambda x:np.r_[2*(x[:3]-x[3:]),-2*(x[:3]-x[3:])],constraints=[LinearConstraint(mat,-np.inf,bound)],method='SLSQP',options={'maxiter':1000,'ftol':1e-13});pa,pb=q.x[:3]+origin,q.x[3:]+origin;dist=np.linalg.norm(pa-pb)
 if not q.success or not(1e-7<dist<.75):raise RuntimeError(f'Unqualified shared contact {i},{j}: {dist} {q.message}')
 n=(pa-pb)/dist;t=np.cross(n,[0,1,0]);t/=np.linalg.norm(t);b=np.cross(n,t)
 def inside_caps(point,k):return abs((point-np.array(f['centers'][k]))@np.array(f['axes'][k]))<=f['lengths'][k]/2+1e-7
 for amount in [1.,0.,.5,.25,.75]:
  point=pa*(1-amount)+pb*amount
  if not all(inside_caps(point,k)for k in [i,j]):continue
  patch=[point]
  for angle in np.linspace(0,2*np.pi,12,endpoint=False):
   v=point+np.cos(angle)*t+np.sin(angle)*b
   if all(inside_caps(v,k)for k in [i,j]):patch.append(v)
  if len(patch)<4:continue
  newa=np.r_[av,patch]if amount!=0 else av.copy();newb=np.r_[bv,patch]if amount!=1 else bv.copy();newa=newa[ConvexHull(newa).vertices];newb=newb[ConvexHull(newb).vertices];sa,sb=shape(newa),shape(newb);checks=[gap(sa,sb)]
  for k in range(i):
   if k==j:continue
   sk=shape(vertices[k]);checks.extend([gap(sa,sk),gap(sb,sk)])
  if min(checks)<-1e-6:continue
  proposed=list(vertices);proposed[i],proposed[j]=newa,newb
  if not source_pass(proposed):continue
  vertices[i],vertices[j]=newa,newb
  return dict(pair=[j,i],method='shared flat bark contact patch with unchanged end planes',distance=float(dist),patch_vertices=len(patch),minimum_pair_gap=float(min(checks)),fraction_toward_lower=float(amount),contact_point=point.tolist())
 raise RuntimeError(f'No source-preserving collision-free local contact patch for {i},{j}; distance {dist}')
render_slots.acquire(directory=a.shared_pool)
try:
 for i in range(5,len(vertices)):
  aa=shape(vertices[i]);planes=[separating_plane(aa,shape(vertices[j]))for j in range(i)];axis=np.array(f['axes'][i]);center=np.array(f['centers'][i]);planes.extend([(axis,float(axis@center-f['lengths'][i]/2)),(-axis,float(-axis@center-f['lengths'][i]/2))]);print('Plane gaps',i,[float((vertices[i]@n).min()-d)for n,d in planes],flush=True);h=ConvexHull(vertices[i]);hs=np.concatenate([h.equations,np.array([np.r_[-n,d]for n,d in planes])]);res=linprog([0,0,0,-1],A_ub=np.c_[hs[:,:3],np.linalg.norm(hs[:,:3],axis=1)],b_ub=-hs[:,3],bounds=[(None,None)]*3+[(0,None)],method='highs');assert res.success and res.x[3]>1e-5,(i,'no interior')
  clipped=HalfspaceIntersection(hs,res.x[:3]).intersections;vertices[i]=clipped
  for j in supports[i]:
   upper=ConvexHull(vertices[i]);lower=ConvexHull(vertices[j]);n,d=planes[j];feature=vertices[j][vertices[j]@n>=d-1e-6];origin=vertices[i].mean(0);anchor=feature[-1]-origin;basis=feature[:-1]-feature[-1];count=len(feature);equations=np.unique(np.round(upper.equations,10),axis=0);plane_normals=np.array([q[0]for q in planes]);plane_offsets=np.array([q[1]for q in planes]);mat=np.r_[np.c_[equations[:,:3],np.zeros((len(equations),count-1))],np.c_[np.zeros((len(planes),3)),-plane_normals@basis.T]];bounds=np.r_[-equations[:,3]-equations[:,:3]@origin,plane_normals@feature[-1]-plane_offsets]
   if count>1:mat=np.r_[mat,np.r_[np.zeros(3),np.ones(count-1)][None]];bounds=np.r_[bounds,1]
   active=np.linalg.norm(mat,axis=1)>1e-9
   if np.min(bounds[~active],initial=0)<-1e-6:
    contacts.append(shared_contact(i,j));aa=shape(vertices[i]);planes=[separating_plane(aa,shape(vertices[k]))for k in range(i)];axis=np.array(f['axes'][i]);center=np.array(f['centers'][i]);planes.extend([(axis,float(axis@center-f['lengths'][i]/2)),(-axis,float(-axis@center-f['lengths'][i]/2))]);continue
   mat,bounds=mat[active],bounds[active];box=[(None,None)]*3+[(0,1)]*(count-1);feasible=linprog(np.zeros(count+2),A_ub=mat,b_ub=bounds,bounds=box,method='highs');
   if not feasible.success:
    contacts.append(shared_contact(i,j));aa=shape(vertices[i]);planes=[separating_plane(aa,shape(vertices[k]))for k in range(i)];axis=np.array(f['axes'][i]);center=np.array(f['centers'][i]);planes.extend([(axis,float(axis@center-f['lengths'][i]/2)),(-axis,float(-axis@center-f['lengths'][i]/2))]);continue
   def objective(x):return float(np.square(x[:3]-anchor-x[3:]@basis).sum())
   def jac(x):v=2*(x[:3]-anchor-x[3:]@basis);return np.r_[v,-basis@v]
   q=minimize(objective,feasible.x,jac=jac,constraints=[LinearConstraint(mat,-np.inf,bounds)],bounds=box,method='SLSQP',options={'maxiter':1000,'ftol':1e-13});distance=float(np.sqrt(objective(q.x)));point=origin+anchor+q.x[3:]@basis;upper_point=q.x[:3]+origin;violation=max(float(np.max(upper.equations[:,:3]@upper_point+upper.equations[:,3])),float(np.max(lower.equations[:,:3]@point+lower.equations[:,3])),float(np.max(plane_offsets-plane_normals@point)));q.x=np.r_[upper_point,point];record=dict(pair=[j,i],distance=distance,solver_success=bool(q.success),message=q.message,constraint_violation=violation,support_feature_vertices=count,upper_point=q.x[:3].tolist(),lower_contact_point=q.x[3:].tolist());contacts.append(record)
   if violation>1e-6 or distance>.75:raise RuntimeError(f'Contact shape exceeds source-sized local scope: {record}')
   # A small tangent patch spreads the adjustment into a bark profile,
   # rather than creating a sharp single-vertex support post.
   tangent=np.cross(n,[0,1,0]);tangent/=np.linalg.norm(tangent);bitangent=np.cross(n,tangent);patch=[q.x[3:]]
   for angle in np.linspace(0,2*np.pi,12,endpoint=False):
    point=q.x[3:]+1.0*(np.cos(angle)*tangent+np.sin(angle)*bitangent)
    if all(point@nn>=dd-1e-8 for nn,dd in planes) and np.max(h.equations[:,:3]@point+h.equations[:,3])<=.75:patch.append(point)
   old_vertices=vertices[i].copy();vertices[i]=np.concatenate([vertices[i],patch]);vertices[i]=vertices[i][ConvexHull(vertices[i]).vertices]
   if not source_pass(vertices):
    vertices[i]=old_vertices;contacts.pop();contacts.append(shared_contact(i,j))
  print('Shaped body',i,'contacts',supports[i],flush=True)
 assert source_pass(vertices),'Final source ownership regression';checks=[];shapes=[shape(v)for v in vertices]
 for i in range(len(vertices)):
  for j in range(i):checks.append(dict(pair=[j,i],gap=gap(shapes[i],shapes[j])))
 fit={k:base[k]for k in ['body_count','courses','source_image','source_sha256','ground_height','axis']};fit.update({k:f[k]for k in ['centers','axes','lengths','radius','radii']});fit.update(status='PRIVATE_LOCAL_BARK_CONTACT_SHAPING_REQUIRES_SAVED_SOURCE_REVIEW',custom_vertices=[v.tolist()for v in vertices],support_pairs=[dict(pair=[j,i],axial_overlap=None)for j,i in f['support_pairs']],parent_candidate=a.candidate,parent_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),local_contact_changes=contacts,pair_checks=checks,limits=['Small local support-facing bark-envelope changes from source-matched circular shafts; not a clearance tolerance relaxation.','Actual saved float32 contact, bank, source rays, cap positions, silhouettes and all views remain required.','No texture, motion or approval.']);(out/'fit.json').write_text(json.dumps(fit,indent=2)+'\n');print('Complete min separation',min(q['gap']for q in checks),'max contact extension',max(q['distance']for q in contacts))
except Exception as error:
 (out/'failure.json').write_text(json.dumps({'error':str(error),'contacts':contacts},indent=2)+'\n');raise
finally:render_slots.release()

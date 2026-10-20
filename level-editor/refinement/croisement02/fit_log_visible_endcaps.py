"""Fit actual visible log endcaps, retaining rigid bodies and supported courses."""
from pathlib import Path
import sys,json,argparse
ROOT=Path(__file__).resolve().parents[3]
OUTBASE=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
D=OUTBASE.parent/'physical-trap-motion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--preflight',action='store_true');args=p.parse_args()
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
import render_slots
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.optimize import differential_evolution,linear_sum_assignment
from scipy.ndimage import distance_transform_edt
from PIL import Image,ImageDraw
base=json.loads((D/'baseline/log-applied-geometry.json').read_text());O=OUTBASE/'visible-endcap-fit-v1';O.mkdir(exist_ok=True);assert not(O/'fit.json').exists()
source=Image.open(D.parent/'state-target-evidence/log-trap/full-motion/000.png').convert('RGBA');alpha=np.array(source)[:,:,3]>0;outside_distance=distance_transform_edt(~alpha);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));axis=np.array([.8369794553836515,0,.5472343111188169]);cross=np.array([.5472343111188169,0,-.8369794553836515]);up=np.array([0,1,0]);r=[];local=[];rotations=[];centers=[]
for b in base['bodies']:
 x=np.array(b['vertices']);c=np.array(b['center']);axes=np.array(b['principal_axes']);a=axes[0]
 if a@axis<0:a=-a
 rotation=Rotation.align_vectors([axis],[a])[0].as_matrix();v=(x-c)@rotation.T;r.append(max(np.linalg.norm(v-(v@axis)[:,None]*axis,axis=1)));local.append(v);rotations.append(rotation);centers.append(c)
# Each upper course retains two contacts; lower-course gaps are allowed only when bridging circles still have two exact intersections.
layers=[[8,7,2,0],[9,6,4],[5,3],[1]];ground=43.9491081237793
contacts=[[a,i] for lower,upper in zip(layers[:-1],layers[1:])for col,i in enumerate(upper)for a in lower[col:col+2]]
# Solve actual polygon supports inside every objective evaluation, so later settling cannot invalidate source fit.
local_polys=[]
for vertices in local:
 uv=np.column_stack([vertices@cross,vertices[:,1]]);local_polys.append(uv[ConvexHull(uv).vertices])
configuration={}
for a,i in contacts:
 pts=(local_polys[a][:,None,:]-local_polys[i][None,:,:]).reshape(-1,2);configuration[a,i]=pts[ConvexHull(pts).vertices]
def polygon_crossings(a,b):
 p=a[:,None,:];q=b[None,:,:];r=(np.roll(a,-1,axis=0)-a)[:,None,:];s=(np.roll(b,-1,axis=0)-b)[None,:,:]
 def cross2(x,y):return x[...,0]*y[...,1]-x[...,1]*y[...,0]
 den=cross2(r,s);safe=np.where(abs(den)>1e-10,den,1);t=cross2(q-p,s)/safe;u=cross2(q-p,r)/safe;ok=(abs(den)>1e-10)&(t>=-1e-8)&(t<=1+1e-8)&(u>=-1e-8)&(u<=1+1e-8)
 return (p+t[...,None]*r)[ok]
def course_centers(gaps):
 plane={};t=0.
 for ci,i in enumerate(layers[0]):
  if ci:t+=2*np.sqrt(r[layers[0][ci-1]]*r[i])+gaps[ci-1]
  plane[i]=np.array([t,ground-local_polys[i][:,1].min()])
 for lower,upper in zip(layers[:-1],layers[1:]):
  for col,i in enumerate(upper):
   a,b=lower[col:col+2];pa,pb=plane[a],plane[b];vec=pb-pa;d=np.linalg.norm(vec);unit=vec/d;ra=r[a]+r[i];rb=r[b]+r[i];u=(ra*ra-rb*rb+d*d)/(2*d);radicand=ra*ra-u*u
   if radicand<0:return None
   height=np.sqrt(radicand);normal=np.array([-unit[1],unit[0]]);target=pa+unit*u+normal*height;choices=polygon_crossings(configuration[a,i]+pa,configuration[b,i]+pb);choices=choices[choices[:,1]>max(pa[1],pb[1])]
   if not len(choices):return None
   plane[i]=choices[np.argmin(np.linalg.norm(choices-target,axis=1))]
 midpoint=(plane[layers[0][0]][0]+plane[layers[0][-1]][0])/2
 for i in plane:plane[i][0]-=midpoint
 return plane
# Axial offsets alter only harmless log-end staggering, never body shape or course contacts.
def geometry(parameters):
 plane=course_centers(parameters[12:15]);
 if plane is None:return None,None
 anchor=np.array([parameters[0],0,parameters[1]]);points=[];body_centers=[]
 for i in range(10):
  c=anchor+cross*plane[i][0]+up*plane[i][1]+axis*parameters[2+i];points.append(local[i]+c);body_centers.append(c)
 yaw=Rotation.from_euler("y",parameters[15],degrees=True).as_matrix();points=[(v-anchor)@yaw.T+anchor for v in points];body_centers=[yaw@(c-anchor)+anchor for c in body_centers]
 return points,body_centers

cap_observations=json.loads((OUTBASE/'source-cap-correspondence-input-oct20-v1/source-trace.json').read_text())['observations']
cap_observations=[q for q in cap_observations if q['confidence']=='visible cap region']
cap_targets=np.array([q['world_image_xy']for q in cap_observations]);cap_uncertainty=np.array([q['uncertainty_pixels']for q in cap_observations])
view=np.array([0,S,C]);projection=np.array([[1,0,0],[0,-C,S]])
cap_samples=np.array([target+[dx,dy]for target in cap_targets for dy in(-2,0,2)for dx in(-2,0,2)])
triangle_owners=np.concatenate([np.full(len(body['triangles']),i)for i,body in enumerate(base['bodies'])])
def cap_evidence(points,parameters):
 effective_axis=Rotation.from_euler('y',parameters[15],degrees=True).as_matrix()@axis
 triangles=np.concatenate([points[i][body['triangles']]for i,body in enumerate(base['bodies'])]);uv=triangles@projection.T;depth=triangles@view;normal=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]);alignment=abs(normal@effective_axis)/np.maximum(np.linalg.norm(normal,axis=1),1e-12);iscap=alignment>.85
 edge1=uv[:,1]-uv[:,0];edge2=uv[:,2]-uv[:,0];den=edge1[:,0]*edge2[:,1]-edge1[:,1]*edge2[:,0];safe=np.where(abs(den)>1e-10,den,1);delta=cap_samples[:,None,:]-uv[None,:,0,:];u=(delta[:,:,0]*edge2[None,:,1]-delta[:,:,1]*edge2[None,:,0])/safe;v=(edge1[None,:,0]*delta[:,:,1]-edge1[None,:,1]*delta[:,:,0])/safe;w=1-u-v;inside=(u>=-1e-8)&(v>=-1e-8)&(w>=-1e-8)&(abs(den)[None,:]>1e-10);z=w*depth[None,:,0]+u*depth[None,:,1]+v*depth[None,:,2];z=np.where(inside,z,-np.inf);nearest=z.argmax(1);valid=np.isfinite(z.max(1));endgrain=valid&iscap[nearest];owners=np.where(valid,triangle_owners[nearest],-1)
 return [{'cap':observation['id'],'center_is_physical_end':bool(endgrain[i*9+4]),'center_owner':int(owners[i*9+4]),'visible_end_samples':int(endgrain[i*9:(i+1)*9].sum()),'sample_count':9,'sample_owners':owners[i*9:(i+1)*9].tolist()}for i,observation in enumerate(cap_observations)]
def cap_cost(points,parameters):
 evidence=cap_evidence(points,parameters)
 # No body identity is assigned from nearest centers. Visible end geometry,
 # rather than projected paint on a shaft, must support observed endgrain.
 minimum_samples={'cap-00':6,'cap-01':4,'cap-02':5,'cap-03':5,'cap-06':4}
 # Cap06's traced center lies on a bevel/side boundary, but its region already
 # has visible end faces. Preserve that evidence instead of forcing its center.
 return sum(1500*(q['cap']!='cap-06' and not q['center_is_physical_end'])+100*max(0,minimum_samples[q['cap']]-q['visible_end_samples'])for q in evidence)
def coverage(parameters,full=False):
 points,c=geometry(parameters);
 if points is None:return 1e8
 im=Image.new('1',source.size);dr=ImageDraw.Draw(im)
 for v in points:
  uv=np.column_stack([v[:,0],v[:,2]*S-v[:,1]*C])-np.array([390,441]);poly=uv[ConvexHull(uv).vertices];dr.polygon([tuple(x)for x in poly],fill=1)
 mask=np.array(im);missing=int((alpha&~mask).sum());extra=int((mask&~alpha).sum());cost=missing*10+100*max(0,missing-376)+float(np.minimum(outside_distance[mask&~alpha],12).sum())+.001*np.square(parameters[2:12]).sum()+4*cap_cost(points,parameters)
 return (cost,missing,extra,mask,points,c)if full else cost
# Native original stack bbox is x502..632,y460..566; fit translation and end staggering only.
bounds=[(552,583),(975,1030)]+[(-28,28)]*10+[(0,12)]*3+[(-3,3)]
initial_parameters=json.loads((OUTBASE/'root-endpoint-input-oct20-v1/source-fit-v1/fit.json').read_text())['fit_parameters']
if args.preflight:
 checked=coverage(np.array(initial_parameters),True)
 print(json.dumps({'missing_native_pixels':checked[1],'extra_pixels':checked[2],'visible_endcap_evidence':cap_evidence(checked[4],initial_parameters)}));raise SystemExit(0)
render_slots.acquire(directory=args.shared_pool)
result=differential_evolution(coverage,bounds,seed=823,popsize=5,maxiter=90,tol=.0005,polish=False,updating='immediate',workers=1,x0=json.loads((OUTBASE/'root-endpoint-input-oct20-v1/source-fit-v1/fit.json').read_text())['fit_parameters'])
cost,missing,extra,mask,points,c=coverage(result.x,True)
plane=course_centers(result.x[12:15]);contact=[];yaw=Rotation.from_euler("y",result.x[15],degrees=True).as_matrix();effective_axis=yaw@axis
for a,b in contacts:contact.append(dict(pair=[a,b],cross_section_gap=float(np.linalg.norm(plane[a]-plane[b])-r[a]-r[b]),minimum_axial_overlap=float(min((points[a]@effective_axis).max(),(points[b]@effective_axis).max())-max((points[a]@effective_axis).min(),(points[b]@effective_axis).min()))))
report=dict(source_coverage_not_worse_than_frozen_initial=missing<=376,visible_endcap_evidence=cap_evidence(points,result.x),status='PRIVATE_VISIBLE_ENDCAP_GEOMETRY_REQUIRES_SAVED_CONTACT_AND_SOURCE_REVIEW',constant_body_count=10,geometry='Exact retained terminal logs rotated and translated; no scaling or fabricated body disappearance',layers=layers,radii=r,bottom_course_gaps=result.x[12:15].tolist(),common_axis=effective_axis.tolist(),initial_yaw_degrees=float(result.x[15]),fit_parameters=result.x.tolist(),source_pixels=int(alpha.sum()),missing_source_alpha=missing,extra_projected_pixels=extra,objective=float(cost),contact_pairs=contact,poses=[dict(index=i,center=c[i].tolist(),rotation=(yaw@rotations[i]).tolist(),baseline_center=centers[i].tolist())for i in range(10)],limits=['A4+3+2+1pile is a private alternative to approved21-body inference; no existing approval applies.','Five visible cap regions constrain actual first-hit end faces, with3pixel tracing uncertainty; ambiguous regions are not forced to distinct bodies.','Exact polygonal two-support intersections are included in every fitting evaluation; saved3D meshes and current finite bank still need independent verification.','Initial ordering puts farthest fallen8/9 at the front and retained0/1 at the back/top; source correspondence is still inferred rather than proven.','Whole pile yaw is bounded within3degrees to fit the measured original source log-axis slope; contact geometry is rigidly invariant before saved-mesh bank recheck.','No source RGB, terminal geometry, or canonical files changed.'])
(O/'fit.json').write_text(json.dumps(report,indent=2)+'\n');Image.fromarray(mask.astype('uint8')*255).save(O/'candidate-silhouette.png');canvas=Image.new('RGB',(source.width*3,source.height),(35,35,35));canvas.paste(source,(0,0),source);canvas.paste(Image.fromarray(mask.astype('uint8')*180),(source.width,0));overlay=np.zeros((*alpha.shape,3),dtype='uint8');overlay[alpha&mask]=[90,150,90];overlay[alpha&~mask]=[255,70,70];overlay[mask&~alpha]=[70,130,255];canvas.paste(Image.fromarray(overlay),(source.width*2,0));canvas.resize((canvas.width*2,canvas.height*2),Image.Resampling.NEAREST).save(O/'source-silhouette-comparison.png');print(json.dumps({k:report[k]for k in ['missing_source_alpha','extra_projected_pixels','source_pixels','objective','visible_endcap_evidence']}));render_slots.release()

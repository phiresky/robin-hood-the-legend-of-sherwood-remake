"""Construct a source-sized supported pile independently of terminal mesh count."""
from pathlib import Path
import sys,argparse,json,hashlib
import numpy as np
from scipy.optimize import differential_evolution,linear_sum_assignment
from scipy.spatial import ConvexHull
from scipy.ndimage import distance_transform_edt
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--output',default='source-sized-five-course-v1');p.add_argument('--iterations',type=int,default=110);p.add_argument('--seed-fit');p.add_argument('--courses',type=int,choices=[4,5,6],default=5);p.add_argument('--cap-center-weight',type=float,default=150);args=p.parse_args();out=D/args.output;out.mkdir(exist_ok=True);assert not(out/'fit.json').exists();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
source=D/'static-ready-source-oct20-v1/static-ready-crop.png';image=Image.open(source).convert('RGBA');alpha=np.array(image)[:,:,3]>0;outside=distance_transform_edt(~alpha);caps_json=json.loads((D/'independent-static-trace-oct20-v1/review.json').read_text());caps=[q for q in caps_json['observations']if q['confidence']=='high'];targets=np.array([q['map_center_px']for q in caps]);shaft_json=json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text());S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));view=np.array([0,S,C]);P=np.array([[1,0,0],[0,-C,S]]);ground=43.9491081237793
samples=[];cap_rows=[]
for q in caps:
 start=len(samples);samples.extend([np.array(q['map_center_px'])+[dx,dy]for dy in(-2,0,2)for dx in(-2,0,2)]);cap_rows.append((q,start,len(samples)))
shaft_rows=[]
for q in shaft_json['observations']:
 if q['confidence']!='high' or q['associated_cap']not in{c['id']for c in caps}:continue
 ends=np.array(q['map_coordinates']['axis_visible']);d=ends[1]-ends[0];n=np.array([-d[1],d[0]])/np.linalg.norm(d);start=len(samples)
 for t in np.linspace(0,1,9):samples.extend([ends[0]+t*d+n*offset for offset in(-q['uncertainty_px'],0,q['uncertainty_px'])])
 shaft_rows.append((q,start,len(samples)))
samples=np.array(samples);origins=samples@P
courses=[];levels=[]
for level,count in enumerate(range(args.courses,0,-1)):
 row=list(range(len(levels),len(levels)+count));courses.append(row)
 for column in range(count):levels.append((level,column,count))
body_count=len(levels)
contact_pairs=[(a,b)for lower,upper in zip(courses[:-1],courses[1:])for col,b in enumerate(upper)for a in lower[col:col+2]]
angles=np.linspace(0,2*np.pi,32,endpoint=False)
def geometry(x):
 # Source circle radii 6–8px motivate this range; hidden repeated radii are inference.
 radius=x[2];theta=x[3];axis=np.array([np.cos(theta),0,np.sin(theta)]);cross=np.array([np.sin(theta),0,-np.cos(theta)]);up=np.array([0,1,0]);centers=[]
 for level,column,count in levels:centers.append(np.array([x[0],ground+radius+level*np.sqrt(3)*radius,x[1]])+cross*((column-(count-1)/2)*2*radius))
 centers=np.array(centers);lengths=np.full(body_count,x[4]);offsets=np.array(x[5:5+body_count]);endpoints=(centers+axis*(offsets+lengths/2)[:,None])@P.T;direction=P@axis;delta=targets[:,None]-endpoints[None];shift=delta@direction/(direction@direction);perp=delta-shift[:,:,None]*direction;candidate_offsets=offsets[None]+shift;cost=np.square(perp).sum(2)+20*np.square(np.maximum(abs(candidate_offsets)-40,0));observed,bodies=linear_sum_assignment(cost)
 for obs,body in zip(observed,bodies):offsets[body]=np.clip(candidate_offsets[obs,body],-40,40)
 centers+=offsets[:,None]*axis
 # Finite contact needs shared axial extent at each supporting pair.
 overlaps=np.array([min(offsets[a]+lengths[a]/2,offsets[b]+lengths[b]/2)-max(offsets[a]-lengths[a]/2,offsets[b]-lengths[b]/2)for a,b in contact_pairs])
 return axis,cross,centers,lengths,radius,overlaps,dict(zip([caps[i]['id']for i in observed],map(int,bodies)))
def ray_hits(axis,centers,lengths,radius):
 rel=origins[:,None,:]-centers[None,:,:];oa=rel@axis;va=float(view@axis);perp=rel-oa[:,:,None]*axis;vp=view-va*axis;aa=float(vp@vp);bb=2*(perp@vp);cc=np.square(perp).sum(2)-radius*radius;disc=bb*bb-4*aa*cc;root=np.sqrt(np.maximum(disc,0));best=np.full(oa.shape,-np.inf);cap_hit=np.zeros(oa.shape,dtype=bool)
 for sign in(-1,1):
  t=(-bb+sign*root)/(2*aa);valid=(disc>=0)&(abs(oa+t*va)<=lengths[None,:]/2+1e-9);best=np.maximum(best,np.where(valid,t,-np.inf))
 for sign in(-1,1):
  t=(sign*lengths[None,:]/2-oa)/va;rad=perp+t[:,:,None]*vp;valid=np.square(rad).sum(2)<=radius*radius+1e-9;win=valid&(t>best);best=np.where(win,t,best);cap_hit|=win
 owner=best.argmax(1);valid=np.isfinite(best.max(1));end=cap_hit[np.arange(len(samples)),owner]&valid;owner=np.where(valid,owner,-1);return owner,end
last={}
def evaluate(x,full=False):
 axis,cross,centers,lengths,radius,overlaps,assignment=geometry(x);owner,end=ray_hits(axis,centers,lengths,radius);cap_evidence=[];cost=0
 for q,start,stop in cap_rows:
  mid=start+4;hits=int(end[start:stop].sum());valid=bool(end[mid]);body=int(owner[mid]);center_error=float(np.linalg.norm((centers[body]+axis*lengths[body]/2)@P.T-np.array(q['map_center_px'])))if body>=0 else 100;cost+=args.cap_center_weight*max(0,center_error-q['center_uncertainty_px'])**2;cost+=1800*(not valid)+150*max(0,5-hits);cap_evidence.append(dict(cap=q['id'],center_owner=int(owner[mid]),center_is_physical_end=valid,actual_cap_center_error_px=center_error,visible_end_samples=hits))
 distinct={q['center_owner']for q in cap_evidence if q['center_is_physical_end']};cost+=1800*(len(caps)-len(distinct));capowners={q['cap']:q['center_owner']for q in cap_evidence};shaft_evidence=[]
 for q,start,stop in shaft_rows:
  expected=capowners[q['associated_cap']];hits=owner[start:stop].reshape(-1,3);count=int(np.any(hits==expected,axis=1).sum())if expected>=0 else 0;cost+=450*(9-count);shaft_evidence.append(dict(shaft=q['id'],cap=q['associated_cap'],owner=expected,matching_samples=count,sample_count=9))
 im=Image.new('1',image.size);dr=ImageDraw.Draw(im);meshes=[]
 for i,(c,length)in enumerate(zip(centers,lengths)):
  ring=(np.cos(angles)[:,None]*cross+np.sin(angles)[:,None]*np.array([0,1,0]))*radius;verts=np.concatenate([c-axis*length/2+ring,c+axis*length/2+ring]);uv=verts@P.T-[390,441];hull=uv[ConvexHull(uv).vertices];dr.polygon([tuple(v)for v in hull],fill=1);meshes.append(verts)
 mask=np.array(im);missing=int((alpha&~mask).sum());extra=int((mask&~alpha).sum());objective=10*missing+float(np.minimum(outside[mask&~alpha],12).sum())+4*cost+1000*float(np.square(np.maximum(12-overlaps,0)).sum())+.001*float(np.square(x[5:]).sum())
 if full:return dict(objective=float(objective),missing_source_alpha=missing,extra_projected_pixels=extra,source_pixels=int(alpha.sum()),axis=axis.tolist(),centers=centers.tolist(),lengths=lengths.tolist(),radius=float(radius),support_pairs=[dict(pair=[a,b],axial_overlap=float(overlaps[i]))for i,(a,b)in enumerate(contact_pairs)],visible_endcap_evidence=cap_evidence,shaft_owner_evidence=shaft_evidence,construction_assignment=assignment,vertices=[v.tolist()for v in meshes],mask=mask)
 return objective
bounds=[(550,585),(940,1030),(5.5,8.2),(np.deg2rad(29),np.deg2rad(40)),(90,112)]+[(-35,35)]*body_count
seed=np.array(json.loads((D/args.seed_fit).read_text())['parameters'])if args.seed_fit else np.array([566,980,7 if args.courses<6 else 6.5,np.deg2rad(34),100]+[0]*body_count);render_slots.acquire(directory=args.shared_pool)
try:
 result=differential_evolution(evaluate,bounds,seed=1020,popsize=4,maxiter=args.iterations,tol=.0005,polish=False,workers=1,x0=seed);report=evaluate(result.x,True);mask=report.pop('mask');report.update(status='PRIVATE_SOURCE_SIZED_SUPPORTED_PILE_REQUIRES_SAVED_PHYSICAL_AND_SOURCE_REVIEW',pose_scope='static-ready',parameters=result.x.tolist(),cap_center_weight=args.cap_center_weight,body_count=body_count,courses=courses,source_image=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),ground_height=ground,ring_segments=32,limits=[f'{body_count} bodies in {args.courses} supported courses is an inferred construction, not a measured count.','Eight strong end regions and A/B/D/K shaft observations constrain first-hit ownership; medium and unassigned evidence not forced to a body.','Equal source-sized radii and common axis are private simplifying hypotheses; exact hidden lengths inferred.','No inherited terminal mesh is required; coherent motion correspondence remains unbuilt.','Analytical round-cylinder support and source rays require actual saved polygon/bank validation.','No approval, texture synthesis, or canonical changes.']);(out/'fit.json').write_text(json.dumps(report,indent=2)+'\n');overlay=np.zeros((*alpha.shape,3),dtype=np.uint8);overlay[alpha&mask]=[90,150,90];overlay[alpha&~mask]=[255,70,70];overlay[mask&~alpha]=[70,130,255];Image.fromarray(overlay).resize((768,711),Image.Resampling.NEAREST).save(out/'source-silhouette-difference.png');print(json.dumps({k:report[k]for k in('missing_source_alpha','extra_projected_pixels','radius','visible_endcap_evidence','shaft_owner_evidence')},indent=2))
finally:render_slots.release()

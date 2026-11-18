"""Check flat cylinder separation for an independent-axis diagnostic."""
from pathlib import Path
import argparse,sys,json,ast
import numpy as np
from scipy.spatial import ConvexHull
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--shared-pool',required=True);a=p.parse_args();out=D/a.candidate;f=json.loads((out/'diagnostic.json').read_text());sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
render_slots.acquire(directory=a.shared_pool)
try:
 shapes=[];theta=np.arange(48)*2*np.pi/48
 for body,(c,axis,length) in enumerate(zip(f['centers'],f['axes'],f['lengths'])):
  c=np.array(c);axis=np.array(axis);u=np.cross(axis,[0,1,0]);u/=np.linalg.norm(u);v=np.cross(u,axis);ring=f.get('radii',[f['radius']]*len(f['centers']))[body]*(np.cos(theta)[:,None]*u+np.sin(theta)[:,None]*v)
  shapes.append(shape(np.concatenate([c-axis*length/2+ring,c+axis*length/2+ring])))
 rows=[]
 for q in f['pair_gaps']:
  i,j=q['pair'];rows.append(dict(pair=[i,j],flat_cylinder_gap=gap(shapes[i],shapes[j]),capsule_gap=q['capsule_gap']))
 S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));view=np.array([0,S,C]);P=np.array([[1,0,0],[0,-C,S]])
 def firsthit(points):
  origins=np.array(points)@P;best=np.full(len(points),-np.inf);owner=np.full(len(points),-1);end=np.zeros(len(points),bool)
  for i,(c,axis,length) in enumerate(zip(f['centers'],f['axes'],f['lengths'])):
   axis=np.array(axis);rel=origins-c;oa=rel@axis;va=view@axis;perp=rel-oa[:,None]*axis;vp=view-va*axis;aa=vp@vp;bb=2*(perp@vp);disc=bb*bb-4*aa*(np.square(perp).sum(1)-f.get('radii',[f['radius']]*len(f['centers']))[i]**2)
   for sign in [-1,1]:
    t=(-bb+sign*np.sqrt(np.maximum(disc,0)))/(2*aa);valid=(disc>=0)&(abs(oa+t*va)<=length/2);win=valid&(t>best);best=np.where(win,t,best);owner=np.where(win,i,owner);end=np.where(win,False,end)
   for sign in [-1,1]:
    t=(sign*length/2-oa)/va;rad=perp+t[:,None]*vp;win=(np.square(rad).sum(1)<=f.get('radii',[f['radius']]*len(f['centers']))[i]**2)&(t>best);best=np.where(win,t,best);owner=np.where(win,i,owner);end=np.where(win,True,end)
  return owner,end
 caps=[q for q in json.loads((D/'independent-static-trace-oct20-v1/review.json').read_text())['observations']if q['confidence']=='high'];owners,ends=firsthit([q['map_center_px']for q in caps]);capowners=dict(zip([q['id']for q in caps],map(int,owners)));shaft_rows=[]
 for q in json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text())['observations']:
  if q['confidence']!='high' or q['associated_cap']not in capowners:continue
  e=np.array(q['map_coordinates']['axis_visible']);d=e[1]-e[0];n=np.array([-d[1],d[0]])/np.linalg.norm(d);points=[e[0]+t*d+n*off for t in np.linspace(0,1,9)for off in [-q['uncertainty_px'],0,q['uncertainty_px']]];hits,_=firsthit(points);shaft_rows.append(dict(cap=q['associated_cap'],matching_samples=int(np.any(hits.reshape(-1,3)==capowners[q['associated_cap']],axis=1).sum()),sample_points=np.array(points).reshape(-1,3,2).tolist(),sample_owners=hits.reshape(-1,3).tolist()))
 source_report=dict(caps=[dict(cap=q['id'],owner=int(i),physical_end=bool(end))for q,i,end in zip(caps,owners,ends)],shafts=shaft_rows);(out/'analytic-source-rays.json').write_text(json.dumps(source_report,indent=2)+'\n')
 supports={tuple(sorted(s))for s in f['support_pairs']};report=dict(status='PRIVATE_FLAT_CYLINDER_DIAGNOSTIC',ring_segments=48,rows=rows,support_rows=[q for q in rows if tuple(sorted(q['pair']))in supports],limits=['Analytic geometry diagnostic, not saved model proof.','No source first-hit qualification or approval.']);(out/'flat-cylinder-check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'minimum_gap':min(q['flat_cylinder_gap']for q in rows),'support_rows':report['support_rows']},indent=2))
finally:render_slots.release()

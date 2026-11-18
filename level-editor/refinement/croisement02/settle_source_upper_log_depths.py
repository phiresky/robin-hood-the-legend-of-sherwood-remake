"""Settle fixed-axis source geometry using cached exact convex separation."""
from pathlib import Path
import json,argparse,sys,ast
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import least_squares
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);p.add_argument('--shared-pool',required=True);a=p.parse_args();f=json.loads((D/a.candidate/'diagnostic.json').read_text());out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'diagnostic.json').exists();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape')],type_ignores=[]),str(helper),'exec'))
S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));view=np.array([0,S,C]);P=np.array([[1,0,0],[0,-C,S]]);centers=np.array(f['centers']);axes=np.array(f['axes']);lengths=np.array(f['lengths']);radius=f['radius'];ids=f['changed_bodies'];caps=[('A',14,[610,497]),('B',12,[604,507]),('D',10,[610,517]),('E',11,[623,514]),('F',4,[629,526]),('I',6,[617,538]),('J',1,[597,546]),('K',0,[590,556])];points=[xy for name,i,xy in caps];ranges=[]
for q in json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text())['observations']:
 lookup={name:i for name,i,xy in caps}
 if q['confidence']!='high' or q['associated_cap']not in lookup:continue
 e=np.array(q['map_coordinates']['axis_visible']);d=e[1]-e[0];n=np.array([-d[1],d[0]])/np.linalg.norm(d);start=len(points);points.extend([e[0]+t*d+n*off for t in np.linspace(0,1,9)for off in [-q['uncertainty_px'],0,q['uncertainty_px']]]);ranges.append((lookup[q['associated_cap']],start,len(points)))
origins=np.array(points)@P;depths=np.full((len(points),len(centers)),-1e6);capdepths=depths.copy()
for i,(c,u,length)in enumerate(zip(centers,axes,lengths)):
 rel=origins-c;oa=rel@u;va=view@u;perp=rel-oa[:,None]*u;vp=view-va*u;qa=vp@vp;qb=2*(perp@vp);disc=qb*qb-4*qa*(np.square(perp).sum(1)-radius*radius)
 for sign in [-1,1]:
  t=(-qb+sign*np.sqrt(np.maximum(disc,0)))/(2*qa);valid=(disc>=0)&(abs(oa+t*va)<=length/2);depths[:,i]=np.maximum(depths[:,i],np.where(valid,t,-1e6))
  t=(sign*length/2-oa)/va;rad=perp+t[:,None]*vp;valid=np.square(rad).sum(1)<=radius*radius;td=np.where(valid,t,-1e6);depths[:,i]=np.maximum(depths[:,i],td);capdepths[:,i]=np.maximum(capdepths[:,i],td)
render_slots.acquire(directory=a.shared_pool)
try:
 shapes=[];theta=np.arange(48)*2*np.pi/48
 for c,u,length in zip(centers,axes,lengths):
  v=np.cross(u,[0,1,0]);v/=np.linalg.norm(v);w=np.cross(v,u);ring=radius*(np.cos(theta)[:,None]*v+np.sin(theta)[:,None]*w);shapes.append(shape(np.concatenate([c-u*length/2+ring,c+u*length/2+ring])))
 cached=[];support={tuple(sorted(pair))for pair in f['support_pairs']}
 for i in range(len(centers)):
  for j in range(i):
   if i not in ids and j not in ids:continue
   aa=shapes[i];bb=shapes[j];nn=unique(np.concatenate([aa['normals'],bb['normals'],np.cross(aa['edges'][:,None],bb['edges'][None,:]).reshape(-1,3)]));pa=aa['v']@nn.T;pb=bb['v']@nn.T;offset=np.concatenate([pa.min(0)-pb.max(0),pb.min(0)-pa.max(0)]);slopes=np.concatenate([nn@view,-nn@view]);cached.append((i,j,offset,slopes,tuple(sorted((i,j)))in support))
 print('Cached',len(cached),'exact pair separation envelopes',flush=True)
 def evaluate(x,full=False):
  delta=np.zeros(len(centers));delta[ids]=x;gaps=np.array([np.max(off+slope*(delta[i]-delta[j]))for i,j,off,slope,support in cached]);rr=list(np.minimum(gaps,0)*100);rr.extend(gaps[[s for i,j,o,t,s in cached]]*100)
  dd=depths+delta;cd=capdepths+delta
  for row,(name,i,xy)in enumerate(caps):rr.append(max(0,np.max(np.delete(dd[row],i))+.001-cd[row,i])*100)
  for i,start,stop in ranges:
   margin=np.maximum(0,np.max(np.delete(dd[start:stop],i,axis=1),axis=1)+.001-dd[start:stop,i]);rr.extend(margin.reshape(-1,3).min(1)*100)
  low=np.array([v['v'][:,1].min()for v in shapes])+delta*S;rr.extend(np.minimum(low-43.9491081237793,0)*100);rr.extend(x*.0001)
  return (delta,gaps)if full else rr
 r=least_squares(evaluate,np.zeros(len(ids)),bounds=(-15,15),max_nfev=1500,ftol=1e-12,xtol=1e-12,gtol=1e-9);delta,gaps=evaluate(r.x,True);report=dict(f);report.update(status='PRIVATE_EXACT_POLYGON_DEPTH_SETTLE_REQUIRES_SAVED_REVIEW',parent_candidate=a.candidate,centers=(centers+delta[:,None]*view).tolist(),depth_shift=delta.tolist(),cached_ring_segments=48,objective=float(np.square(r.fun).sum()),settled_pair_gaps=[dict(pair=[i,j],gap=float(g),support=bool(s))for (i,j,o,t,s),g in zip(cached,gaps)]);report.pop('parameters',None);(out/'diagnostic.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'objective':report['objective'],'min_gap':float(gaps.min()),'max_support_gap':max(abs(g)for g,q in zip(gaps,cached)if q[-1]),'depth_shift':delta.tolist()},indent=2))
finally:render_slots.release()

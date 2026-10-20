"""Locate source pixels incompatible with a bounded physical hypothesis set.

Missing pixels are diagnosis only. This never creates or adopts motion.
"""
from pathlib import Path
import argparse,json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.optimize import milp,Bounds,LinearConstraint
from scipy.sparse import coo_matrix
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--input',required=True);args=p.parse_args();sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots
r=json.loads((D/args.input/'report.json').read_text());b=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];motion=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text());P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]])
def mask(i,q):
 v=(np.array(b[i]['vertices'])-b[i]['center'])@np.array(q['rotation']).T+q['center'];xy=v@P.T-[390,441];im=Image.new('1',(256,237));ImageDraw.Draw(im).polygon([tuple(p)for p in xy[ConvexHull(xy).vertices]],fill=1);return np.array(im)
a=np.array(Image.open(D.parent/'state-target-evidence/log-trap/full-motion/003.png'))[:,:,3]>0;prior=np.logical_or.reduce([mask(i,q)for i,q in enumerate(motion['samples'][1]['poses'])]);required=a&prior;masks=np.array([mask(q['body'],q['pose'])for q in r['candidates']]);patterns,counts=np.unique(masks[:,required].T,axis=0,return_counts=True);count=len(masks);n=count+len(patterns);rr=[];cc=[];vv=[];lo=[];hi=[]
def row(ids,vals,l,h):
 rr.extend([len(lo)]*len(ids));cc.extend(ids);vv.extend(vals);lo.append(l);hi.append(h)
for body in range(10):
 ids=[i for i,q in enumerate(r['candidates'])if q['body']==body];row(ids,[1]*len(ids),1,1)
for i,j in r['incompatible_candidate_pairs']:row([i,j],[1,1],-np.inf,1)
for k,pattern in enumerate(patterns):
 ids=np.flatnonzero(pattern).tolist();row(ids+[count+k],[1]*len(ids)+[1],1,np.inf)
render_slots.acquire(directory=args.shared_pool)
try:
 result=milp(c=np.r_[np.zeros(count),counts],integrality=np.r_[np.ones(count),np.zeros(len(patterns))],bounds=Bounds(np.zeros(n),np.ones(n)),constraints=LinearConstraint(coo_matrix((vv,(rr,cc)),shape=(len(lo),n)).tocsc(),lo,hi),options={'time_limit':120})
 report={'status':'DIAGNOSTIC_ONLY_NO_SOURCE_LOSS_ACCEPTED','solver_status':int(result.status),'message':result.message}
 if result.x is not None:
  ids=np.flatnonzero(result.x[:count]>.5);union=masks[ids].any(0);missing=required&~union;report.update({'missing_prior_native_pixels':int(missing.sum()),'selected_candidate_indices':ids.tolist(),'missing_by_inherited_body':{str(i):int((missing&mask(i,q)).sum())for i,q in enumerate(motion['samples'][1]['poses'])}});Image.fromarray(missing.astype('uint8')*255).save(D/args.input/'diagnostic-uncovered-native.png')
 (D/args.input/'diagnostic-coverage-conflict.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
finally:render_slots.release()

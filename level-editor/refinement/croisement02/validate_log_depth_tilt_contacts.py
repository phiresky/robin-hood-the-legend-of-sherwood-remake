"""Independently recompute bank and pair contacts for two private tilt corrections.

Uses the retained body triangles and world-space bank, not solver histories.
Samples half-ticks; this is not a continuous-collision or saved-model proof.
"""
from pathlib import Path
import argparse,sys,json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation,Slerp
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1'
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B))
import render_slots
from terrain_triangle_clearance import Terrain
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);args=p.parse_args();assert args.shared_pool.is_dir();render_slots.POOL=args.shared_pool
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];old=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text());new=json.loads(json.dumps(old));out=D/'depth-tilt-support-validation-v1';out.mkdir(exist_ok=True)
patches=[(3,2,D/'depth-tilt-tick003-body02-v1/screen-refit.json'),(6,0,D/'depth-tilt-diagnosis-v1/screen-refit.json')]
for tick,index,path in patches:
 best=json.loads(path.read_text())['best'];assert best['lost_prior_native_pixels']==0;row=new['samples'][tick//3]['poses'][index];row.update(center=best['center'],rotation=best['rotation']);row['private_depth_tilt']={'angle':best['angle'],'native_refit':best['native_refit'],'evidence_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
assert new['samples'][0]==old['samples'][0] and new['samples'][-1]==old['samples'][-1]
new['status']='PRIVATE_TWO_SUPPORT_CORRECTIONS_NOT_QUALIFIED_MOTION';(out/'motion.json').write_text(json.dumps(new,indent=2)+'\n')
terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles'])
def unique(v):
 v=v[np.linalg.norm(v,axis=1)>1e-10];v=v/np.linalg.norm(v,axis=1)[:,None];sign=np.array([1 if row[np.flatnonzero(abs(row)>1e-10)[0]]>0 else -1 for row in v]);v=v*sign[:,None];_,indices=np.unique(np.round(v,10),axis=0,return_index=True);return v[indices]
def shape(v):
 h=ConvexHull(v);t=v[h.simplices];return {'v':v,'normals':unique(h.equations[:,:3]),'edges':unique(np.concatenate([t[:,1]-t[:,0],t[:,2]-t[:,1],t[:,0]-t[:,2]]))}
def gap(a,b):
 cross=np.cross(a['edges'][:,None],b['edges'][None,:]).reshape(-1,3);axes=unique(np.concatenate([a['normals'],b['normals'],cross]));x=a['v']@axes.T;y=b['v']@axes.T;return float(np.maximum(x.min(0)-y.max(0),y.min(0)-x.max(0)).max())
def vertices(doc,tick):
 lo=int(tick//3);hi=min(lo+1,len(doc['samples'])-1);u=(tick-lo*3)/3;result=[]
 for i,b in enumerate(base):
  a=doc['samples'][lo]['poses'][i];z=doc['samples'][hi]['poses'][i];center=(1-u)*np.array(a['center'])+u*np.array(z['center']);rot=Slerp([0,1],Rotation.from_matrix([a['rotation'],z['rotation']]))([u]).as_matrix()[0];result.append((np.array(b['vertices'])-b['center'])@rot.T+center)
 return result
rows=[];comparisons=[];render_slots.acquire()
try:
 for tick in np.arange(0,9.001,.5):
  v=vertices(new,float(tick));shapes=[shape(x)for x in v];pairs=[]
  for i in range(10):
   for j in range(i):
    if i not in (0,2) and j not in (0,2):continue
    pairs.append({'pair':[j,i],'gap':gap(shapes[j],shapes[i])})
  row={'tick':float(tick),'changed_body_bank':[{'body':i,'clearance':terrain.clearance(v[i],base[i]['triangles'])}for i in (0,2)],'changed_body_pairs':pairs};rows.append(row)
  if tick in (3,6):
   prior=[shape(x)for x in vertices(old,float(tick))];comparisons.append({'tick':int(tick),'pairs':[dict(r,before=gap(prior[r['pair'][0]],prior[r['pair'][1]]))for r in pairs]})
  (out/'progress.json').write_text(json.dumps({'last_tick':float(tick)},indent=2)+'\n');print('sample',tick,'bank',min(r['clearance']for r in row['changed_body_bank']),'pair',min(r['gap']for r in pairs),flush=True)
 angular=[]
 for i in (0,2):
  for k in range(3):
   def delta(doc):
    a=np.array(doc['samples'][k]['poses'][i]['rotation']);b=np.array(doc['samples'][k+1]['poses'][i]['rotation']);return float(np.rad2deg(Rotation.from_matrix(b@a.T).magnitude()))
   angular.append({'body':i,'interval':[k*3,(k+1)*3],'before_degrees':delta(old),'after_degrees':delta(new)})
 report={'status':'PRIVATE_SAMPLED_DIAGNOSTIC','endpoint_samples_identical':True,'motion_sha256':hashlib.sha256((out/'motion.json').read_bytes()).hexdigest(),'rows':rows,'pair_before_after':comparisons,'angular_steps':angular,'limitations':['Only changed body contacts sampled; other inherited contacts still require correction.','Half-tick SLERP/linear trajectory is a private hypothesis, not verified runtime interpolation.','No final saved mesh, per-log texture/ownership, neighboring assets or continuous collision proof.']};(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print('completed',out/'report.json')
finally:render_slots.release()

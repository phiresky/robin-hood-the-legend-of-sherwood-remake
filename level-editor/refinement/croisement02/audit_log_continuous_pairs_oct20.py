"""Certify rigid-body separation over interpolation intervals with rotation bounds."""
from pathlib import Path
import json,sys,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/sys.argv[1];motion=json.loads((O/'motion.json').read_text());source=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in source['custom_vertices']];hulls=[ConvexHull(v)for v in local];radius=np.array([np.linalg.norm(v,axis=1).max()for v in local]);edges=[]
for v,h in zip(local,hulls):
 e=np.array([v[b]-v[a]for face in h.simplices for a,b in zip(face,np.roll(face,1))]);e=e[np.linalg.norm(e,axis=1)>1e-10];e/=np.linalg.norm(e,axis=1)[:,None];edges.append(np.unique(np.round(e,10),axis=0))
TOL=1e-5;MAX_DEPTH=14

def state(a,b,u):
 result=[]
 for pa,pb in zip(a,b):
  ra=np.array(pa['rotation']);rb=np.array(pb['rotation']);r=ra@Rotation.from_rotvec(Rotation.from_matrix(ra.T@rb).as_rotvec()*u).as_matrix();c=np.array(pa['center'])*(1-u)+np.array(pb['center'])*u;result.append((r,c))
 return result

def geometry(states):return [v@r.T+c for v,(r,c)in zip(local,states)]

def interval_pair(i,j,left,right,vl,vr,depth=0):
 angles=[np.linalg.norm(Rotation.from_matrix(left[k][0].T@right[k][0]).as_rotvec())for k in (i,j)];error=[radius[k]*angle**2/8 for k,angle in zip((i,j),angles)]
 # Linear center motion plus slerp rotation deviates from each vertex chord by
 # at most radius * angle² / 8. Endpoint hulls expanded by that bound contain
 # every instantaneous solid, independently of interpolation sampling density.
 li=np.minimum(vl[i].min(0),vr[i].min(0))-error[0];hi=np.maximum(vl[i].max(0),vr[i].max(0))+error[0];lj=np.minimum(vl[j].min(0),vr[j].min(0))-error[1];hj=np.maximum(vl[j].max(0),vr[j].max(0))+error[1]
 if np.any(li>=hj-TOL)or np.any(lj>=hi-TOL):return True,depth,None
 axes=np.concatenate([hulls[k].equations[:,:3]@s[k][0].T for s in (left,right)for k in (i,j)]+[np.eye(3)]);direction=((vl[i].mean(0)+vr[i].mean(0))-(vl[j].mean(0)+vr[j].mean(0)))@axes.T;axes=np.where((direction>=0)[:,None],axes,-axes)
 def gap(axes):return np.minimum((vl[i]@axes.T).min(0)-(vl[j]@axes.T).max(0),(vr[i]@axes.T).min(0)-(vr[j]@axes.T).max(0))-sum(error)
 bound=float(gap(axes).max())
 if bound>=-TOL:return True,depth,None
 # Edge-cross-edge axes cover skewed cylinder hull contacts as well.
 ea=edges[i]@left[i][0].T;eb=edges[j]@left[j][0].T;cross=np.cross(ea[:,None,:],eb[None,:,:]).reshape(-1,3);length=np.linalg.norm(cross,axis=1);cross=cross[length>1e-7]/length[length>1e-7,None];direction=(vl[i].mean(0)-vl[j].mean(0))@cross.T;cross=np.where((direction>=0)[:,None],cross,-cross)
 if len(cross):bound=max(bound,float(gap(cross).max()))
 if bound>=-TOL:return True,depth,None
 if depth>=MAX_DEPTH:return False,depth,{'pair':[j,i],'conservative_gap':bound,'rotation_deviation_bounds':error}
 middle=[]
 for (ra,ca),(rb,cb)in zip(left,right):middle.append((ra@Rotation.from_rotvec(Rotation.from_matrix(ra.T@rb).as_rotvec()*.5).as_matrix(),(ca+cb)/2))
 vm=geometry(middle);one=interval_pair(i,j,left,middle,vl,vm,depth+1)
 if not one[0]:return one
 two=interval_pair(i,j,middle,right,vm,vr,depth+1);return two[0],max(one[1],two[1]),two[2]
rows=[]
for a,b in zip(motion['samples'],motion['samples'][1:]):
 left=state(a['poses'],b['poses'],0);right=state(a['poses'],b['poses'],1);vl=geometry(left);vr=geometry(right);failed=[];max_depth=0
 for i in range(18):
  for j in range(i):
   passed,depth,detail=interval_pair(i,j,left,right,vl,vr);max_depth=max(max_depth,depth)
   if not passed:failed.append(detail)
 row={'start_tick':a['tick'],'end_tick':b['tick'],'max_subdivision_depth':max_depth,'uncertified_pairs':failed};rows.append(row);print(a['tick'],b['tick'],'uncertified',len(failed),'depth',max_depth,flush=True)
 if failed:break
report={'status':'CONTINUOUS_PAIR_SEPARATION_CERTIFIED'if len(rows)==len(motion['samples'])-1 and not any(r['uncertified_pairs']for r in rows)else'CONTINUOUS_PAIR_CERTIFICATE_INCOMPLETE','motion_sha256':hashlib.sha256((O/'motion.json').read_bytes()).hexdigest(),'tolerance_source_units':TOL,'rows':rows,'method':'Common separating axes over endpoint vertex hulls plus radius*angle²/8 conservative slerp deviation. Adaptive subdivision retains a bound over the entire interval.','limitations':['Applies to linear center interpolation and shortest-path quaternion interpolation.','Terrain and foreground clearance are separate checks.','An uncertified interval is inconclusive; it can indicate either collision or a conservative bound.']};(O/'continuous-pair-audit.json').write_text(json.dumps(report,indent=2)+'\n')

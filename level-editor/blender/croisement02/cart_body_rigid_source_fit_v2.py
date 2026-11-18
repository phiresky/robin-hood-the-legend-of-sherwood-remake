"""Fit visible body landmark motion before separating fracture pieces; retain residuals."""
from pathlib import Path
import json,math
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[3];B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'body-rigid-source-fit-v2';O.mkdir(exist_ok=False);binding=json.loads((B/'body-landmark-world-points-v1/report.json').read_text());source=json.loads((B/'breakup-adaptive-landmarks-v2/report.json').read_text());world={r['name']:np.array(r['hits'][0][2])for r in binding['records']if r['hits']and r['name'].startswith('roof_')and r['hits'][0][1]=='Surveyed closed barrel canopy'};center=np.mean(list(world.values()),axis=0);s=math.sin(math.radians(35));c=math.cos(math.radians(35));P=np.array([[1,0,0],[0,-s,-c]]);previous=np.zeros(5);records=[]
for row in source['records']:
 accepted=[p for p in row['points']if p['accepted']and p['name']in world]
 if len(accepted)<3:
  records.append({'tick':row['tick'],'status':'INSUFFICIENT_INDEPENDENT_FEATURES','count':len(accepted)});continue
 xyz=np.array([world[p['name']]-center for p in accepted]);target=np.array([p['source_pixel']for p in accepted])+.5
 def projected(q):return (Rotation.from_rotvec(q[:3]).apply(xyz)+center)@P.T+q[3:]
 def residual(q):return np.concatenate(((projected(q)-target).ravel(),.01*(q[:3]-previous[:3])))
 if row['tick']==60:q=np.zeros(5)
 else:q=least_squares(residual,previous,xtol=1e-10,ftol=1e-10,gtol=1e-10,max_nfev=300).x
 err=projected(q)-target;records.append({'tick':row['tick'],'status':'PRIVATE_RIGID_FIT','features':[p['name']for p in accepted],'rotation_vector':q[:3].tolist(),'screen_translation':q[3:].tolist(),'source_errors':err.tolist(),'rms':float(np.sqrt(np.mean(err**2))),'maximum_pixel_error':float(np.max(np.linalg.norm(err,axis=1)))});previous=q
(O/'report.json').write_text(json.dumps({'status':'PRIVATE_BODY_POSE_SOURCE_FIT_DEPTH_UNRESOLVED','pivot_world':center.tolist(),'records':records,'limits':['Rigid fit uses sourcefeature hypotheses; small residual does not prove identity across repeating cloth stripes.','Screen translation has undetermined camera-depth component; ground/axle contact must select physical depth.','Three surviving features constrain early breakup only; after74 underdetermined, no fabricated solvedposes.','No approved geometry, timing or animations modified.']},indent=2)+'\n')

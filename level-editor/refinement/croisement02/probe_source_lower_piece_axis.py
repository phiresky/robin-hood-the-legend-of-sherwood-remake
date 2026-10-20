"""Measure a separate lower-left piece's source direction and real support together."""
from pathlib import Path
import argparse,json,sys,ast
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);p.add_argument('--shared-pool',required=True);a=p.parse_args();out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'report.json').exists()
f=json.loads((D/a.candidate/'fit.json').read_text());v=[np.array(q)for q in f['custom_vertices']];base=json.loads((D/'source-independent-source-safe-bark-v20/fit.json').read_text());pivot=np.array(base['centers'][0])-np.array(base['axes'][0])*base['lengths'][0]/2
S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);src=Image.open(D/'static-ready-source-oct20-v1/static-ready-crop.png');known=np.array(src)[:,:,3]>0;xx,yy=np.meshgrid(np.arange(src.width)+390.5,np.arange(src.height)+441.5);points=np.stack([xx.ravel(),yy.ravel()],axis=1)
def mask(body):
 xy=body@P.T;eq=ConvexHull(xy).equations;lo=xy.min(0);hi=xy.max(0);select=np.flatnonzero(np.all((points>=lo)&(points<=hi),axis=1));m=np.zeros(len(points),bool);m[select]=np.all(points[select]@eq[:,:2].T+eq[:,2]<=1e-8,axis=1);return m.reshape(known.shape)
background=np.zeros(known.shape,bool)
for body in v[:15]:background|=mask(body)
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=a.shared_pool)
try:
 other=[shape(x)for x in v[:15]];rows=[]
 for deg in range(-2,13):
  theta=np.deg2rad(deg);rot=np.array([[np.cos(theta),0,-np.sin(theta)],[0,1,0],[np.sin(theta),0,np.cos(theta)]]);body=(v[15]-pivot)@rot.T+pivot;m=background|mask(body);sh=shape(body);pairs=[gap(sh,q)for q in other];row={'yaw_change_degrees':deg,'missing':int((known&~m).sum()),'extra':int((m&~known).sum()),'support5_gap':pairs[5],'minimum_pair_gap':min(pairs),'ground_y_unchanged':bool(np.max(abs(body[:,1]-v[15][:,1]))<1e-10)};rows.append(row);print(json.dumps(row),flush=True)
 (out/'report.json').write_text(json.dumps({'status':'PRIVATE_SOURCE_DIRECTION_AND_CONTACT_DIAGNOSTIC','pivot':pivot.tolist(),'rows':rows,'limits':['Simple independent piece yaw about retained far end; not a final source fit.','True convex pair clearances recorded, not relaxed or treated as approval.','No texture, motion or canonical edits.']},indent=2)+'\n')
finally:render_slots.release()

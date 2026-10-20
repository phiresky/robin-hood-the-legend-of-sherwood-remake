"""Apply source-supported separate-piece yaw and a broad physical bark contact."""
from pathlib import Path
import json,argparse,sys,ast,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import minimize,LinearConstraint
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);p.add_argument('--yaw',type=float,required=True);p.add_argument('--shared-pool',required=True);a=p.parse_args();out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'fit.json').exists();f=json.loads((D/a.candidate/'fit.json').read_text());vertices=[np.array(q)for q in f['custom_vertices']];base=json.loads((D/'source-independent-source-safe-bark-v20/fit.json').read_text());pivot=np.array(base['centers'][0])-np.array(base['axes'][0])*base['lengths'][0]/2;theta=np.deg2rad(a.yaw);rot=np.array([[np.cos(theta),0,-np.sin(theta)],[0,1,0],[np.sin(theta),0,np.cos(theta)]])
vertices[15]=(vertices[15]-pivot)@rot.T+pivot;f['centers'][15]=((np.array(f['centers'][15])-pivot)@rot.T+pivot).tolist();f['axes'][15]=(np.array(f['axes'][15])@rot.T).tolist()
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
recipe=Path(__file__).with_name('shape_source_log_contacts.py');s=recipe.read_text();snippet=s[s.index('S=np.sin'):s.index('render_slots.acquire(directory=a.shared_pool)')];exec(compile(snippet,str(recipe),'exec'))
sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=a.shared_pool)
try:
 change=shared_contact(15,5);f['custom_vertices']=[v.tolist()for v in vertices];f['local_contact_changes'].append(change);f['independent_lower_piece_axis']={'yaw_change_degrees':a.yaw,'pivot':pivot.tolist(),'source':'Separate lower-left shaft outline and axis diagnostic V26; medial texture line is not forced into an exact cylinder axis.'};f['parent_candidate']=a.candidate;f['status']='PRIVATE_SOURCE_DIRECTION_WITH_BARK_CONTACT_REQUIRES_SAVED_REVIEW';(out/'fit.json').write_text(json.dumps(f,indent=2)+'\n');print(json.dumps(change,indent=2))
except Exception as e:
 (out/'failure.json').write_text(json.dumps({'error':str(e)},indent=2)+'\n');raise
finally:render_slots.release()

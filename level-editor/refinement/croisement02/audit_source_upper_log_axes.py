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
 for c,axis,length in zip(f['centers'],f['axes'],f['lengths']):
  c=np.array(c);axis=np.array(axis);u=np.cross(axis,[0,1,0]);u/=np.linalg.norm(u);v=np.cross(u,axis);ring=f['radius']*(np.cos(theta)[:,None]*u+np.sin(theta)[:,None]*v)
  shapes.append(shape(np.concatenate([c-axis*length/2+ring,c+axis*length/2+ring])))
 rows=[]
 for q in f['pair_gaps']:
  i,j=q['pair'];rows.append(dict(pair=[i,j],flat_cylinder_gap=gap(shapes[i],shapes[j]),capsule_gap=q['capsule_gap']))
 supports={tuple(sorted(s))for s in f['support_pairs']};report=dict(status='PRIVATE_FLAT_CYLINDER_DIAGNOSTIC',ring_segments=48,rows=rows,support_rows=[q for q in rows if tuple(sorted(q['pair']))in supports],limits=['Analytic geometry diagnostic, not saved model proof.','No source first-hit qualification or approval.']);(out/'flat-cylinder-check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'minimum_gap':min(q['flat_cylinder_gap']for q in rows),'support_rows':report['support_rows']},indent=2))
finally:render_slots.release()

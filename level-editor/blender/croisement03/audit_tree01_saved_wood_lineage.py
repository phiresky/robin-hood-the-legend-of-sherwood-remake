"""Compare current saved wood to later source-traced CPU geometry without edits."""
import json,sys,hashlib
from pathlib import Path
import bpy,numpy as np
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release
model,geometry,output,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not output.exists();pins={str(p):hashlib.sha256(p.read_bytes()).hexdigest()for p in [model,geometry]}
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3
 for p,h in pins.items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));bpy.context.view_layer.update();data=json.loads(geometry.read_text());rows=[]
 for part in data['parts']:
  key=part['source_obstacle_context'];o=bpy.data.objects.get(f'Provisional Tree01 wood {key}');assert o is not None,key
  actual=np.array([list(o.matrix_world@v.co)for v in o.data.vertices]);expected=np.array(part['vertices']);faces=[list(f.vertices)for f in o.data.polygons];same_shape=actual.shape==expected.shape;error=float(np.max(abs(actual-expected)))if same_shape else None
  rows.append({'object':o.name,'source_contexts':part.get('source_contexts',[key]),'saved_vertices_faces':[len(actual),len(faces)],'candidate_vertices_faces':[len(expected),len(part['faces'])],'ordered_vertex_max_error':error,'ordered_faces_equal':faces==part['faces'],'saved_bounds':[actual.min(0).tolist(),actual.max(0).tolist()],'candidate_bounds':[expected.min(0).tolist(),expected.max(0).tolist()]})
 report={'status':'MATCH'if all(r['ordered_vertex_max_error']is not None and r['ordered_vertex_max_error']<1e-4 and r['ordered_faces_equal']for r in rows)else'SAVED_CPU_GEOMETRY_DIVERGENCE','pins':pins,'rows':rows,'scope':'Ordered topology and world vertices only; different ordering is not automatically missing geometry. No changes made.'};output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
finally:release()

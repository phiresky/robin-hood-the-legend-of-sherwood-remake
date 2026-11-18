"""Independently reopen candidates to verify retained mesh arrays and source key poses."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);p.add_argument('--candidate-dir',required=True);p.add_argument('--expected-initial-seam',action='store_true');a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/a.candidate_dir;assert O.resolve().is_relative_to(B.resolve());acquire(directory=a.pool)
try:
 import bpy,numpy as np
 d=json.loads((B/'axle-motion-v3/report.json').read_text());names=[f'Wheel {part} {axle} {side}'for axle in[0,76]for side in[-1,1]for part in['rim','hub and spokes']]+list(d['parts'].values());snapshots={};signatures={};vertices={}
 def signature(obj):
  mesh=obj.data;positions=np.empty(len(mesh.vertices)*3,dtype=np.float32);mesh.vertices.foreach_get('co',positions);indices=np.empty(len(mesh.loops),dtype=np.int32);mesh.loops.foreach_get('vertex_index',indices);counts=np.empty(len(mesh.polygons),dtype=np.int32);mesh.polygons.foreach_get('loop_total',counts);h=hashlib.sha256(positions.tobytes()+indices.tobytes()+counts.tobytes())
  for layer in mesh.uv_layers:
   uv=np.empty(len(layer.data)*2,dtype=np.float32);layer.data.foreach_get('uv',uv);h.update(layer.name.encode()+uv.tobytes())
  h.update(json.dumps([slot.material.name if slot.material else None for slot in obj.material_slots]).encode());return h.hexdigest(),positions.reshape(-1,3).astype(float)
 bpy.ops.wm.open_mainfile(filepath=str(B/'front-global-plane-running-gear-v1/candidate.blend'));scene=bpy.context.scene
 for name in names:signatures[name],vertices[name]=signature(scene.objects[name])
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();snapshots[tick]={name:np.array(scene.objects[name].matrix_world)for name in names}
 if a.expected_initial_seam:
  proposal=json.loads((B/'running-gear-source-frames-oct21-v2/packet.json').read_text())['initial_far_fragment_alignment_proposal'];snapshots[60][d['parts']['Front axle / far remaining segment']]=np.array(proposal['proposed_world_matrix_column_major']).reshape(4,4).T
 bpy.ops.wm.open_mainfile(filepath=str(O/'candidate.blend'));scene=bpy.context.scene;changes=[name for name in names if signature(scene.objects[name])[0]!=signatures[name]];maximum=0;worst=None
 for tick,parts in snapshots.items():
  scene.frame_set(tick+1);bpy.context.view_layer.update()
  for name,baseline in parts.items():
   delta=np.array(scene.objects[name].matrix_world)-baseline;error=float(np.linalg.norm(vertices[name]@delta[:3,:3].T+delta[:3,3],axis=1).max())
   if error>maximum:maximum=error;worst={'tick':tick,'name':name}
 result={'expected_initial_seam_correction':a.expected_initial_seam,'mesh_count':len(names),'changed_mesh_uv_material_arrays':changes,'maximum_source_key_world_vertex_error':maximum,'worst':worst,'passed':not changes and maximum<.002,'limits':['Checks exact retained arrays and forty source key poses; not interpolation contacts, actual-loader appearance, or whole-body integration.']};(O/'preservation-audit.json').write_text(json.dumps(result,indent=2)+'\n');print(result);assert result['passed']
finally:release()

"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=B/rel/'model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='d871227729c59c978bcf121c1a07852c46ddfc52875bff3aaeb92af752d12bab'
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])

rows=[]
for obj in objects:
 row={'object':obj.name,'uv_layers':[u.name for u in obj.data.uv_layers],'active_uv':obj.data.uv_layers.active.name,'materials':[]}
 for mat in obj.data.materials:
  if not mat:continue
  nodes=[]
  for n in mat.node_tree.nodes:
   d={'name':n.name,'type':n.type}
   if n.type=='UVMAP':d['uv_map']=n.uv_map
   if n.type=='TEX_IMAGE' and n.image:d.update(image=n.image.name,size=list(n.image.size),interpolation=n.interpolation,extension=n.extension)
   nodes.append(d)
  row['materials'].append({'name':mat.name,'properties':dict(mat.items()),'nodes':nodes,'links':[[l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name]for l in mat.node_tree.links]})
 rows.append(row)
(P/'shader-diagnosis-oct20-v1.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(rows))

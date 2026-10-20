"""Inventory saved source material programs before runtime consolidation."""
import sys,json,hashlib,shutil
from pathlib import Path
import bpy
model,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
assert not out.exists();mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;acquire(directory=pool)
try:
 bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));rows=[]
 for o in bpy.context.scene.objects:
  if o.type!='MESH' or not o.name.startswith('Provisional Tree01 wood'):continue
  used={p.material_index for p in o.data.polygons};mats=[]
  for i in sorted(used):
   m=o.data.materials[i];nodes=[]
   for n in m.node_tree.nodes:
    row={'name':n.name,'type':n.type,'inputs':{x.name:list(x.default_value)if hasattr(x.default_value,'__len__')and not isinstance(x.default_value,str)else x.default_value for x in n.inputs if not x.is_linked and hasattr(x,'default_value')}}
    if n.type=='TEX_IMAGE':row.update(image=n.image.name if n.image else None,size=list(n.image.size)if n.image else None,interpolation=n.interpolation,extension=n.extension)
    if n.type=='UVMAP':row['uv_map']=n.uv_map
    nodes.append(row)
   mats.append({'index':i,'name':m.name,'faces':[p.index for p in o.data.polygons if p.material_index==i],'nodes':nodes,'links':[[l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name]for l in m.node_tree.links]})
  rows.append({'object':o.name,'uvs':[u.name for u in o.data.uv_layers],'active':o.data.uv_layers.active.name if o.data.uv_layers.active else None,'render':[u.name for u in o.data.uv_layers if u.active_render],'materials':mats})
 out.parent.mkdir(exist_ok=True);out.write_text(json.dumps({'model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'objects':rows},indent=2)+'\n');print(str(out))
finally:release()

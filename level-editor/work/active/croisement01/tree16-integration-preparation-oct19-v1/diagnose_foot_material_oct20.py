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

from collections import Counter
import numpy as np
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood');rows=[]
for mat in wood.data.materials:
 if not mat:continue
 row={'material':mat.name,'nodes':[]}
 if mat.use_nodes:
  for node in mat.node_tree.nodes:
   item={'name':node.name,'type':node.type}
   if node.type=='TEX_IMAGE' and node.image:
    im=node.image;item.update(image=im.name,filepath=im.filepath,size=list(im.size),interpolation=node.interpolation,extension=node.extension,packed=bool(im.packed_file))
    if im.packed_file:item['packed_sha256']=hashlib.sha256(im.packed_file.data).hexdigest()
    w,h=im.size;a=np.empty(w*h*4,np.float32);im.pixels.foreach_get(a);a=a.reshape(h,w,4);uv=wood.data.uv_layers.active;sampled=[]
    for face in wood.data.polygons:
     if wood.data.materials[face.material_index]!=mat:continue
     if min((wood.matrix_world@wood.data.vertices[i].co).z for i in face.vertices)>8:continue
     for li in face.loop_indices:
      u,v=uv.data[li].uv;x=max(0,min(w-1,int(u*w)));y=max(0,min(h-1,int(v*h)));sampled.append(tuple(float(c)for c in a[y,x,:3]))
    item['near_foot_most_common_RGB']=Counter(sampled).most_common(12);item['near_foot_corner_samples']=len(sampled)
   row['nodes'].append(item)
 rows.append(row)
(P/'foot-material-diagnosis-oct20-v1.json').write_text(json.dumps({'model_sha256':sha(model),'materials':rows,'geometry_changed':False},indent=2)+'\n');print(json.dumps(rows))

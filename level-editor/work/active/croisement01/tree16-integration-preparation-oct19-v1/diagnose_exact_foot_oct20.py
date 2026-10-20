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

import numpy as np
from collections import Counter
f=P.parent/'tree16-foot-provenance-input-oct20-v1/1f761fdd8845cbbb49ba.npz'
assert sha(f)=='5375fe110b365db3d2e614de7280005d2f6fe909643062c0f0f4165647097a32'
ownership=np.load(f)['ownership']
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood')
mat=next(m for m in wood.data.materials if m and m.name=='Tree16 source-fitted wood / owned exterior')
tex=next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE')
assert tex.inputs['Vector'].is_linked
uvnode=tex.inputs['Vector'].links[0].from_node;assert uvnode.type=='UVMAP'
uv=wood.data.uv_layers[uvnode.uv_map]
im=tex.image;w,h=im.size;assert ownership.shape==(h,w)
a=np.empty(w*h*4,np.float32);im.pixels.foreach_get(a);a=a.reshape(h,w,4)
wood.data.calc_loop_triangles();samples=[]
for tri in wood.data.loop_triangles:
 if wood.data.materials[tri.material_index]!=mat:continue
 ps=[wood.matrix_world@wood.data.vertices[i].co for i in tri.vertices]
 if not min(v.z for v in ps)<0<max(v.z for v in ps):continue
 uvs=[uv.data[i].uv.copy()for i in tri.loops]
 for j in range(3):
  k=(j+1)%3
  if ps[j].z*ps[k].z>=0:continue
  t=-ps[j].z/(ps[k].z-ps[j].z);q=uvs[j].lerp(uvs[k],t);pt=ps[j].lerp(ps[k],t)
  x=min(w-1,max(0,int(q.x*w)));y=min(h-1,max(0,int(q.y*h)))
  taps=[]
  for xx in (int(np.floor(q.x*w-.5)),int(np.floor(q.x*w-.5))+1):
   for yy in (int(np.floor(q.y*h-.5)),int(np.floor(q.y*h-.5))+1):
    xx%=w;yy%=h;taps.append({'xy':[xx,yy],'rgb':a[yy,xx,:3].tolist(),'ownership_row_direct':int(ownership[yy,xx]),'ownership_row_flipped':int(ownership[h-1-yy,xx])})
  samples.append({'world':list(pt),'uv':list(q),'pixel':[x,y],'rgb':a[y,x,:3].tolist(),'linear_taps':taps})
report={'model_sha256':sha(model),'image_packed_sha256':hashlib.sha256(im.packed_file.data).hexdigest(),'explicit_uv':uvnode.uv_map,'active_uv':wood.data.uv_layers.active.name,'sample_count':len(samples),'note':'Both ownership row orientations reported pending producer convention verification; no edits. RGB stored linear.', 'samples':samples}
(P/'foot-exact-uv-oct20-v1.json').write_text(json.dumps(report,indent=2)+'\n');print('EXACT_UV_FOOT_SAMPLES',len(samples),uvnode.uv_map)

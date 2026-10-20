"""Verify imported runtime triangles and exact approved samples before visual review."""
import sys,json,hashlib,shutil,io
from pathlib import Path
import bpy,numpy as np
from PIL import Image
from mathutils import Vector
from mathutils.geometry import barycentric_transform
from mathutils.bvhtree import BVHTree
packet,proofpath,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();r=json.loads((packet/'receipt.json').read_text());proof=json.loads(proofpath.read_text());model=packet/'worker.blend';glb=packet/'tree01-approved147-wood.glb';assert sha(model)==r['saved_model_sha256']and sha(glb)==r['glb_sha256'];assert not out.exists();names={x['object']for x in r['materials']}
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(out.parent).free>=10*1024**3
def tris(o):
 o.data.calc_loop_triangles();return sorted(tuple(sorted(tuple(round(v,4)for v in o.matrix_world@o.data.vertices[i].co)for i in t.vertices))for t in o.data.loop_triangles)
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));bpy.context.view_layer.update();before={n:tris(bpy.data.objects[n])for n in names}
 for n in names:bpy.data.objects.remove(bpy.data.objects[n],do_unlink=True)
 bpy.ops.import_scene.gltf(filepath=str(glb.resolve()));bpy.context.view_layer.update();rows=[]
 for n in names:
  o=bpy.data.objects[n];assert before[n]==tris(o),n;v=[o.matrix_world@p.co for p in o.data.vertices];t=list(o.data.loop_triangles);rows.append((o,v,t,BVHTree.FromPolygons(v,[list(x.vertices)for x in t],all_triangles=True)))
 ray=Vector((0,-__import__('math').cos(__import__('math').radians(35)),__import__('math').sin(__import__('math').radians(35))));checked=[]
 for sample in proof['samples']:
  origin=Vector(sample['world'])+ray*5000;hits=[]
  for o,v,t,bvh in rows:
   p,n,f,d=bvh.ray_cast(origin,-ray)
   if p is not None:hits.append((d,o,v,t[f],p))
  _,o,v,t,p=min(hits,key=lambda x:x[0]);assert o.name==sample['receiver'];mat=o.data.materials[o.data.polygons[t.polygon_index].material_index];bs=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
  def texfrom(socket):
   found=[]
   def visit(s):
    for l in s.links:
     n=l.from_node
     if n.type=='TEX_IMAGE':found.append(n)
     else:
      for i in n.inputs:
       if i.is_linked:visit(i)
   visit(socket);assert len(found)==1;return found[0]
  tex=texfrom(bs.inputs['Emission Color']);uvnode=tex.inputs['Vector'].links[0].from_node;assert uvnode.type=='UVMAP';uv=o.data.uv_layers[uvnode.uv_map];coord=barycentric_transform(p,*[v[i]for i in t.vertices],*[Vector((*uv.data[i].uv,0))for i in t.loops]);im=np.array(Image.open(io.BytesIO(bytes(tex.image.packed_file.data))).convert('RGBA'));x,y=int(coord.x*im.shape[1]),int((1-coord.y)*im.shape[0]);assert 0<=x<im.shape[1]and 0<=y<im.shape[0];assert im[y,x].tolist()==sample['source_rgba'],(sample,im[y,x].tolist());checked.append(sample['source'])
 out.mkdir();saved=out/'worker.blend';bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(saved.resolve()));(out/'receipt.json').write_text(json.dumps({'status':'PASS_IMPORTED147_SOURCE_RGBA_AND_SURFACES','glb_sha256':sha(glb),'saved_model_sha256':sha(saved),'samples':len(checked),'world_triangle_precision':.0001,'objects':sorted(names),'limits':['Runtime wood material conversion only','Remaining source ownership and hidden wood appearance incomplete','Saved-model visual comparison pending']},indent=2)+'\n');print('PASS imported147 source RGBA and surfaces')
finally:release()

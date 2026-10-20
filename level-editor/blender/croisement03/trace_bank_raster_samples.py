"""Compare evaluated scene hits with exact material texels at rendered source samples."""
import sys,json,math,io
from pathlib import Path
import bpy,numpy as np
from PIL import Image
from mathutils import Vector
from mathutils.geometry import barycentric_transform
args=sys.argv[sys.argv.index('--')+1:];model,source,render,projection,out,pool=map(Path,args[:6]);all_samples="--all"in args[6:];assert not out.exists();sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'));from render_slots import acquire,release
mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;acquire(directory=pool)
try:
 bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));bpy.context.view_layer.update();scene=bpy.context.scene;deps=bpy.context.evaluated_depsgraph_get();p=json.loads(projection.read_text());xy=[r[:2]for r in p['protected_firsthits']]+p['accepted_pixels'];s=np.array(Image.open(source).convert('RGBA'));r=np.array(Image.open(render).convert('RGBA'));chosen=[(x,y)for x,y in xy if max(abs(s[y,x,:3].astype(int)-r[y,x,:3]))>40][:100]if not all_samples else xy;S=math.sin(math.radians(35));C=math.cos(math.radians(35));ray=Vector((0,-C,S));rows=[];images={};tri_cache={}
 for x,y in chosen:
  hit,loc,n,face,obj,matrix=scene.ray_cast(deps,Vector((x+.5,-(y+.5)/S,0))+ray*5000,-ray)
  if not hit:
   rows.append({'xy':[x,y],'object':None,'error':'NO_EVALUATED_RECEIVER','source':s[y,x].tolist()});continue
  obj.data.calc_loop_triangles();poly=obj.data.polygons[face];mat=obj.data.materials[poly.material_index];tex=next((n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE'),None);row={'xy':[x,y],'object':obj.name,'polygon':face,'material':mat.name,'source':s[y,x].tolist(),'raster':r[y,x].tolist(),'modifiers':[m.type for m in obj.modifiers],'hide_render':obj.hide_render}
  if tex:
   if tex.image.name not in images:images[tex.image.name]=np.array(Image.open(io.BytesIO(bytes(tex.image.packed_file.data))).convert('RGBA'))
   # Select triangle by point barycentrics, accepting numerical edge tolerance.
   if obj.name not in tri_cache:
    tri_cache[obj.name]={}
    for t in obj.data.loop_triangles:tri_cache[obj.name].setdefault(t.polygon_index,[]).append(t)
   for t in tri_cache[obj.name][face]:
    v=[matrix@obj.data.vertices[i].co for i in t.vertices];w=barycentric_transform(loc,*v,Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1)))
    if min(w)<-1e-4:continue
    uv=barycentric_transform(loc,*v,*[Vector((*obj.data.uv_layers.active.data[i].uv,0))for i in t.loops]);im=images[tex.image.name];tx=math.floor(uv.x*im.shape[1]);ty=math.floor((1-uv.y)*im.shape[0]);row.update(uv=list(uv),texel=[tx,ty],rgba=im[ty,tx].tolist());break
  rows.append(row)
 out.write_text(json.dumps({'samples':rows},indent=2)+'\n');print({'samples':len(rows),'exact_rgba':sum(r.get('rgba')==r['source']for r in rows),'objects':sorted(set(str(r['object'])for r in rows))})
finally:release()

"""Check appended glTF UVs against the actual imported scene and approved cameras."""
import sys,math,json
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
model,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'));from render_slots import acquire,release
assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3;acquire(directory=pool)
try:
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model.resolve()));s=bpy.context.scene;s.render.resolution_x=s.render.resolution_y=512;s.render.resolution_percentage=100;cam=bpy.data.objects.new('check',bpy.data.cameras.new('check'));s.collection.objects.link(cam);cam.data.type='ORTHO';cam.data.ortho_scale=620;s.camera=cam;center=Vector((-28,-15,190));cams=[]
 for i in range(8):
  angle=i*math.pi/4;d=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=center+d*1800;cam.rotation_euler=(-d).to_track_quat('-Z','Y').to_euler();bpy.context.view_layer.update();cams.append(cam.matrix_world.copy())
 rows=[]
 for o in s.objects:
  if o.type!='MESH' or 'static gold lobe'not in o.name:continue
  print({'object':o.name,'uv_layers':[u.name for u in o.data.uv_layers],'materials':[m.name for m in o.data.materials]})
  uv=o.data.uv_layers.get('UVMap.001')
  if not uv:continue
  selected=[f for f in o.data.polygons if 'generated RGB candidate'in o.data.materials[f.material_index].name]
  for f in selected[::max(1,len(selected)//8)][:8]:
   li=f.loop_indices[0];u,v=uv.data[li].uv;v=1-v;view=int(u*4)+4*int(v*2)
   if not 0<=view<8:continue
   cam.matrix_world=cams[view];bpy.context.view_layer.update();co=world_to_camera_view(s,cam,o.matrix_world@o.data.vertices[o.data.loops[li].vertex_index].co);expected=[(view%4+co.x)/4,(view//4+1-co.y)/2];rows.append({'object':o.name,'view':view,'uv':[u,v],'expected':expected,'error_px':float(np.linalg.norm((np.array([u,v])-expected)*[2048,1024]))})
 out.write_text(json.dumps(rows,indent=2)+'\n');print({'samples':len(rows),'max_error':max((r['error_px']for r in rows),default=None)})
finally:release()

"""Measure opaque wood foreground depth from the pinned canonical tree geometry."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
R=Path.cwd();sys.path[:0]=[str(R/'level-editor/refinement')];import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';T=D/'root-native-composition-transfer-oct20-v1/tree30';O=D/'tree30-actual-wood-depth-oct20-v1';O.mkdir(exist_ok=False);manifest=json.loads((T/'manifest.json').read_text());assert all(hashlib.sha256((T/p).read_bytes()).hexdigest()==h for p,h in manifest['pins'].items())
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(T/'3d-assets/croisement02/croisement02-tree-30/model.glb'));bpy.context.view_layer.update();vertices=[];faces=[];names=[];offset=Vector(manifest['descriptor_source_origin_scene'])
 for obj in bpy.data.objects:
  if obj.type!='MESH' or 'wood 116' not in obj.name:continue
  assert all(m is None or not m.get('foliage_physical_opacity') for m in obj.data.materials);start=len(vertices);vertices.extend(obj.matrix_world@v.co+offset for v in obj.data.vertices);faces.extend([[start+i for i in p.vertices]for p in obj.data.polygons]);names.append(obj.name)
 assert names and vertices;bvh=BVHTree.FromPolygons(vertices,faces,all_triangles=False);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));ray=Vector([0,-C,S]);depth=np.full((237,256),-np.inf);hits=0
 for y in range(237):
  for x in range(256):
   base=Vector([390+x+.5,-S*(441+y+.5),-C*(441+y+.5)]);point,normal,index,distance=bvh.ray_cast(base+ray*10000,-ray,20000)
   if point is not None:depth[y,x]=point.dot(ray);hits+=1
 np.savez_compressed(O/'depth.npz',depth=depth);(O/'manifest.json').write_text(json.dumps({'status':'OPAQUE_TREE_WOOD_DEPTH_ONLY','source_tree_pins':manifest['pins'],'source_origin_scene':list(offset),'objects':names,'triangles_or_polygons':len(faces),'native_crop':[390,441,646,678],'pixel_convention':'centers','covered_pixels':hits,'limitations':['Crown intentionally excluded; this gives conservative wood-only occlusion, not full tree rendering.','No native mask is applied. Every recorded depth is a ray hit against actual opaque canonical wood geometry.','Candidate logs must lie behind each measured tree depth for it to occlude them.']},indent=2)+'\n');print('wood depth hits',hits,flush=True)
finally:release()

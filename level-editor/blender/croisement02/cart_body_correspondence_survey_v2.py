"""Pin world-space body and support geometry before assigning fracture correspondence."""
import argparse,json,hashlib,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'body-correspondence-world-survey-v2';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 anchor=json.loads((B/'box-geometry-candidate-v1/manifest.json').read_text())['position'];rows={};s=math.sin(math.radians(35));c=math.cos(math.radians(35))
 for name,path,frame in [('initial60',B/'shared-wheel-approach-v1/candidate.blend',61),('terminal99',B/'box-texture-bake-v8/candidate-ready.blend',None)]:
  bpy.ops.wm.open_mainfile(filepath=str(path));scene=bpy.context.scene
  if frame is not None:scene.frame_set(frame)
  bpy.context.view_layer.update();parts=[]
  for obj in scene.objects:
   if obj.type!='MESH':continue
   points=np.array([list(obj.matrix_world@v.co)for v in obj.data.vertices]);
   if name=='terminal99':points+=np.array([anchor[0],-anchor[2],anchor[1]])
   low=points.min(0);high=points.max(0);center=(low+high)/2;u,sv,vh=np.linalg.svd(points-points.mean(0),full_matrices=False);q=points@vh.T;parts.append({'name':obj.name,'vertex_count':len(points),'polygon_count':len(obj.data.polygons),'world_bounds':[low.tolist(),high.tolist()],'bounds_center_world':center.tolist(),'bounds_center_source':[float(center[0]),float(-center[1]*s-center[2]*c)],'pca_axes_world':vh.tolist(),'pca_extent':np.ptp(q,axis=0).tolist(),'visible_in_saved_scene':not obj.hide_render,'materials':[m.name if m else None for m in obj.data.materials]})
  rows[name]={'coordinate_frame':'source world Blender, terminal saved asset-local plus declared manifest anchor','path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'parts':parts}
 (O/'survey.json').write_text(json.dumps({'status':'WORLD_FRAME_PART_SURVEY_NOT_CORRESPONDENCE_PROOF','states':rows,'limits':['PCA dimensions depend on tessellation and curved surfaces; no same-body claim follows from similar dimensions.','Terminal saved Blender is asset-local; added declared manifest anchor [position.x,-position.z,position.y] to source-world. Initial remains saved source-world.','No component removal or morph is authorized by mesh-count differences.']},indent=2)+'\n')
finally:release()

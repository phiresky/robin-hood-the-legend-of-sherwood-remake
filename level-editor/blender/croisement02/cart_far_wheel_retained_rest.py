"""Search explicit hidden full-size far-wheel rest hypotheses without deleting bodies."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'far-wheel-retained-rest-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-front-assembly-v3-supports/candidate.blend'));scene=bpy.context.scene;initial=set(scene.objects);geometry={};q=Vector((math.sqrt(3)/2,-.5,0)).rotation_difference(Vector((0,-1,0)))
 for axle,radius in[(0,19.72279719558539),(76,22)]:
  objects=[scene.objects[f'Wheel {name} {axle} -1']for name in['rim','hub and spokes']];vv=np.array([list(objects[0].matrix_world@v.co)for v in objects[0].data.vertices]);center=Vector((vv.min(0)+vv.max(0))/2);points=[];faces=[]
  for obj in objects:
   offset=len(points);points.extend([q@(obj.matrix_world@v.co-center)for v in obj.data.vertices]);faces.extend([list(offset+i for i in f.vertices)for f in obj.data.polygons])
  unique=np.unique(np.round(np.array(points),4),axis=0);samples=[Vector(p)for p in unique[::max(1,len(unique)//800)]];geometry[axle]=(radius,points,faces,samples)
 before=set(scene.objects);bpy.ops.import_scene.gltf(filepath=str(B/'box-texture-bake-v8/candidate.glb'));imported=set(scene.objects)-before;anchor=json.loads((B/'box-geometry-candidate-v1/manifest.json').read_text())['position'];translation=Vector((anchor[0],-anchor[2],anchor[1]))
 for obj in imported:
  if obj.parent not in imported:obj.location+=translation
 before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));stumps=set(scene.objects)-before;d=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in d['placements']if p['id']=='croisement02-logging-clearing-stumps');s=math.sin(math.radians(35));c=math.cos(math.radians(35));offset=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 for obj in stumps:
  if obj.parent not in stumps:obj.location+=offset
 bpy.context.view_layer.update();vertices=[];faces=[]
 for obj in imported|stumps:
  if obj.type!='MESH':continue
  off=len(vertices);vertices.extend([obj.matrix_world@v.co for v in obj.data.vertices]);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
 occluder=BVHTree.FromPolygons(vertices,faces);ray=Vector((0,-c,s));
 selected={0:Vector((1280,-505,19.72279719558539)),76:Vector((1340,-495,22))};wheel_trees={};report=[]
 from mathutils import Matrix
 from PIL import Image,ImageDraw
 import hashlib
 for obj in initial:
  if obj.type=='MESH':obj.hide_render=True
 for axle,center in selected.items():
  radius,points,wfaces,samples=geometry[axle];wheel_trees[axle]=BVHTree.FromPolygons([p+center for p in points],wfaces);parts=[scene.objects[f'Wheel {name} {axle} -1']for name in['rim','hub and spokes']];vv=np.array([list(parts[0].matrix_world@v.co)for v in parts[0].data.vertices]);oldcenter=Vector((vv.min(0)+vv.max(0))/2);transform=Matrix.Translation(center)@q.to_matrix().to_4x4()@Matrix.Translation(-oldcenter)
  for obj in parts:obj.matrix_world=transform@obj.matrix_world;obj.hide_render=False
  physical=np.array([list(p+center)for p in points]);mapxy=np.column_stack((physical[:,0],-physical[:,1]*s-physical[:,2]*c));lo=np.floor(mapxy.min(0)).astype(int)-1;hi=np.ceil(mapxy.max(0)).astype(int)+1;counts={}
  for factor in[1,2]:
   total=visible=0
   for yy in range(lo[1]*factor,hi[1]*factor):
    for xx in range(lo[0]*factor,hi[0]*factor):
     x=(xx+.5)/factor;y=(yy+.5)/factor;origin=Vector((x,-y/s,0))+ray*1000;own=wheel_trees[axle].ray_cast(origin,-ray)
     if own[0]is None:continue
     total+=1;hit=occluder.ray_cast(origin,-ray)
     if hit[0]is None or hit[3]>own[3]+.0001:visible+=1
   counts[str(factor)]={'physical_wheel_samples':total,'visible_before_frozen_wreck_and_stumps':visible}
  report.append({'axle':axle,'center_world':list(center),'source_center':[center.x,-center.y*s-center.z*c],'surface_intersections_with_wreck_stumps':len(wheel_trees[axle].overlap(occluder)),'native_visibility':counts,'world_bounds':[physical.min(0).tolist(),physical.max(0).tolist()]})
 bpy.context.view_layer.update();mutual=len(wheel_trees[0].overlap(wheel_trees[76]));scene.render.resolution_x=scene.render.resolution_y=360;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=300;target=Vector((1340,-550,35));sheet=Image.new('RGB',(1080,360),'#122337')
 for i,(label,direction)in enumerate([('native',ray),('rear',Vector((0,c,s))),('overhead',Vector((0,0,1)))]):
  scene.camera.location=target+direction*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),label,fill='white');sheet.paste(im,(i*360,0))
 sheet.save(O/'three-views.png');bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);(O/'report.json').write_text(json.dumps({'status':'PRIVATE_RETAINED_FAR_WHEELS_REST_CANDIDATE','model_sha256':hashlib.sha256((O/'candidate.blend').read_bytes()).hexdigest(),'wheels':report,'mutual_wheel_surface_intersections':mutual,'limits':['Positions inferred in source-hidden space; native artwork does not determine exact far-wheel rest positions.','Full-size original far-wheel geometry and UV retained; sourcebody and stump geometry unchanged.','Native pixel and2x sampling visibility proof only; full containment/actualterrain and continuous trajectory checks remain.','Other two endpoint wheels retain frozen terminal authoring geometry in context, not final combined-wheel integration.','No canonical or timing changes.']},indent=2)+'\n')
finally:release()

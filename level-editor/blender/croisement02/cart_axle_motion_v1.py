"""Keep complementary axle material in an explicit full-interval private rig."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-motion-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from PIL import Image,ImageDraw
 names=['Front axle / near retained segment','Front axle / far remaining segment','Axle 76'];bpy.ops.wm.open_mainfile(filepath=str(B/'axle-fracture-partition-v1/candidate.blend'));bpy.context.view_layer.update();base={n:bpy.data.objects[n].matrix_world.copy()for n in names};local={n:[v.co.copy()for v in bpy.data.objects[n].data.vertices]for n in names};lc={n:sum(vv,Vector())/len(vv)for n,vv in local.items()};bpy.ops.wm.open_mainfile(filepath=str(B/'combined-early-breakup-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();initialbody=scene.objects['Axle 0'].matrix_world.copy();poses={}
 for tick in range(60,66):
  scene.frame_set(tick+1);bpy.context.view_layer.update();delta=scene.objects['Axle 0'].matrix_world@initialbody.inverted();poses[tick]={n:delta@base[n]for n in names}
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-retained-rest-v2/candidate.blend'));bpy.context.view_layer.update();rest={names[1]:bpy.data.objects[names[1]].matrix_world.copy(),names[2]:bpy.data.objects['Axle 76.001'].matrix_world.copy()}
 bpy.ops.wm.open_mainfile(filepath=str(B/'four-wheel-motion-v1/candidate.blend'));scene=bpy.context.scene;wheel={}
 for tick in range(60,100):scene.frame_set(tick+1);bpy.context.view_layer.update();wheel[tick]=scene.objects['Wheel rim 0 1'].matrix_world.copy()
 relative=wheel[60].inverted()@base[names[0]];near_end=wheel[99]@relative;near_center=near_end@lc[names[0]];offset=Vector((1306.1357421875,-599.0393218994141,19.72279727458954))-near_center
 for tick in range(60,100):
  poses.setdefault(tick,{});u=max(0,min(1,(tick-65)/21));smooth=u*u*(3-2*u);poses[tick][names[0]]=Matrix.Translation(offset*smooth)@wheel[tick]@relative
  if tick<=65:continue
  for name in names[1:]:
   start=poses[65][name];finish=rest[name];center=(start@lc[name]).lerp(finish@lc[name],smooth);center.z+=20*math.sin(math.pi*u);rot=start.to_quaternion().slerp(finish.to_quaternion(),smooth);poses[tick][name]=Matrix.Translation(center)@rot.to_matrix().to_4x4()@Matrix.Translation(-lc[name])
 with bpy.data.libraries.load(str(B/'axle-fracture-partition-v1/candidate.blend'),link=False)as(src,dst):dst.objects=list(names)
 objects={}
 for name,obj in zip(names,dst.objects):scene.collection.objects.link(obj);obj.parent=None;obj.animation_data_clear();obj.hide_render=False;obj.rotation_mode='QUATERNION';objects[name]=obj
 rows=[]
 for tick in range(60,100):
  row={'tick':tick,'minimum_z':{},'inferred_ground_lift':{}}
  for name,obj in objects.items():
   minimum=min((poses[tick][name]@v).z for v in local[name]);lift=max(0,-minimum+.0001)if tick>65 and name!=names[0]else 0;mat=Matrix.Translation((0,0,lift))@poses[tick][name];obj.matrix_world=mat;obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1);row['minimum_z'][name]=minimum+lift;row['inferred_ground_lift'][name]=lift
  rows.append(row)
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=320;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=300;ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));target=Vector((1290,-530,35));scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();sheet=Image.new('RGB',(1280,640),'#122337')
 for i,tick in enumerate([60,65,70,75,80,85,90,99]):
  scene.frame_set(tick+1);scene.render.filepath=str(O/f'tick-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(tick),fill='white');sheet.paste(im,((i%4)*320,(i//4)*320))
 sheet.save(O/'native-eight-times.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_FOUR_WHEELS_THREE_AXLE_PARTS_RIG','parts':{n:o.name for n,o in objects.items()},'samples':rows,'limits':['Near axle segment follows wheel with inferred axial slide to frozen stub center; diameter4 differs frozen4.4 and is not approved endpoint replacement.','Far axle paths inferred after65,20-unit arc; source/raster and body collisions pending.','No disappearing source axle material; complementary front volumes retained.','Geometry review and full body board mapping still required.']},indent=2)+'\n')
finally:release()

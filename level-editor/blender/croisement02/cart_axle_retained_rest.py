"""Save and inspect the retained hidden axle material alongside the wreck."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-retained-rest-v2';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-fracture-partition-v1/candidate.blend'));bpy.context.view_layer.update();names=['Front axle / far remaining segment','Axle 76'];matrices={n:bpy.data.objects[n].matrix_world.copy()for n in names};points={n:np.array([list(matrices[n]@v.co)for v in bpy.data.objects[n].data.vertices])for n in names};bpy.ops.wm.open_mainfile(filepath=str(B/'far-wheel-flat-rest-refinement-v2/candidate.blend'));scene=bpy.context.scene
 with bpy.data.libraries.load(str(B/'axle-fracture-partition-v1/candidate.blend'),link=False)as(src,dst):dst.objects=list(names)
 candidates=json.loads((B/'axle-hidden-rest-search-v1/report.json').read_text())['candidates'];chosen={names[0]:candidates[names[0]][0],names[1]:candidates[names[1]][5]};actual=[]
 for name,obj in zip(names,dst.objects):
  scene.collection.objects.link(obj);obj.parent=None;obj.animation_data_clear();obj.hide_render=False;row=chosen[name];center=Vector((points[name].min(0)+points[name].max(0))/2);theta=math.radians(row['angle_degrees']);q=Vector((3**.5/2,-.5,0)).rotation_difference(Vector((math.cos(theta),math.sin(theta),0)));obj.matrix_world=Matrix.Translation(Vector(row['center']))@q.to_matrix().to_4x4()@Matrix.Translation(-center)@matrices[name];actual.append(obj.name)
 bpy.context.view_layer.update();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=400;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=340;target=Vector((1320,-540,40));sheet=Image.new('RGB',(1600,800),'#122337');elev=math.radians(35)
 for i in range(8):
  angle=i*math.pi/4;direction=Vector((math.sin(angle)*math.cos(elev),-math.cos(angle)*math.cos(elev),math.sin(elev)));scene.camera.location=target+direction*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(i),fill='white');sheet.paste(im,((i%4)*400,(i//4)*400))
 sheet.save(O/'eight.png');a0=np.array(chosen[names[0]]['bounds']);a1=np.array(chosen[names[1]]['bounds']);separation=float(np.max(np.maximum(a0[0]-a1[1],a1[0]-a0[1])));(O/'report.json').write_text(json.dumps({'status':'PRIVATE_INFERRED_AXLE_REST','selected':chosen,'saved_objects':actual,'mutual_bounds_separation':separation,'limits':['Actual scene still retains frozen near stub of diameter4.4; complementary new near fragment remains private partition with diameter4.','Far material rest source-hidden; paths pending.','Native0 first; all views saved.']},indent=2)+'\n')
finally:release()

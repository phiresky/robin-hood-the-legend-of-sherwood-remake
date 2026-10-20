"""Private additive forward platform scope; preserve the retained initial cart exactly."""
import argparse,json,hashlib,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'forward-platform-candidate-v2';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from PIL import Image,ImageDraw
 src=B/'shared-front-assembly-v3-supports/candidate.blend';bpy.ops.wm.open_mainfile(filepath=str(src));scene=bpy.context.scene;retained=[o for o in scene.objects if o.type=='MESH'];sig=lambda o:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],[list(r)for r in o.matrix_world]),separators=(',',':')).encode()).hexdigest();before={o.name:sig(o)for o in retained};u=Vector((.5,math.sqrt(3)/2,0));n=Vector((math.sqrt(3)/2,-.5,0));centers=[]
 for side in[-1,1]:
  o=scene.objects[f'Wheel rim 0 {side}'];v=np.array([list(o.matrix_world@p.co)for p in o.data.vertices]);centers.append(Vector((v.min(0)+v.max(0))/2))
 base=(centers[0]+centers[1])/2;base.z=0;mat=bpy.data.materials.new('Unknown inferred platform wood');mat.diffuse_color=(.37,.3,.22,1);mat.use_nodes=True;bs=mat.node_tree.nodes.get('Principled BSDF');bs.inputs['Base Color'].default_value=(.37,.3,.22,1);bs.inputs['Roughness'].default_value=1;new=[]
 def board(name,longlo,longhi,crosslo,crosshi,zlo,zhi):
  vertices=[list(base+u*l+n*w+Vector((0,0,z)))for z in[zlo,zhi]for l,w in[(longlo,crosslo),(longhi,crosslo),(longhi,crosshi),(longlo,crosshi)]];mesh=bpy.data.meshes.new(name);mesh.from_pydata(vertices,[],[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]);mesh.update();obj=bpy.data.objects.new(name,mesh);scene.collection.objects.link(obj);obj.data.materials.append(mat);obj['geometry_review_pending']=True;obj['inferred_hidden_geometry']=True;new.append(obj)
 for i in range(6):board(f'Forward deck plank {i}',-65,-6,-32+i*(64/6),-32+(i+1)*(64/6),30.5,35.5)
 for side in[-1,1]:board(f'Forward platform bearer {side}',-65,12,side*23-2.5,side*23+2.5,25.5,30.5)
 assert before=={o.name:sig(o)for o in retained};bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=300;scene.render.resolution_percentage=100;scene.camera.data.ortho_scale=220;scene.render.film_transparent=True;s=math.sin(math.radians(35));c=math.cos(math.radians(35));target=base+u*8+Vector((0,0,45));sheet=Image.new('RGB',(1200,600),'#122337')
 for i,(label,ray)in enumerate([(f'view-{k}',Vector((math.sin(k*math.tau/8)*c,-math.cos(k*math.tau/8)*c,s)))for k in range(8)]):
  scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),label,fill='white');sheet.paste(im,(i%4*300,i//4*300))
 sheet.save(O/'eight.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_ADDITIVE_PLATFORM_HYPOTHESIS_NOT_APPROVED','retained_geometry_and_transforms_exact':True,'retained_count':len(retained),'added_parts':[o.name for o in new],'bounds_in_cart_basis':{'longitudinal':[-65,-6],'crosswise':[-32,32],'deck_z':[30.5,35.5]},'basis_world':{'origin':list(base),'longitudinal':list(u),'crosswise':list(n)},'limits':['Platform visible ahead of cabin in source; plank count, hidden underside, depth and bearer construction inferred.','Horses and harness overlap source region; no source texture projection applied.','No initial or terminal approved geometry changed. Added scope requires geometry review before texture synthesis.','No drawbar/harness actor coupling or fracture mapping complete.']},indent=2)+'\n')
finally:release()

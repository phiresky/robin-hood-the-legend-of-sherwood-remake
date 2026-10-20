"""Construct closed retained bed fragments with immutable exterior materials."""
import argparse,json,math,hashlib,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',required=True,type=Path);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'bed-fracture-v4';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10GiB free required')
acquire(directory=a.pool)
try:
 import bpy,bmesh,numpy as np
 from mathutils import Vector,Matrix,Quaternion
 src=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';bpy.ops.wm.open_mainfile(filepath=str(src/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();bed=scene.objects['Cart bed'];world=bed.matrix_world.copy();u=Vector((.5,math.sqrt(3)/2,0));v=Vector((math.sqrt(3)/2,-.5,0));center=sum((world@x.co for x in bed.data.vertices),Vector())/len(bed.data.vertices);audit_bm=bmesh.new();audit_bm.from_mesh(bed.data);initial_volume=abs(audit_bm.calc_volume(signed=True))*abs(world.to_3x3().determinant());audit_bm.free()
 gray=bpy.data.materials.new('New fracture caps / unobserved');gray.diffuse_color=(.32,.32,.32,1);gray.use_nodes=True;gray.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.32,.32,.32,1)
 with bpy.data.libraries.load(str(src/'forward-platform-candidate-v2/candidate.blend'),link=False)as(fr,to):to.objects=[n for n in fr.objects if n.startswith('Forward deck plank')or n.startswith('Forward platform bearer')]
 platform=[]
 for obj in to.objects:
  scene.collection.objects.link(obj);obj.parent=scene.objects['Source tracked cart approach'];obj.matrix_parent_inverse=Matrix.Identity(4);platform.append(obj)
 bpy.context.view_layer.update()
 platform_world={o.name:o.matrix_world.copy()for o in platform}
 survey=json.loads((src/'body-correspondence-world-survey-v2/survey.json').read_text());targets={r['name']:r for r in survey['states']['terminal99']['parts']};fragments=[];rows=[];volume=0
 for lane in range(6):
  cuts=[(-44,-1),(-1,27),(27,44)]if lane>=3 else[(-44,44)]
  for segment,(lo,hi) in enumerate(cuts):
   ob=bed.copy();ob.data=bed.data.copy();ob.animation_data_clear();scene.collection.objects.link(ob);ob.name=f'Retained bed lane {lane} piece {segment}';ob.parent=None;ob.matrix_world=world;bm=bmesh.new();bm.from_mesh(ob.data);capid=len(ob.data.materials);ob.data.materials.append(gray)
   for axis,low,high in[(u,lo,hi),(v,-35+lane*70/6,-35+(lane+1)*70/6)]:
    for bound,normal in[(low,-axis),(high,axis)]:
     point=world.inverted()@(center+axis*bound);normal_local=world.to_3x3().transposed()@normal
     bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=1e-5,plane_co=point,plane_no=normal_local,clear_outer=True,clear_inner=False)
     boundary=[e for e in bm.edges if e.is_boundary]
     if boundary:
      cap=bmesh.ops.holes_fill(bm,edges=boundary,sides=0)
      for f in cap['faces']:f.material_index=capid
   bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));vol=abs(bm.calc_volume(signed=True))*abs(world.to_3x3().determinant());volume+=vol
   if any(e.is_boundary for e in bm.edges):raise RuntimeError('Open fragment '+ob.name)
   bm.to_mesh(ob.data);bm.free();ob.data.update();ob['source_body_piece']='Cart bed';ob['fracture_initial_u_range']=[lo,hi];ob['fracture_initial_v_range']=[-35+lane*70/6,-35+(lane+1)*70/6];ob['fracture_inference']='Six longitudinal material lanes, with three near-side lanes separated at two transverse breaks; new hidden cuts inferred.'
   rows.append({'name':ob.name,'u':[lo,hi],'v':list(ob['fracture_initial_v_range']),'volume':vol,'triangles':sum(len(f.vertices)-2 for f in ob.data.polygons),'cap_faces':sum(f.material_index==capid for f in ob.data.polygons)});fragments.append((ob,lane,segment,lo,hi))
 if abs(volume-initial_volume)>initial_volume*1e-4:raise RuntimeError(f'Volume mismatch {initial_volume} {volume}')
 bpy.data.objects.remove(bed,do_unlink=True)
 # Preserve the approach body as read-only visual context; only the new bed pieces animate here.
 for ob in scene.objects:
  if ob.type=='MESH'and all(ob!=f[0] for f in fragments)and ob not in platform:ob.hide_render=True
 yaw=Matrix.Rotation(-math.pi/3,4,'Z');terminal_center=Vector((1330,-570,24));base=Matrix.Translation(terminal_center)@yaw@Matrix.Translation(-center)
 for ob,lane,seg,lo,hi in fragments:
  ob.matrix_world=world;ob.keyframe_insert('location',frame=61);ob.keyframe_insert('rotation_euler',frame=61)
  target=base@world
  if lane>=3 and seg==1:
   # Relocate broken notch material to the forward wreck; dimensions remain rigid.
   initial_mid=center+u*((lo+hi)/2)+v*(-35+(lane+.5)*70/6);ref=targets[['inner-broken-brace','rear-facing-splinter','upper-broken-shaft'][lane-3]];new_mid=Vector(ref['bounds_center_world']);direction=Vector(ref['pca_axes_world'][0]);turn=u.rotation_difference(direction).to_matrix().to_4x4();target=Matrix.Translation(new_mid)@turn@Matrix.Translation(-initial_mid)@world
  if lane==5 and seg==2:
   pivot=Vector((1365.5,-593.333333,24));target=Matrix.Translation(pivot)@Matrix.Rotation(math.radians(-12),4,'X')@Matrix.Translation(-pivot)@target
  ob.matrix_world=target;ob.keyframe_insert('location',frame=100);ob.keyframe_insert('rotation_euler',frame=100)
 platform_rows=[]
 for ob in platform:
  oldworld=platform_world[ob.name];ob.parent=None;ob.matrix_world=oldworld;ob.keyframe_insert('location',frame=61);ob.keyframe_insert('rotation_euler',frame=61);verts=np.array([list(oldworld@v.co)for v in ob.data.vertices]);mid=Vector((verts.min(0)+verts.max(0))/2)
  if ob.name.startswith('Forward deck plank'):
   lane=int(ob.name.rsplit(' ',1)[1])
   if lane<3:end=Vector((1258.25,-570-(-32+(lane+.5)*64/6),13.5));rot=Matrix.Rotation(math.radians(-20.85),4,'Y')@yaw
   else:
    ref=targets[['diagonal-front-plank','raised-foretimber','left-jagged-shaft'][lane-3]];end=Vector(ref['bounds_center_world']);rot=u.rotation_difference(Vector(ref['pca_axes_world'][0])).to_matrix().to_4x4()
  else:
   side=int(ob.name.rsplit(' ',1)[1]);end=Vector((1282,-570+side*22,17));rot=Matrix.Rotation(math.radians(-9),4,'Y')@yaw
  ob.matrix_world=Matrix.Translation(end)@rot@Matrix.Translation(-mid)@oldworld;ob.keyframe_insert('location',frame=100);ob.keyframe_insert('rotation_euler',frame=100);platform_rows.append({'name':ob.name,'initial_center':list(mid),'terminal_center':list(end),'rigid_local_geometry_preserved':True})
 scene.frame_set(100);bpy.context.view_layer.update();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));scene.render.resolution_x=scene.render.resolution_y=480;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=200;target=Vector((1300,-315/s,0));scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/'native-99.png');bpy.ops.render.render(write_still=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_BED_FRACTURE_CONSTRUCTION_NOT_REVIEW_READY','initial_volume':initial_volume,'fragments_volume':volume,'relative_volume_error':abs(volume-initial_volume)/initial_volume,'fragments':rows,'platform':platform_rows,'limits':['Terminal poses provisional and do not yet include source/contact approval.','Only endpoints keyed; no approved collision path or66..99 timing claim.','New cap material gray, all existing exterior material slots retained.','Other initial body meshes hidden as unchanged context, not removed from final family.']},indent=2)+'\n')
finally:release()

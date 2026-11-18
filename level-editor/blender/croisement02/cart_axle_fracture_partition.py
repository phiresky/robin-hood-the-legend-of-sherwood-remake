"""Construct explicit complementary front-axle fragments without dropping rear axle."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-fracture-partition-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,bmesh,numpy as np
 from mathutils import Vector,Matrix
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();source=scene.objects['Axle 0'];world=np.array([list(source.matrix_world@v.co)for v in source.data.vertices]);center=Vector((world.min(0)+world.max(0))/2);axis=Vector((3**.5/2,-.5,0));projections=[axis.dot(Vector(v)-center)for v in world];cut=max(projections)-36.051068771999326;plane=center+axis*cut;localpoint=source.matrix_world.inverted()@plane;localnormal=source.matrix_world.to_3x3().transposed()@axis;parts=[]
 bm=bmesh.new();bm.from_mesh(source.data);sourcevolume=abs(bm.calc_volume(signed=True));bm.free()
 for label,inner in [('near retained segment',True),('far remaining segment',False)]:
  obj=source.copy();obj.data=source.data.copy();obj.name='Front axle / '+label;scene.collection.objects.link(obj);obj.parent=None;obj.matrix_world=source.matrix_world.copy();bm=bmesh.new();bm.from_mesh(obj.data);result=bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=1e-6,plane_co=localpoint,plane_no=localnormal,clear_inner=inner,clear_outer=not inner);boundary=[e for e in bm.edges if e.is_boundary];caps=bmesh.ops.holes_fill(bm,edges=boundary,sides=0)['faces'];
  for face in caps:face.material_index=1
  bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));volume=abs(bm.calc_volume(signed=True));closed=all(len(e.link_faces)==2 for e in bm.edges);bm.to_mesh(obj.data);bm.free();bpy.context.view_layer.update();pts=[obj.matrix_world@v.co for v in obj.data.vertices];proj=[axis.dot(v-center)for v in pts];parts.append({'name':obj.name,'closed':closed,'volume':volume,'axial_interval':[min(proj),max(proj)],'caps':len(caps)})
 for obj in scene.objects:
  if obj.type=='MESH':obj.hide_render=obj.name not in ['Front axle / near retained segment','Front axle / far remaining segment','Axle 76']
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);report={'status':'PRIVATE_GEOMETRY_PARTITION_NOT_APPROVED','source_volume':sourcevolume,'fragment_volume_sum':sum(r['volume']for r in parts),'volume_delta':sum(r['volume']for r in parts)-sourcevolume,'parts':parts,'rear_axle_retained_whole':True,'limits':['Cut location inferred from retained terminal stub length; fracture time and direction not yet source-qualified.','Initial axle diameter is approximately4 versus terminal stub approximately4.4; no rigid exact correspondence claimed.','Both complementary volumes retained; new cap faces are inferred and require geometry review.','This does not animate or place either fragment at rest.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
finally:release()

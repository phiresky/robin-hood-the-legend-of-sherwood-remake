"""Private front axle using identical rigid terminal wheel geometry at both ends."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT/'level-editor/refinement'),str(Path(__file__).parent)]
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02';out=base/'cart-motion-completion-oct13-v1/north-cart/shared-front-assembly-v3-supports';out.mkdir(exist_ok=False);initial=base/'restart2-textures/batch-v6-texture-approval-v1/croisement02-north-cart-initial-physical/00-worker.blend';terminal=base/'cart-motion-completion-oct13-v1/north-cart/box-geometry-candidate-v1/candidate.blend';assert hashlib.sha256(initial.read_bytes()).hexdigest()=='9a567373ffe6fec64f13f2060702203914cd92c3e2e527847ed005d8b9d39588';assert hashlib.sha256(terminal.read_bytes()).hexdigest()=='22138d333cbc6ec9cc0fef450e45069812dbc847d4399624a9fdd61e445eb50e';acquire(directory=args.pool)
 try:
  import bpy,numpy as np
  from PIL import Image,ImageDraw
  from mathutils import Vector,Matrix
  from mathutils.bvhtree import BVHTree
  from log_trap_state_candidate import material
  bpy.ops.wm.open_mainfile(filepath=str(initial));scene=bpy.context.scene;names=['Near upright wheel rim','Near upright wheel spokes and hub'];changed=['Wheel rim 0 -1','Wheel hub and spokes 0 -1','Wheel rim 0 1','Wheel hub and spokes 0 1','Axle 0'];signature=lambda o:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],[list(r)for r in o.matrix_world]),separators=(',',':')).encode()).hexdigest();other={o.name:signature(o)for o in scene.objects if o.type=='MESH'and o.name not in changed}
  with bpy.data.libraries.load(str(terminal),link=False)as(src,dst):dst.objects=names
  donors=dst.objects
  for donor in donors:scene.collection.objects.link(donor)
  bpy.context.view_layer.update()
  anchor=Vector((1330,-471.828857421875,53.850616455078125));oldcenter=Vector((1320.6394510139792,-612.8104248046875,19.72279719558539));u=Vector((math.cos(.8113042059988309),math.sin(.8113042059988309),0));z=Vector((0,0,1));n=u.cross(z);newu=Vector((.5,math.sqrt(3)/2,0));newn=newu.cross(z);rotation=Matrix((newu,z,newn)).transposed()@Matrix((u,z,n));radius=19.72279719558539;created=[];records=[]
  for side,center in [(-1,Vector((1231.6910400390625,-401.3822326660156,radius))),(1,Vector((1297.5089111328125,-439.3822326660156,radius)))]:
   for donor,label in zip(donors,['Wheel rim','Wheel hub and spokes']):
    name=f'{label} 0 {side}';old=scene.objects[name];bpy.data.objects.remove(old,do_unlink=True);obj=bpy.data.objects.new(name,donor.data.copy());scene.collection.objects.link(obj)
    for v,srcv in zip(obj.data.vertices,donor.data.vertices):v.co=center+rotation@(donor.matrix_world@srcv.co+anchor-oldcenter)
    obj.data.update();created.append(obj);records.append(dict(name=name,vertices=len(obj.data.vertices),polygons=len(obj.data.polygons),center=list(center),radius=radius))
  axle=scene.objects['Axle 0'];inv=axle.matrix_world.inverted();drop=Vector((0,0,radius-22))
  for v in axle.data.vertices:v.co=inv@(axle.matrix_world@v.co+drop)
  for donor in donors:bpy.data.objects.remove(donor,do_unlink=True)
  assert other=={o.name:signature(o)for o in scene.objects if o.type=='MESH'and o.name not in changed}
  for obj,record in zip(created,records):
   vv=np.array([list(v.co)for v in obj.data.vertices]);center=(vv.min(0)+vv.max(0))/2;assert np.linalg.norm(center-np.array(record['center']))<.01,(obj.name,center,record['center'])
  from scenery_geometry import Mesh
  bearings=[]
  for axle_index,hub_z,mid in [(0,radius,Vector((1264.5999755859375,-420.3822326660156,0))),(76,22,Vector((1302.5999755859375,-354.5643005371094,0)))]:
   for side in [-1,1]:
    bottom=hub_z+1.8;top=30.5;center=mid+newn*(side*28)+Vector((0,0,(bottom+top)/2));m=Mesh();m.box(center,newu,newn,6,6,top-bottom);data=bpy.data.meshes.new(f'Inferred axle bearing {axle_index} {side}');data.from_pydata(m.vertices,[],m.faces);data.update();obj=bpy.data.objects.new(data.name,data);scene.collection.objects.link(obj);created.append(obj);bearings.append(dict(name=obj.name,bottom=bottom,top=top,center=list(center),interpretation='Inferred timber bearing between axle and cart bed; 0.2-unit axle overlap is an intentional attachment.'))
  j=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in j['native']['elements']if e['id']=='target17');f=e['frames'][0];source=ROOT/'level-editor/library'/f['path'];assert hashlib.sha256(source.read_bytes()).hexdigest()==f['sha256'];rgba=np.array(Image.open(source).convert('RGBA'));mask=Image.new('L',(f['width'],f['height']));ImageDraw.Draw(mask).polygon([(99,41),(144,0),(204,9),(211,89),(180,122),(176,144),(149,151),(132,128),(90,120),(94,90)],fill=255);rgba[np.array(mask)==0,3]=0;Image.fromarray(rgba).save(out/'native-cart-domain.png');paint=material(out/'native-cart-domain.png');gray=bpy.data.materials.new('Unknown shared wheel');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.17,.17,.17,1);ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));origin=np.array(e['display_position'])+f['offset'];verts=[];faces=[]
  for obj in scene.objects:
   if obj.type!='MESH':continue
   start=len(verts);verts.extend(obj.matrix_world@v.co for v in obj.data.vertices);faces.extend(tuple(start+i for i in f.vertices)for f in obj.data.polygons)
  bvh=BVHTree.FromPolygons(verts,faces);counts=[]
  for obj in created+[axle]:
   obj.data.materials.clear();obj.data.materials.append(paint);obj.data.materials.append(gray);uv=obj.data.uv_layers.get('Native target projection')or obj.data.uv_layers.new(name='Native target projection');known=0
   for face in obj.data.polygons:
    center=obj.matrix_world@face.center;normal=obj.matrix_world.to_3x3().inverted().transposed()@face.normal;hit=bvh.ray_cast(center+ray*2000,-ray,4000);ok=normal.normalized().dot(ray)>.15 and hit[0]is not None and(hit[0]-center).length<.05;face.material_index=0 if ok else 1;known+=ok
    for li in face.loop_indices:
     w=obj.matrix_world@obj.data.vertices[obj.data.loops[li].vertex_index].co;uv.data[li].uv=((w.x-origin[0])/f['width'],1-(-w.y*math.sin(math.radians(35))-w.z*math.cos(math.radians(35))-origin[1])/f['height'])
   counts.append(dict(name=obj.name,known_faces=known,unknown_faces=len(obj.data.polygons)-known))
  bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(out/'candidate.blend'),compress=True);center=Vector((1297.5089111328125,-439.3822326660156,radius));cam=scene.camera;cam.data.type='ORTHO';cam.data.ortho_scale=100;cam.data.clip_end=10000;scene.render.resolution_x=scene.render.resolution_y=400;scene.render.resolution_percentage=100;scene.render.film_transparent=True
  for label,direction in [('source',ray),('oblique',Vector((1,-1,.8)).normalized())]:
   cam.location=center+direction*1000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(out/f'{label}.png');bpy.ops.render.render(write_still=True)
  (out/'manifest.json').write_text(json.dumps(dict(status='PRIVATE SHARED FRONT ASSEMBLY; not approved',source_initial_sha256=hashlib.sha256(initial.read_bytes()).hexdigest(),source_terminal_sha256=hashlib.sha256(terminal.read_bytes()).hexdigest(),model_sha256=hashlib.sha256((out/'candidate.blend').read_bytes()).hexdigest(),rigid_rotation=[list(r)for r in rotation],rotation_determinant=rotation.determinant(),wheel_instances=records,source_projection=counts,outside_meshes_preserved=len(other),axle_center_height=radius,inferred_bearings=bearings,limits=['Initial front wheels and axle only; rear wheels unchanged.','Exact terminal wheel mesh reused by rigid transform; appearance independently reprojected from initial native cart ownership domain.','Face-first-hit ownership uses current geometry; independent source-visible completeness and axle/body support still require review.','New initial geometry requires approval. No API or canonical writes.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

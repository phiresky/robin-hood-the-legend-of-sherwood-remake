"""Compare separate closed foliage lobes carried by the inferred woody branch."""
from pathlib import Path
from collections import Counter
import bpy,json,math
import numpy as np
from PIL import Image
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'separate-lobes-v16';OUT.mkdir(exist_ok=False);bpy.ops.wm.open_mainfile(filepath=str(B/'eight-clusters-transverse-v15/model.blend'));old=bpy.data.objects['Private right-supported source foliage'];materials=list(old.data.materials)
for o in list(bpy.context.scene.objects):
 if o.type=='MESH':bpy.data.objects.remove(o,do_unlink=True)
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));spec=json.loads((B/'eight-clusters-v11/initial-spec.json').read_text());reports=[]
def xyz(p):x,y,z=p;return (x,-s*y-c*z,-c*y+s*z)
def mesh(name,vertices,faces):
 q=np.array(vertices,float);f=np.array(faces,int);tr=q[f];volume=float(np.einsum('ij,ij->i',tr[:,0],np.cross(tr[:,1],tr[:,2])).sum()/6)
 if volume<0:f=f[:,[0,2,1]]
 edges=Counter(tuple(sorted((int(a),int(b))))for t in f for a,b in zip(t,np.roll(t,-1)));assert set(edges.values())=={2}
 tr=q[f];n=np.cross(tr[:,1]-tr[:,0],tr[:,2]-tr[:,0]);cosine=n[:,2]/np.linalg.norm(n,axis=1);m=bpy.data.meshes.new(name);m.from_pydata([xyz(p)for p in q],[],f[:,::-1].tolist());m.update()
 for material in materials:m.materials.append(material)
 m.polygons.foreach_set('material_index',np.where(cosine>=.05,0,1).astype(np.int32));m.polygons.foreach_set('use_smooth',np.ones(len(f),bool));uv=m.uv_layers.new(name='Original source projection');co=np.c_[(q[:,0]-114)/90,1-(q[:,1]-114)/56];uv.data.foreach_set('uv',co[np.array([v.vertex_index for v in m.loops])].astype(np.float32).ravel());ob=bpy.data.objects.new(name,m);bpy.context.collection.objects.link(ob);reports.append(dict(name=name,vertices=len(q),triangles=len(f),closed=True,volume=abs(volume)));return ob
for i,control in enumerate(spec['controls']):
 a=np.array(control['start']);b=np.array(control['end']);mid=(a+b)/2
 if control['kind']=='ellipsoid':
  rx=control['half_width'];ry=(b[1]-a[1])/2+.5;rz=control['half_depth'];v=[mid+[0,ry,0],mid-[0,ry,0]]
  for j in range(1,16):
   p=math.pi*j/16
   for k in range(32):t=2*math.pi*k/32;v.append(mid+[rx*math.sin(p)*math.cos(t),ry*math.cos(p),rz*math.sin(p)*math.sin(t)])
  f=[]
  for k in range(32):f.extend([(0,2+k,2+(k+1)%32),(1,2+14*32+(k+1)%32,2+14*32+k)])
  for j in range(14):
   for k in range(32):u=2+j*32+k;w=2+j*32+(k+1)%32;f.extend([(u,w,w+32),(u,w+32,u+32)])
  mesh(f'Closed source lobe {i}',v,f)
 else:
  direction=b-a;direction/=np.linalg.norm(direction);side=np.cross(direction,[0,0,1]);side/=np.linalg.norm(side);normal=np.cross(direction,side);v=[a,b];radii=[control['half_width'],control.get('end_radius',control['half_width'])]
  for p,r in zip([a,b],radii):
   for k in range(16):t=2*math.pi*k/16;v.append(p+r*(math.cos(t)*side+math.sin(t)*normal))
  f=[]
  for k in range(16):u=2+k;w=2+(k+1)%16;f.extend([(0,w,u),(1,u+16,w+16),(u,w,w+16),(u,w+16,u+16)])
  mesh(f'Closed support {i}',v,f)
scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;cam=scene.camera;center=Vector(xyz((160,143,400)));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));views=[];bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'))
for label,angle in [('native',0),('oblique',45),('side',90),('rear',180)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if angle==0 else 180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));views.append(dict(label=label,path=str(OUT/(label+'-contrast.png'))))
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_SEPARATE_CLOSED_LOBE_DIAGNOSTIC',parts=reports,views=views,limits=['Separate closed lobes and closed branch segments intersect; this is not one welded manifold.','Only initial state. Source coverage, all poses, attachment and GPU unqualified.','Original source image retained; geometry revision unapproved.','No new texture synthesis.']),indent=2)+'\n')

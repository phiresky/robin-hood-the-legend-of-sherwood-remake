"""Compare separate closed foliage lobes carried by the inferred woody branch."""
from pathlib import Path
from collections import Counter
import bpy,json,math
import numpy as np
from PIL import Image
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'local-rear-lobes-v17';OUT.mkdir(exist_ok=False);bpy.ops.wm.open_mainfile(filepath=str(B/'eight-clusters-transverse-v15/model.blend'));old=bpy.data.objects['Private right-supported source foliage'];materials=list(old.data.materials)
for o in list(bpy.context.scene.objects):
 if o.type=='MESH':bpy.data.objects.remove(o,do_unlink=True)
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));spec=json.loads((B/'eight-clusters-v11/initial-spec.json').read_text());reports=[]
def xyz(p):x,y,z=p;return (x,-s*y-c*z,-c*y+s*z)
def mesh(name,vertices,faces,rear_material=None,rear_frame=None):
 q=np.array(vertices,float);f=np.array(faces,int);tr=q[f];volume=float(np.einsum('ij,ij->i',tr[:,0],np.cross(tr[:,1],tr[:,2])).sum()/6)
 if volume<0:f=f[:,[0,2,1]]
 edges=Counter(tuple(sorted((int(a),int(b))))for t in f for a,b in zip(t,np.roll(t,-1)));assert set(edges.values())=={2}
 tr=q[f];n=np.cross(tr[:,1]-tr[:,0],tr[:,2]-tr[:,0]);cosine=n[:,2]/np.linalg.norm(n,axis=1);m=bpy.data.meshes.new(name);m.from_pydata([xyz(p)for p in q],[],f[:,::-1].tolist());m.update()
 for material in [materials[0],rear_material or materials[1]]:m.materials.append(material)
 m.polygons.foreach_set('material_index',np.where(cosine>0,0,1).astype(np.int32));m.polygons.foreach_set('use_smooth',np.ones(len(f),bool));uv=m.uv_layers.new(name='Original source projection');co=np.c_[(q[:,0]-114)/90,1-(q[:,1]-114)/56];loopids=np.array([v.vertex_index for v in m.loops]);uvco=co[loopids].copy()
 if rear_frame is not None:
  center,radii=rear_frame;local=(q-center)/radii;rear_uv=np.c_[.5+np.arctan2(local[:,0],-local[:,2])/math.pi,.5-.5*local[:,1]];unknown=np.repeat(cosine<=0,3);uvco[unknown]=rear_uv[loopids[unknown]]
 uv.data.foreach_set('uv',uvco.astype(np.float32).ravel());ob=bpy.data.objects.new(name,m);bpy.context.collection.objects.link(ob);reports.append(dict(name=name,vertices=len(q),triangles=len(f),closed=True,volume=abs(volume)));return ob

# Outward surfaces follow the single-sided policy of both permitted references.
for material in materials:
 material.use_backface_culling=True;nodes=material.node_tree.nodes;output=nodes.get('Material Output');surface=output.inputs['Surface'];link=surface.links[0];shader=link.from_socket;material.node_tree.links.remove(link);geo=nodes.new('ShaderNodeNewGeometry');mix=nodes.new('ShaderNodeMixShader');trans=nodes.new('ShaderNodeBsdfTransparent');material.node_tree.links.new(geo.outputs['Backfacing'],mix.inputs[0]);material.node_tree.links.new(shader,mix.inputs[1]);material.node_tree.links.new(trans.outputs[0],mix.inputs[2]);material.node_tree.links.new(mix.outputs[0],surface)
raw=Image.open(B/'eight-clusters-v11/initial/material-diagnostic-v11/known-source.png').convert('RGBA');alpha=np.array(raw)[:,:,3]>0;yy,xx=np.where(alpha);points=np.c_[xx+114,yy+114];edges=np.linspace(points[:,0].min()-.01,points[:,0].max()+.01,5);lobe_index=0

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
  band=points[(points[:,0]>=edges[lobe_index//2])&(points[:,0]<edges[lobe_index//2+1])];ymid=(band[:,1].min()+band[:,1].max())/2;band=band[band[:,1]<=ymid]if lobe_index%2==0 else band[band[:,1]>ymid];lo=band.min(0)-2;hi=band.max(0)+3;crop=raw.crop((int(lo[0]-114),int(lo[1]-114),int(hi[0]-114),int(hi[1]-114)));image_path=OUT/f'lobe-{lobe_index}-inferred-rear-alpha.png';crop.save(image_path);rear=materials[1].copy();rear.name=f'Inferred rear local-alpha lobe {lobe_index}';image=bpy.data.images.load(str(image_path));image.pack()
  for node in rear.node_tree.nodes:
   if node.type=='TEX_IMAGE':node.image=image;node.extension='CLIP'
  mesh(f'Closed source lobe {i}',v,f,rear,(mid,np.array([rx,ry,rz])));lobe_index+=1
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
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_SEPARATE_CLOSED_LOBE_DIAGNOSTIC',parts=reports,views=views,limits=['Separate closed lobes and closed branch segments intersect; this is not one welded manifold.','Only initial state. Source coverage, all poses, attachment and GPU unqualified.','Original source image retained; geometry revision unapproved.','No new texture synthesis.','Inferred rear alpha uses a local source-lobe crop and hemispherical UV mapping, with outward-only visibility. Observed front UVs remain native projection.','All positively camera-facing surfaces retain original source projection; no angular cutoff removes source-facing faces. Exact GPU/native pixel validation is still required.']),indent=2)+'\n')

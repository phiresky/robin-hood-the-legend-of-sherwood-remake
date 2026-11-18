"""Use only the two permitted cambered crown profiles for an initial-state hypothesis."""
from pathlib import Path
from collections import defaultdict
import bpy,json,math,hashlib,sys,io
import numpy as np
from PIL import Image
from mathutils import Vector,Matrix
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_retained_receiver_leaf_proof import load,arr
from audit_profile01_closed_lobes_v19 import geometry,audit
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';phase=sys.argv[sys.argv.index('--')+1];assert phase in ['transition-0','transition-1','applied'];OUT=B/'remaining-reference-states-v28'/phase;OUT.mkdir(parents=True,exist_ok=False);bpy.ops.wm.open_mainfile(filepath=str(B/'local-rear-lobes-v17/model.blend'));known=bpy.data.materials['Exact native source projection'];gray=bpy.data.materials['Inferred rear with unchanged observed foliage alpha']
for o in list(bpy.context.scene.objects):
 if o.type=='MESH':bpy.data.objects.remove(o,do_unlink=True)
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));spec=json.loads((B/f'four-reference-state-inputs-v26/{phase}-spec.json').read_text());lobes=[r for r in spec['controls']if r['kind']=='ellipsoid'];source=B/f'four-reference-state-inputs-v26/{phase}-known-source.png';frame=next(r['frame'] for r in json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())['rows'] if r['phase']==phase);origin=np.array(frame['top_left'])-1;raw=Image.open(source).convert('RGBA');source_image=bpy.data.images.load(str(source));source_image.pack()
for mat in [known,gray]:
 for node in mat.node_tree.nodes:
  if node.type=='TEX_IMAGE':node.image=source_image
yy,xx=np.where(np.array(raw)[:,:,3]>0);points=np.c_[xx+origin[0]+.5,yy+origin[1]+.5];edges=np.linspace(points[:,0].min()-.01,points[:,0].max()+.01,5);allq=[];allf=[];reports=[]
def xyz(q):return np.c_[q[:,0],-s*q[:,1]-c*q[:,2],-c*q[:,1]+s*q[:,2]]
def art(q):return np.c_[q[:,0],-s*q[:,1]-c*q[:,2],-c*q[:,1]+s*q[:,2]]
def emit(name,q,f,roles,uvloops,material):
 mesh=bpy.data.meshes.new(name);mesh.from_pydata(xyz(q).tolist(),[],f[:,::-1].tolist());mesh.update();mesh.materials.append(known);mesh.materials.append(material);mesh.materials.append(gray);mesh.polygons.foreach_set('material_index',np.array(roles,np.int32));mesh.polygons.foreach_set('use_smooth',np.ones(len(f),bool));uv=mesh.uv_layers.new(name='Explicit source or inferred local UV');uv.data.foreach_set('uv',np.array(uvloops)[:,::-1,:].astype(np.float32).ravel());ob=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(ob);ob['projection_min_cosine']=0.05;allf.extend(f+len(allq));allq.extend(q)
pending_branchlets=[]
base_wood=[r for r in spec['controls'] if r['kind']!='ellipsoid'];axis_points=np.concatenate([np.linspace(r['start'],r['end'],201) for r in base_wood])
refs={}
for name in ['leicester-southeast-cottage-tree','leicester-moat-bank-tree']:
 path=B.parent/'permitted-reference-transfer-oct13-v1/models'/name/'model.glb';d,z=load(path);assert np.allclose(d['nodes'][d['scenes'][0]['nodes'][0]]['rotation'],[-2**-.5,0,0,2**-.5]);refs[name]=(d,z,path)
for i,lobe in enumerate(lobes):
 name=list(refs)[i%2];d,z,path=refs[name];prims={}
 for mesh in d['meshes']:
  for p in mesh['primitives']:
   material_name=d['materials'][p['material']]['name']
   if f'crown lobe{i:02}'in material_name:prims[material_name]=p
 fp=next(p for n,p in prims.items()if ' source' in n);bp=next(p for n,p in prims.items()if ' unknown' in n);uvf=arr(d,z,fp['attributes']['TEXCOORD_0']);uvb=arr(d,z,bp['attributes']['TEXCOORD_0']);vf=art(arr(d,z,fp['attributes']['POSITION']));vb=art(arr(d,z,bp['attributes']['POSITION']));keys={};front=[];backmap={tuple(np.round(uv,6)):q for uv,q in zip(uvb,vb)};remap=[]
 for uv,q in zip(uvf,vf):
  key=tuple(np.round(uv,6))
  if key not in keys:keys[key]=len(front);front.append(q)
  remap.append(keys[key])
 front=np.array(front);back=np.array([backmap[key]for key in keys]);f=np.array(remap)[arr(d,z,fp['indices']).reshape(-1,3)];n=np.cross(front[f[:,1]]-front[f[:,0]],front[f[:,2]]-front[f[:,0]])
 if np.median(n[:,2])<0:f=f[:,::-1]
 band=points[(points[:,0]>=edges[i//2])&(points[:,0]<edges[i//2+1])];ymid=(band[:,1].min()+band[:,1].max())/2;band=band[band[:,1]<=ymid]if i%2==0 else band[band[:,1]>ymid];lo=band.min(0)-2.5;hi=band.max(0)+2.5;reflo=front[:,:2].min(0);refhi=front[:,:2].max(0);xy_scale=(hi-lo)/(refhi-reflo);depth_scale=xy_scale[0];center=(np.array(lobe['start'])+np.array(lobe['end']))/2;peak=center[2]+lobe['half_depth'];depth_offset=peak-front[:,2].max()*depth_scale
 def transform(q):return np.c_[lo+(q[:,:2]-reflo)*xy_scale,q[:,2]*depth_scale+depth_offset]
 front2=transform(front);back2=transform(back);assert np.max(np.abs(front2[:,:2]-back2[:,:2]))<.002;back2[:,:2]=front2[:,:2];assert np.all(front2[:,2]>back2[:,2]);nverts=len(front2);q=np.concatenate([front2,back2]);faces=list(f)+list(f[:,::-1]+nverts);roles=[0]*len(f)+[1]*len(f);native=np.c_[(front2[:,0]-origin[0])/raw.width,1-(front2[:,1]-origin[1])/raw.height];local=np.array(list(keys));local[:,1]=1-local[:,1];uvloops=list(native[f])+list(local[f[:,::-1]])
 edgefaces=defaultdict(list)
 for tri in f:
  for a,b in zip(tri,np.roll(tri,-1)):edgefaces[tuple(sorted((int(a),int(b))))].append((int(a),int(b)))
 for values in edgefaces.values():
  if len(values)!=1:continue
  a,b=values[0];sf=[(b,a,a+nverts),(b,a+nverts,b+nverts)];faces.extend(sf);roles.extend([1,1]);along_x=abs(front2[a,0]-front2[b,0])>abs(front2[a,1]-front2[b,1]);uv_side={}
  for index in [a,b]:
   u,v=local[index];uv_side[index]=(u,1)if along_x else(1,v);uv_side[index+nverts]=(u,0)if along_x else(0,v)
  uvloops.extend([[uv_side[k]for k in tri]for tri in sf])
 faces=np.array(faces);directed=defaultdict(list)
 for tri in faces:
  for a,b in zip(tri,np.roll(tri,-1)):directed[tuple(sorted((int(a),int(b))))].append((int(a),int(b)))
 assert all(len(v)==2 and v[0]==v[1][::-1]for v in directed.values());norm=np.cross(front2[f[:,1]]-front2[f[:,0]],front2[f[:,2]]-front2[f[:,0]]);cos=norm[:,2]/np.linalg.norm(norm,axis=1);assert cos.min()>=.05
 reference_texture=d['materials'][bp['material']]['pbrMetallicRoughness']['baseColorTexture']['index'];reference_image=d['images'][d['textures'][reference_texture]['source']];view=d['bufferViews'][reference_image['bufferView']];offset=view.get('byteOffset',0);reference_rgba=Image.open(io.BytesIO(z[offset:offset+view['byteLength']])).convert('RGBA');crop=Image.new('RGBA',reference_rgba.size,(128,128,128,255));crop.putalpha(reference_rgba.getchannel('A'));image_path=OUT/f'lobe-{i}-inferred-alpha.png';crop.save(image_path);material=gray.copy();material.name=f'Reference-profile inferred lobe {i}';image=bpy.data.images.load(str(image_path));image.pack()
 for node in material.node_tree.nodes:
  if node.type=='TEX_IMAGE':node.image=image;node.extension='CLIP'
 # A branchlet is inferred only where the retained axis misses this closed envelope.
 tri=q[faces];aa=tri[:,1,:2]-tri[:,0,:2];bb=tri[:,2,:2]-tri[:,0,:2];det=aa[:,0]*bb[:,1]-aa[:,1]*bb[:,0];valid=np.abs(det)>1e-10;tri=tri[valid];aa=aa[valid];bb=bb[valid];det=det[valid];delta=axis_points[:,None,:2]-tri[None,:,0,:2];u=(delta[:,:,0]*bb[:,1]-delta[:,:,1]*bb[:,0])/det;v=(aa[:,0]*delta[:,:,1]-aa[:,1]*delta[:,:,0])/det;inside=(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8);depth=tri[None,:,0,2]+u*(tri[None,:,1,2]-tri[None,:,0,2])+v*(tri[None,:,2,2]-tri[None,:,0,2]);low=np.min(np.where(inside,depth,np.inf),axis=1);high=np.max(np.where(inside,depth,-np.inf),axis=1)
 if not np.any((axis_points[:,2]>=low)&(axis_points[:,2]<=high)):
  center_index=np.linalg.norm(local-.5,axis=1).argmin();target=(front2[center_index]+back2[center_index])/2;candidates=[]
  for control in base_wood:
   start=np.array(control['start']);direction=np.array(control['end'])-start;t=np.clip(np.dot(target-start,direction)/np.dot(direction,direction),0,1);candidates.append(start+t*direction)
  start=min(candidates,key=lambda p:np.linalg.norm(p-target));pending_branchlets.append(dict(name=f'Inferred lobe {i} branchlet',kind='tapered-branch',start=start.tolist(),end=target.tolist(),half_width=.65,half_depth=.65,end_radius=.38))
 emit(f'Closed reference-profile lobe {i}',q,faces,roles,uvloops,material)
 for matname,p in prims.items():
  if 'transverse'not in matname:continue
  tq=transform(art(arr(d,z,p['attributes']['POSITION'])));tf=arr(d,z,p['indices']).reshape(-1,3)[:,::-1];uv=arr(d,z,p['attributes']['TEXCOORD_0']).copy();uv[:,1]=1-uv[:,1];emit(f'Lobe {i} {matname}',tq,tf,[1]*len(tf),uv[tf],material)
 reports.append(dict(lobe=i,reference=name,reference_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),closed_boundary=True,source_faces_min_cosine=float(cos.min()),target_art_bounds=[lo.tolist(),hi.tolist()],depth_scale=float(depth_scale)))
wood=dict(spec);wood['controls']=[r for r in spec['controls']if r['kind']!='ellipsoid'];wood['controls']+=pending_branchlets;woodmat=bpy.data.materials.new('Inferred unseen solid wood');woodmat.use_nodes=True;woodmat.use_backface_culling=True;nodes=woodmat.node_tree.nodes;bsdf=nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.42,.42,.42,1);bsdf.inputs['Roughness'].default_value=1;geo=nodes.new('ShaderNodeNewGeometry');mix=nodes.new('ShaderNodeMixShader');trans=nodes.new('ShaderNodeBsdfTransparent');links=woodmat.node_tree.links;links.new(geo.outputs['Backfacing'],mix.inputs[0]);links.new(bsdf.outputs[0],mix.inputs[1]);links.new(trans.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],nodes.get('Material Output').inputs[0]);q,f,parts=geometry(wood);norm=np.cross(q[f[:,1]]-q[f[:,0]],q[f[:,2]]-q[f[:,0]]);cos=norm[:,2]/np.linalg.norm(norm,axis=1);uv=np.c_[(q[:,0]-origin[0])/raw.width,1-(q[:,1]-origin[1])/raw.height];emit('Retained inferred woody support',q,f,np.where(cos>=.05,0,np.where(cos>0,2,1)),uv[f],woodmat)
(OUT/'support-spec.json').write_text(json.dumps(wood,indent=2));q=np.array(allq);f=np.array(allf);source_audit=audit(q,f,points);np.savez(OUT/'art-depth-mesh.npz',vertices=q,triangles=f);scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;cam=scene.camera;center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));views=[];bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'))
for label,angle in [('native',0),('oblique',45),('side',90),('rear',180)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if angle==0 else 180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));views.append(dict(label=label,path=str(OUT/(label+'-contrast.png'))))
context=B/'source-role-components-v1/tree00-source-components.glb';bpy.ops.import_scene.gltf(filepath=str(context))
for ob in scene.objects:
 if ob.type=='MESH' and ' / Crown' in ob.name:ob.hide_render=True
for label,angle in [('wood-oblique',45),('wood-side',90)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=180;scene.render.resolution_x=scene.render.resolution_y=512;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));views.append(dict(label=label,path=str(OUT/(label+'-contrast.png'))))
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_REMAINING_STATE_DIAGNOSTIC',lobes=reports,source_audit=source_audit,views=views,limits=[f'{phase} only; source RGBA, contact, full views and actual GPU unqualified.','Closed foliage plus branchlets. Wood >=0.05 source projection; positive grazing wood remains neutral with source-cutout alpha; rear wood is opaque outward-only.','Only the two permitted references provide inferred rear/transverse alpha; source front untouched. Explicit hypothesis, not observed foliage or approved shape. No synthesis.']),indent=2)+'\n')

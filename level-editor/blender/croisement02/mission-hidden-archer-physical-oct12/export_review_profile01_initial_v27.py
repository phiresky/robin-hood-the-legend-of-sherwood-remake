"""Export explicit source and inferred materials, then inspect the reimported GLB."""
from pathlib import Path
import bpy,json,struct,hashlib,math,io
import numpy as np
from PIL import Image,ImageDraw
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'initial-saved-model-v27';OUT.mkdir(exist_ok=False)
bpy.ops.wm.open_mainfile(filepath=str(B/'grazing-wood-lobes-v25/model.blend'))
d=dict(asset=dict(version='2.0',generator='Explicit inferred foliage saved-material inspection'),scene=0,scenes=[dict(nodes=[])],nodes=[],meshes=[],materials=[],textures=[],images=[],samplers=[dict(magFilter=9728,minFilter=9728,wrapS=33071,wrapT=33071)],accessors=[],bufferViews=[],buffers=[dict(byteLength=0)],extensionsUsed=['KHR_materials_unlit']);binary=bytearray();material_ids={};image_ids={};material_proof=[]
def payload(data):
 binary.extend(b'\0'*((-len(binary))%4));offset=len(binary);binary.extend(data);index=len(d['bufferViews']);d['bufferViews'].append(dict(buffer=0,byteOffset=offset,byteLength=len(data)));return index
def accessor(data,kind):
 a=np.asarray(data,dtype='<f4');view=payload(a.tobytes());index=len(d['accessors']);d['accessors'].append(dict(bufferView=view,componentType=5126,count=len(a),type=kind,min=a.min(axis=0).tolist(),max=a.max(axis=0).tolist()));return index
def material(mat):
 if mat.name in material_ids:return material_ids[mat.name]
 known=mat.name=='Exact native source projection';wood=mat.name=='Inferred unseen solid wood';assert known or wood or mat.name.startswith('Reference-profile inferred lobe ') or mat.name=='Inferred rear with unchanged observed foliage alpha',mat.name
 m=dict(name=mat.name,doubleSided=False,alphaMode='OPAQUE' if wood else 'MASK',pbrMetallicRoughness=dict(baseColorFactor=[1,1,1,1] if known else [.42,.42,.42,1],metallicFactor=0,roughnessFactor=1))
 if not wood:
  image=next(n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');path=Path(bpy.path.abspath(image.filepath));im=Image.open(path).convert('RGBA')
  if not known:
   mask=Image.new('RGBA',im.size,(255,255,255,255));mask.putalpha(im.getchannel('A'));im=mask
  stream=io.BytesIO();im.save(stream,format='PNG');png=stream.getvalue();sha=hashlib.sha256(png).hexdigest()
  if sha not in image_ids:
   view=payload(png);ii=len(d['images']);d['images'].append(dict(bufferView=view,mimeType='image/png',name=mat.name));ti=len(d['textures']);d['textures'].append(dict(sampler=0,source=ii));image_ids[sha]=ti
  m['pbrMetallicRoughness']['baseColorTexture']=dict(index=image_ids[sha]);m['alphaCutoff']=.5
  material_proof.append(dict(material=mat.name,source=str(path),source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),alpha_preserved=True,rgb='exact source' if known else 'neutral inferred'))
 if known:m['extensions']={'KHR_materials_unlit':{}}
 index=len(d['materials']);d['materials'].append(m);material_ids[mat.name]=index;return index
for ob in list(bpy.context.scene.objects):
 if ob.type!='MESH':continue
 mesh=ob.data;mesh.calc_loop_triangles();primitives=[]
 for mi in sorted(set(t.material_index for t in mesh.loop_triangles)):
  positions=[];normals=[];uvs=[]
  for tri in mesh.loop_triangles:
   if tri.material_index!=mi:continue
   for loop in tri.loops:
    p=ob.matrix_world@mesh.vertices[mesh.loops[loop].vertex_index].co;n=(ob.matrix_world.to_3x3().inverted().transposed()@mesh.corner_normals[loop].vector).normalized();uv=mesh.uv_layers.active.data[loop].uv;positions.append((p.x,p.z,-p.y));normals.append((n.x,n.z,-n.y));uvs.append((uv.x,1-uv.y))
  primitives.append(dict(attributes=dict(POSITION=accessor(positions,'VEC3'),NORMAL=accessor(normals,'VEC3'),TEXCOORD_0=accessor(uvs,'VEC2')),material=material(mesh.materials[mi]),mode=4))
 index=len(d['meshes']);d['meshes'].append(dict(name=ob.name,primitives=primitives));d['scenes'][0]['nodes'].append(len(d['nodes']));d['nodes'].append(dict(name=ob.name,mesh=index,extras=dict(projection_min_cosine=.05)))
d['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(d,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);binary.extend(b'\0'*((-len(binary))%4));glb=OUT/'model.glb';glb.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(binary))+struct.pack('<I4s',len(encoded),b'JSON')+encoded+struct.pack('<I4s',len(binary),b'BIN\0')+binary)
for ob in list(bpy.context.scene.objects):
 if ob.type=='MESH':bpy.data.objects.remove(ob,do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(glb));scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));scene.render.resolution_x=scene.render.resolution_y=256;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2
solid=bpy.data.materials.new('Opaque geometry inspection');solid.use_nodes=True;solid.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.42,.42,.42,1)
rows=[]
for mode in ['textured','solid']:
 scene.view_layers[0].material_override=solid if mode=='solid' else None;sheet=Image.new('RGB',(1024,560),(24,66,95));draw=ImageDraw.Draw(sheet)
 for i,angle in enumerate(range(0,360,45)):
  turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if i==0 else 180;scene.render.filepath=str(OUT/f'{mode}-{i:02}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);x=(i%4)*256;y=(i//4)*280;sheet.paste(bg.convert('RGB'),(x,y+24));draw.text((x+4,y+4),'Original art camera' if i==0 else f'{angle} degrees',fill='white');rows.append(dict(mode=mode,angle=angle,path=scene.render.filepath))
 sheet.save(OUT/f'eight-{mode}.png')
(OUT/'report.json').write_text(json.dumps(dict(status='SAVED_GLB_REVIEW_PENDING',model_sha256=hashlib.sha256(glb.read_bytes()).hexdigest(),materials=material_proof,views=rows,limits=['Initial state only; no geometry approval or synthesis.','Source domains and actual GPU ownership remain unqualified.','Solid views deliberately show opaque envelopes; textured views retain actual alpha.']),indent=2)+'\n')

"""Consolidate approved source samples into portable PBR textures without resampling."""
import sys,json,hashlib,math,shutil,struct,io
from pathlib import Path
import bpy,numpy as np
from PIL import Image
packet,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
assert not out.exists();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();receipt=json.loads((packet/'receipt.json').read_text());model=packet/'worker.blend';assert sha(model)==receipt['model_sha256'];S,C=math.sin(math.radians(35)),math.cos(math.radians(35))
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(out.parent).free>=10*1024**3;assert sha(model)==receipt['model_sha256']
def geometry(o):return {'v':[list(v.co)for v in o.data.vertices],'f':[list(p.vertices)for p in o.data.polygons],'world':list(map(list,o.matrix_world))}
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));scene=bpy.context.scene;out.mkdir();before={o.name:geometry(o)for o in scene.objects if o.type=='MESH'};rows=[];retained={};uvname='Runtime approved147 exact source'
 for a in receipt['assignments']:
  obj=scene.objects[a['object']];face=obj.data.polygons[a['face']];old=obj.data.materials[face.material_index];pbr=next(n for n in old.node_tree.nodes if n.type=='BSDF_PRINCIPLED');assert not any(i.is_linked for i in pbr.inputs);base=list(pbr.inputs['Base Color'].default_value);assert base==[0.3499999940395355,0.23999999463558197,0.14000000059604645,1.0];assert pbr.inputs['Metallic'].default_value==0 and pbr.inputs['Specular IOR Level'].default_value==.5
  coords=[obj.matrix_world@obj.data.vertices[obj.data.loops[li].vertex_index].co for li in face.loop_indices];xy=np.array([[v.x,-v.y*S-v.z*C]for v in coords]);l,t=np.floor(xy.min(0)).astype(int)-2;r,b=np.ceil(xy.max(0)).astype(int)+2;w,h=int(r-l),int(b-t);assert 0<w<1024 and 0<h<1024;mask=np.full((h,w,4),255,np.uint8);em=np.zeros((h,w,3),np.uint8);source=np.array(Image.open(packet/a['image']).convert('RGBA'));sl,st,sr,sb=a['source_box']
  for x,y in a['pixels']:
   assert 0<=x-l<w and 0<=y-t<h;assert source[y-st,x-sl,3]==255;mask[y-t,x-l]=0;em[y-t,x-l]=source[y-st,x-sl,:3]
  tag=f'{obj.name.split()[-1]}-{face.index}';mp=out/f'wood-{tag}-retained-mask.png';ep=out/f'wood-{tag}-source-emission.png';Image.fromarray(mask).save(mp);Image.fromarray(em).save(ep);uv=obj.data.uv_layers.get(uvname)or obj.data.uv_layers.new(name=uvname)
  for li,v in zip(face.loop_indices,coords):uv.data[li].uv=((v.x-l)/w,1-(-v.y*S-v.z*C-t)/h)
  mat=bpy.data.materials.new(f'Tree01 approved147 runtime {tag}');mat.use_nodes=True;nodes=mat.node_tree.nodes;links=mat.node_tree.links;bs=nodes.get('Principled BSDF');original=pbr
  for socket in original.inputs:
   if socket.name in bs.inputs and hasattr(socket,'default_value'):
    try:bs.inputs[socket.name].default_value=socket.default_value
    except (TypeError,ValueError):pass
  uvnode=nodes.new('ShaderNodeUVMap');uvnode.uv_map=uvname
  def texture(path,noncolor=False):
   im=bpy.data.images.load(str(path.resolve()));im.colorspace_settings.name='Non-Color'if noncolor else'sRGB';im.pack();n=nodes.new('ShaderNodeTexImage');n.image=im;n.interpolation='Closest';n.extension='EXTEND';links.new(uvnode.outputs['UV'],n.inputs['Vector']);return n
  masknode=texture(mp,True);emnode=texture(ep);mul=nodes.new('ShaderNodeMix');mul.data_type='RGBA';mul.blend_type='MULTIPLY';mul.inputs[0].default_value=1;next(x for x in mul.inputs if x.identifier=='A_Color').default_value=base;links.new(masknode.outputs['Color'],next(x for x in mul.inputs if x.identifier=='B_Color'));links.new(next(x for x in mul.outputs if x.identifier=='Result_Color'),bs.inputs['Base Color']);spec=nodes.new('ShaderNodeMath');spec.operation='MULTIPLY';spec.inputs[1].default_value=.5;links.new(masknode.outputs['Alpha'],spec.inputs[0]);links.new(spec.outputs[0],bs.inputs['Specular IOR Level']);links.new(emnode.outputs['Color'],bs.inputs['Emission Color']);bs.inputs['Emission Strength'].default_value=1;obj.data.materials.append(mat);face.material_index=len(obj.data.materials)-1
  rows.append({'object':obj.name,'face':face.index,'pixels':a['pixels'],'source_box':[int(l),int(t),int(r),int(b)],'uv_layer':uvname,'mask':mp.name,'emission':ep.name,'material':mat.name})
 for name,shape in before.items():assert geometry(scene.objects[name])==shape
 saved=out/'worker.blend';bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(saved.resolve()));bpy.ops.object.select_all(action='DESELECT')
 for name in {a['object']for a in receipt['assignments']}:scene.objects[name].select_set(True)
 glb=out/'tree01-approved147-wood.glb';bpy.ops.export_scene.gltf(filepath=str(glb.resolve()),export_format='GLB',use_selection=True,export_animations=False,export_yup=True)
 raw=glb.read_bytes();n,kind=struct.unpack_from('<II',raw,12);assert kind==0x4e4f534a;j=json.loads(raw[20:20+n]);offset=20+n;size,kind=struct.unpack_from('<II',raw,offset);assert kind==0x004e4942;bin=raw[offset+8:offset+8+size];materials={m['name']:m for m in j['materials']};images={}
 for row in rows:
  m=materials[row['material']];assert m['alphaMode']if 'alphaMode'in m else True;assert m.get('alphaMode','OPAQUE')=='OPAQUE';assert m['emissiveFactor']==[1,1,1];spec=m['extensions']['KHR_materials_specular'];assert spec.get('specularFactor',1)==1;assert 'specularTexture'in spec;assert m['pbrMetallicRoughness']['baseColorFactor']==base
  def image(tex):
   idx=j['textures'][tex['index']]['source'];v=j['bufferViews'][j['images'][idx]['bufferView']];return np.array(Image.open(io.BytesIO(bin[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])).convert('RGBA'))
  e=image(m['emissiveTexture']);k=image(spec['specularTexture']);bc=image(m['pbrMetallicRoughness']['baseColorTexture']);l,t,r,b=row['source_box'];assert np.array_equal(e[:,:,:3],np.array(Image.open(out/row['emission'])));expected=np.array(Image.open(out/row['mask']));assert np.array_equal(k[:,:,3],expected[:,:,3]);assert np.array_equal(bc[:,:,:3],expected[:,:,:3]);row['exported_source_bytes_exact']=True
 guard();(out/'receipt.json').write_text(json.dumps({'status':'PORTABLE_SOURCE_MATERIALS_EXPORTED_REQUIRES_REIMPORT_REVIEW','source_sha256':receipt['model_sha256'],'saved_model_sha256':sha(saved),'glb_sha256':sha(glb),'approved_source_pixels':147,'vertices_faces_transforms_preserved':True,'source_resampling':False,'materials':rows,'files':{p.name:sha(p)for p in out.glob('*.png')},'limits':['Unknown wood remains provisional; no generated fill','Two wood objects only; native crown and bank not exported here','No new source ownership assigned','Appearance requires reimport review; does not approve geometry']},indent=2)+'\n');print({'objects':2,'materials':len(rows),'source_pixels':147,'glb_sha256':sha(glb)})
finally:release()

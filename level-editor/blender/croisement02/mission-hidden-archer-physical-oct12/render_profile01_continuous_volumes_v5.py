"""Review the private source-covered foliage volume before further shape changes."""
from pathlib import Path
import bpy,json,math,hashlib,sys,numpy as np
from PIL import Image
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1'
phase=sys.argv[sys.argv.index('--')+1]
BASE=B/'continuous-volumes-v5';OUT=BASE/phase/'material-diagnostic-v5';OUT.mkdir(exist_ok=False)
record=next(r for r in json.loads((BASE/'inputs.json').read_text())['rows'] if r['phase']==phase)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
original=ROOT/record['source'];assert sha(original)==record['source_sha256']
raw=np.array(Image.open(original).convert('RGBA'));rgb=raw[:,:,:3].astype(np.uint16)
key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3)
known_pixels=(raw[:,:,3]>0)&(key!=0x7c0)&(key!=31)
assert int(known_pixels.sum())==record['frame']['body_pixels']
converted=raw.copy();converted[~known_pixels,3]=0
padded=np.zeros((raw.shape[0]+2,raw.shape[1]+2,4),np.uint8);padded[1:-1,1:-1]=converted
assert np.array_equal(padded[1:-1,1:-1][known_pixels],raw[known_pixels])
source=OUT/'known-source.png';Image.fromarray(padded).save(source)
info=dict(top_left=[v-1 for v in record['frame']['top_left']],size=[raw.shape[1]+2,raw.shape[0]+2])
data=np.load(BASE/phase/'solid-mesh.npz');q=data['art_depth_vertices'];faces=data['triangles'];s,c=math.sin(math.radians(35)),math.cos(math.radians(35));xyz=np.c_[q[:,0],-s*q[:,1]-c*q[:,2],-c*q[:,1]+s*q[:,2]];tri=q[faces];normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);cosine=normal[:,2]/np.linalg.norm(normal,axis=1);front=cosine>=.05
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
mesh=bpy.data.meshes.new('Closed inferred foliage volume');mesh.from_pydata(xyz.tolist(),[],faces[:,::-1].tolist());mesh.update();body=bpy.data.objects.new('Private right-supported source foliage',mesh);bpy.context.collection.objects.link(body);body['projection_min_cosine']=.05
image=bpy.data.images.load(str(source));image.pack();known=bpy.data.materials.new('Exact native source projection');known.use_nodes=True;nodes=known.node_tree.nodes;nodes.clear();out=nodes.new('ShaderNodeOutputMaterial');tex=nodes.new('ShaderNodeTexImage');tex.image=image;tex.interpolation='Closest';tex.extension='EXTEND';emit=nodes.new('ShaderNodeEmission');trans=nodes.new('ShaderNodeBsdfTransparent');mix=nodes.new('ShaderNodeMixShader');known.node_tree.links.new(tex.outputs['Color'],emit.inputs['Color']);known.node_tree.links.new(tex.outputs['Alpha'],mix.inputs[0]);known.node_tree.links.new(trans.outputs[0],mix.inputs[1]);known.node_tree.links.new(emit.outputs[0],mix.inputs[2]);known.node_tree.links.new(mix.outputs[0],out.inputs[0])
gray=bpy.data.materials.new('Unapproved inferred foliage surfaces');gray.use_nodes=True;gray.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.42,.42,.42,1);gray.node_tree.nodes.get('Principled BSDF').inputs['Roughness'].default_value=1
opaque=gray.copy();opaque.name='Opaque neutral geometry diagnostic'
# The complementary appearance retains the unchanged observed alpha, as do the
# authorized reference materials. Receiver objects remain entirely untouched.
gray.name='Inferred rear with unchanged observed foliage alpha';nodes=gray.node_tree.nodes;bsdf=nodes.get('Principled BSDF');out=nodes.get('Material Output');tex=nodes.new('ShaderNodeTexImage');tex.image=image;tex.interpolation='Closest';tex.extension='EXTEND';trans=nodes.new('ShaderNodeBsdfTransparent');mix=nodes.new('ShaderNodeMixShader');gray.node_tree.links.new(tex.outputs['Alpha'],mix.inputs[0]);gray.node_tree.links.new(trans.outputs[0],mix.inputs[1]);gray.node_tree.links.new(bsdf.outputs[0],mix.inputs[2]);gray.node_tree.links.new(mix.outputs[0],out.inputs[0])
mesh.materials.append(known);mesh.materials.append(gray);uv=mesh.uv_layers.new(name='Native source projection');left,top=info['top_left'];width,height=info['size'];coords=np.c_[(q[:,0]-left)/width,1-(q[:,1]-top)/height];loops=np.array([loop.vertex_index for loop in mesh.loops]);uv.data.foreach_set('uv',coords[loops].astype(np.float32).ravel());mesh.polygons.foreach_set('material_index',np.where(front,0,1).astype(np.int32));mesh.polygons.foreach_set('use_smooth',np.ones(len(faces),bool))
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=12;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.7;scene.view_settings.view_transform='Standard';scene.view_settings.look='None'
bpy.ops.object.camera_add();cam=bpy.context.object;cam.data.type='ORTHO';cam.data.clip_end=2000;scene.camera=cam;ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));rows=[]
def render(label,angle,span,res=256):
 center=Vector((160,-s*143-c*400,-c*143+s*400));turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=span;scene.render.resolution_x=res;scene.render.resolution_y=res;scene.render.filepath=str(OUT/f'{label}.png');bpy.ops.render.render(write_still=True);raw_image=Image.open(scene.render.filepath).convert('RGBA');back=Image.new('RGBA',raw_image.size,(32,61,88,255));back.alpha_composite(raw_image);contrast=OUT/f'{label}-contrast.png';back.convert('RGB').save(contrast);rows.append(dict(view=label,path=scene.render.filepath,contrast=str(contrast)))
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'))
bpy.ops.object.select_all(action='DESELECT');body.select_set(True);bpy.context.view_layer.objects.active=body
bpy.ops.export_scene.gltf(filepath=str(OUT/'model.glb'),export_format='GLB',use_selection=True,export_yup=False)
render('known-native',0,116);render('known-native-scale',0,116,116);render('known-oblique',45,140)
mesh.materials[0]=opaque;mesh.materials[1]=opaque;render('solid-native',0,116);render('solid-oblique',45,140);mesh.materials[0]=known;mesh.materials[1]=gray
context=B/'source-role-components-v1/tree00-source-components.glb';bpy.ops.import_scene.gltf(filepath=str(context));render('integrated-native',0,180);render('integrated-oblique',45,180)
(OUT/'manifest.json').write_text(json.dumps(dict(status='PRIVATE_FOUR_STATE_MATERIAL_DIAGNOSTIC',phase=phase,projection_min_cosine=.05,unknown_grazing_faces=int(((cosine>0)&(cosine<.05)).sum()),rows=rows,model_sha256=sha(OUT/'model.blend'),source_sha256=sha(original),source_known_pixels_preserved=int(known_pixels.sum()),limits=['Diagnostic only; full eight-view packet and actual GPU source composition remain required.','Inferred closed lobes, gray rear with observed alpha, and attachment are not user-approved.','Exact original known RGBA retained in saved source image; rendered pixel fidelity separately unqualified.']),indent=2)+'\n')

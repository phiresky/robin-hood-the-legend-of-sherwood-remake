"""Render the private suspension assembly with immutable staged tree context."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]);source=BASE/'south-cart/hidden-support-proposal-v2';manifest=json.loads((source/'manifest.json').read_text());assert sha(source/'candidate.glb')==manifest['model_sha256'];context=json.loads((BASE/'cask-tree-context-v1/context.json').read_text())
    for p,h in context['files'].items():assert sha(BASE/'cask-tree-context-v1'/p)==h
    acquire(directory=args.pool)
    try:
        import bpy
        from mathutils import Vector
        from PIL import Image
        dest=source/'review-v1';dest.mkdir(exist_ok=False);bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene
        def import_model(path,name,position):
            before=set(bpy.data.objects);bpy.ops.import_scene.gltf(filepath=str(path));objects=set(bpy.data.objects)-before;wrapper=bpy.data.objects.new(name,None);scene.collection.objects.link(wrapper)
            for obj in objects:
                if obj.parent not in objects:world=obj.matrix_world.copy();obj.parent=wrapper;obj.matrix_world=world
            wrapper.location=position;bpy.context.view_layer.update();return list(objects)
        p=manifest['position'];assembly=import_model(source/'candidate.glb','Private suspension assembly',[p[0],-p[2],p[1]]);meshes=[o for o in assembly if o.type=='MESH'];trees=[]
        for asset in context['assets']:
            t=asset['placement']['transform'];trees.extend(import_model(BASE/'cask-tree-context-v1/library'/asset['source']['model'],asset['source']['id'],[t['dx'],-t['dy']/math.sin(math.radians(35)),t['dz']/math.cos(math.radians(35))]))
        missing=[im.filepath for im in bpy.data.images if im.source=='FILE'and not im.packed_file and not Path(bpy.path.abspath(im.filepath)).is_file()];assert not missing,missing
        scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.view_settings.view_transform='Standard';scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100
        world=bpy.data.worlds.new('Review world');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.4,.45,.55,1)
        gray=bpy.data.materials.new('Private solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.5,.53,.57,1)
        camera=bpy.data.cameras.new('Native-first review camera');camera.type='ORTHO';camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam
        def aim(center,angle=0):
            direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=Vector(center)+direction*3000;cam.rotation_euler=(Vector(center)-cam.location).to_track_quat('-Z','Y').to_euler()
        def render(name):
            scene.render.filepath=str(dest/name);bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);canvas=Image.new('RGB',im.size,(15,25,43));canvas.paste(im,(0,0),im);canvas.save(dest/name);return canvas
        for obj in trees:obj.hide_render=True
        vertices=[o.matrix_world@Vector(p)for o in meshes for p in o.bound_box];lo=Vector(tuple(min(p[i]for p in vertices)for i in range(3)));hi=Vector(tuple(max(p[i]for p in vertices)for i in range(3)));center=(lo+hi)/2;camera.ortho_scale=(hi-lo).length*1.08;scene.render.resolution_x=scene.render.resolution_y=512;scene.view_layers[0].material_override=gray;sheet=Image.new('RGB',(2048,1024),(15,25,43))
        for i in range(8):aim(center,i*math.tau/8);im=render(f'solid-{i}.png');sheet.paste(im,((i%4)*512,(i//4)*512))
        sheet.save(dest/'assembly-solid-eight.png')
        for obj in trees:obj.hide_render=obj.type!='MESH'or'wood'not in obj.name.lower()
        p=manifest['wood_surface_joint'];joint=Vector([p[0],-p[2],p[1]]);camera.ortho_scale=65
        for i,angle in enumerate([0,math.pi/2]):aim(joint,angle);render(f'joint-solid-{i}.png')
        for obj in trees:obj.hide_render=False
        scene.view_layers[0].material_override=None;scene.render.resolution_x=600;scene.render.resolution_y=600;camera.ortho_scale=300;aim([1185,-685/math.sin(math.radians(35)),0]);render('native-context-proposal.png')
        new=[o for o in meshes if o.name.startswith('Inferred')]
        for obj in new:obj.hide_render=True
        render('native-context-baseline.png')
        for obj in new:obj.hide_render=False
        bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'context-model.blend'),compress=True)
        (dest/'manifest.json').write_text(json.dumps(dict(status='PRIVATE STATIC SUPPORT REVIEW; incomplete cart motion',source_model_sha256=manifest['model_sha256'],context_manifest_sha256=sha(BASE/'cask-tree-context-v1/context.json'),editable_sha256=sha(dest/'context-model.blend'),source_camera_first=True,assembly_mesh_objects=len(meshes),context_mesh_objects=sum(o.type=='MESH'for o in trees),limits=['Inferred support, not observed attachment.','Endpoint only; animated rope and cask assembly unresolved.','Original shared tree geometry and frozen barrel payload preserved.']),indent=2)+'\n')
    finally:release()
if __name__=='__main__':main()

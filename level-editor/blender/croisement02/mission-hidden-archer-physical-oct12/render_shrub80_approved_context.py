"""Review approved shrub/archer contact in current placements; requires shared lease."""
from pathlib import Path
import bpy,json,math,hashlib
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02'
INPUT=BASE/'shrub80-contact-evidence-transfer-oct13-v1'
EXPORT=BASE/'mission-hidden-archer-physical-oct12-v1/approved03-04-textures-v1/private-phase-integration-v1/exports-v1'
OUT=BASE/'shrub80-current-contact-reconciliation-v1/saved-context-v1'
OUT.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
receipt=json.loads((OUT.parent/'report.json').read_text())
model=INPUT/'canonical-shrub80/model.glb'
assert sha(model)==receipt['receiver']['model_sha256']
t=receipt['receiver']['placement']['transform']
s,c=math.sin(math.radians(35)),math.cos(math.radians(35))
ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));rows=[]
for phase in ['initial','transition-0','transition-1','applied']:
    approved=next(r for r in receipt['phase_exports'] if r['phase']==phase)
    archer=EXPORT/f'04-{phase}.glb';assert sha(archer)==approved['model_sha256']
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    bpy.ops.import_scene.gltf(filepath=str(model))
    for obj in list(bpy.context.scene.objects):
        if obj.parent is None: obj.location+=Vector((t['dx'],-t['dy']/s,t['dz']))
    bpy.ops.import_scene.gltf(filepath=str(archer))
    scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=16
    scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True
    scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1)
    scene.world.node_tree.nodes['Background'].inputs[1].default_value=.5
    scene.view_settings.view_transform='Standard';scene.view_settings.look='None'
    scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA'
    scene.render.resolution_x=768;scene.render.resolution_y=768;scene.render.resolution_percentage=100
    bpy.ops.object.camera_add();camera=bpy.context.object;scene.camera=camera;camera.data.type='ORTHO';camera.data.clip_end=1000
    for label,x,y,depth,scale,angle in [('native-context',70,920,1390,180,0),('native-contact',39.5,944.5,1389.7,16,0),('oblique-contact',39.5,944.5,1389.7,16,45)]:
        center=Vector((x,-(s*y+c*depth),-c*y+s*depth));turn=Matrix.Rotation(math.radians(angle),3,'Z')
        direction=turn@ray;camera.location=center+direction*150
        camera.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler()
        camera.data.ortho_scale=scale;scene.render.filepath=str(OUT/f'{phase}-{label}.png');bpy.ops.render.render(write_still=True)
        rows.append(dict(phase=phase,view=label,path=scene.render.filepath))
(OUT/'manifest.json').write_text(json.dumps(dict(status='PENDING_VISUAL_REVIEW',rows=rows,limits=['Only approved archer04 and current shrub80 are present; other neighbors and actors excluded.','The one-cell foliage overlap is explicitly approved, not erased.','Ambient environment used for saved materials; not a native pixel color parity proof.']),indent=2)+'\n')

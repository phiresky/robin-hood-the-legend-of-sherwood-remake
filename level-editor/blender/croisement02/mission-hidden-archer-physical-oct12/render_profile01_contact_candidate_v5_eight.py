"""Saved material, directional solid and parent context of two contact poses."""
from pathlib import Path
import hashlib, json, math
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / 'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v5'
OUT = BASE / 'saved-review-eight-v1'
OUT.mkdir(exist_ok=False)
frames = json.loads((BASE / 'temporal-v1/report.json').read_text())['frames']
s, c = math.sin(math.radians(35)), math.cos(math.radians(35))
right, up, ray = Vector((1,0,0)), Vector((0,s,c)), Vector((0,-c,s))
center = Vector((189, -s*125-c*552, -c*125+s*552))
rows = []
for phase in [0, 7]:
    model = Path(frames[phase]['model']['path'])
    assert hashlib.sha256(model.read_bytes()).hexdigest() == frames[phase]['model']['sha256']
    for mode in ['textured', 'solid', 'context']:
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete(use_global=False)
        bpy.ops.import_scene.gltf(filepath=str(model))
        scene = bpy.context.scene
        for obj in scene.objects:
            if obj.type != 'MESH':
                continue
            keys = obj.data.shape_keys
            if keys:
                keys.animation_data_clear()
                for i, key in enumerate(keys.key_blocks):
                    if i:
                        key.value = float(phase > 0 and i == phase)
            if mode != 'context' and not obj.name.startswith('Reconstructed '):
                obj.hide_render = True
            if mode == 'solid' and not obj.hide_render:
                material = bpy.data.materials.new('Neutral geometry ' + obj.name)
                material.use_nodes = True
                bsdf = material.node_tree.nodes.get('Principled BSDF')
                bsdf.inputs['Base Color'].default_value = (.35,.5,.27,1) if 'owner' in obj.name else (.45,.45,.45,1)
                bsdf.inputs['Roughness'].default_value = .8
                for slot in obj.material_slots:
                    slot.material = material
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = 24
        scene.cycles.transparent_max_bounces = 128
        scene.render.threads_mode = 'FIXED'
        scene.render.threads = 2
        scene.render.film_transparent = True
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGBA'
        scene.render.resolution_percentage = 100
        scene.render.resolution_x = scene.render.resolution_y = 512
        scene.world.use_nodes = True
        scene.world.node_tree.nodes['Background'].inputs[1].default_value = .12 if mode == 'solid' else .7
        scene.view_settings.view_transform = 'Standard'
        scene.view_settings.look = 'None'
        if mode == 'solid':
            bpy.ops.object.light_add(type='AREA', location=center + ray*80 + right*40 + up*70)
            light = bpy.context.object
            light.data.energy = 50000
            light.data.shape = 'DISK'
            light.data.size = 55
            light.rotation_euler = (center-light.location).to_track_quat('-Z','Y').to_euler()
        bpy.ops.object.camera_add()
        camera = bpy.context.object
        scene.camera = camera
        camera.data.type = 'ORTHO'
        camera.data.clip_end = 2000
        for angle in range(0, 360, 45):
            turn = Matrix.Rotation(math.radians(angle), 3, 'Z')
            direction = turn @ ray
            camera.location = center + direction*300
            camera.rotation_euler = Matrix((turn@right, turn@up, direction)).transposed().to_euler()
            camera.data.ortho_scale = 52 if mode != 'context' else 90
            target = OUT / f'phase{phase:02}-{mode}-{angle}.png'
            scene.render.filepath = str(target)
            bpy.ops.render.render(write_still=True)
            rows.append(dict(phase=phase, mode=mode, angle=angle, path=str(target), sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
(OUT/'manifest.json').write_text(json.dumps(dict(status='PRIVATE_GEOMETRY_REVIEW_PENDING', models=[frames[i]['model'] for i in [0,7]], rows=rows, limits=['Original art camera is angle zero.', 'Green owner and gray receiver are separate closed physical foliage bodies; their attachment is inferred foliage, not observed wood.', 'Rear appearance remains unapproved gray.', 'Ideal CPU source checks passed; GPU fidelity is not established.']),indent=2)+'\n')

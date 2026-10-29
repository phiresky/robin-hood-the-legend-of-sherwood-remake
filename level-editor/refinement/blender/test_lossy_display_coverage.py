"""Verify that derivative comparisons render glTF cutouts, blends and sidedness."""
import math
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lossy_assets import build_material, apply_display_coverage
from render_slots import acquire

acquire()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 8
scene.render.film_transparent = True
scene.render.resolution_x = scene.render.resolution_y = 32
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
scene.world = None
mesh = bpy.data.meshes.new('cutout')
mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
uv = mesh.uv_layers.new(name='UVMap')
for row, value in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
    row.uv = value
obj = bpy.data.objects.new('cutout', mesh)
scene.collection.objects.link(obj)
camera = bpy.data.objects.new('camera', bpy.data.cameras.new('camera'))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.type = 'ORTHO'
camera.data.ortho_scale = 2
camera.location = (0, 0, 2)

with tempfile.TemporaryDirectory(prefix='lossy-coverage-') as folder:
    path = Path(folder)
    rgba = np.full((2, 2, 4), 255, np.uint8)
    rgba[:, 0, 3] = 0
    Image.fromarray(rgba).save(path / 'alpha.png')
    image = bpy.data.images.load(str(path / 'alpha.png'))
    image.alpha_mode = 'STRAIGHT'

    def render(description, name, backside=False):
        material = build_material(name, image, 'UVMap', 'Closest', 'EXTEND', emission_from='Color')
        apply_display_coverage(material, description)
        mesh.materials.clear()
        mesh.materials.append(material)
        camera.location.z = -2 if backside else 2
        camera.rotation_euler.x = math.pi if backside else 0
        scene.render.filepath = str(path / (name + '.png'))
        bpy.ops.render.render(write_still=True)
        return np.asarray(Image.open(scene.render.filepath))[:, :, 3]

    mask = render({'alphaMode': 'MASK'}, 'mask')
    assert mask[16, 8] == 0 and mask[16, 24] == 255
    assert not render({'alphaMode': 'MASK'}, 'back', backside=True).any()
    double = render({'alphaMode': 'MASK', 'doubleSided': True}, 'double', backside=True)
    assert double[16, 8] == 0 and double[16, 24] == 255
    opaque = render({'alphaMode': 'OPAQUE'}, 'opaque')
    assert opaque[16, 8] == opaque[16, 24] == 255
    rgba[:, :, 3] = 64
    Image.fromarray(rgba).save(path / 'alpha.png')
    image.reload()
    blend = render({'alphaMode': 'BLEND'}, 'blend')
    assert abs(int(blend[16, 16]) - 64) <= 1
print('PASS: cutout holes, one-sided backs, double-sided fronts, opaque ownership and blended alpha')

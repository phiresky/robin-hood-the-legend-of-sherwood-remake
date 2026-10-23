"""Editable .blend master for an approved mission-state GLB (one render-slot lease): import the saved GLB, pack its images,
save the .blend, then re-export a GLB from that .blend into the lane and record it. compare_master.py checks content
equivalence (sorted triangle positions/UVs per material, image bytes). Usage: blender -b --python build_master.py -- in.glb out.blend reexport.glb"""
import bpy, sys
sys.path.insert(0, '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/refinement')
from render_slots import acquire, release
a = sys.argv[sys.argv.index('--') + 1:]
acquire()
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=a[0])
    for im in bpy.data.images:
        if not im.packed_file: im.pack()
    bpy.ops.wm.save_as_mainfile(filepath=a[1], compress=True)
    bpy.ops.export_scene.gltf(filepath=a[2], export_format='GLB', export_extras=True, export_yup=True, export_apply=False, export_animations=False)
    print('MASTER_OK', a[1], flush=True)
finally:
    release()

"""Blender: import a candidate GLB and save it as the editable master .blend (images packed, provenance text block).
Usage: blender --background --factory-startup --python make_master.py -- <model.glb> <build.json> <out.blend>"""
import sys, json, hashlib, bpy
glb, build, out = sys.argv[sys.argv.index('--') + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
for im in bpy.data.images:
    if not im.packed_file: im.pack()
t = bpy.data.texts.new('provenance.json')
t.write(json.dumps(dict(source_glb=glb, source_glb_sha256=hashlib.sha256(open(glb, 'rb').read()).hexdigest(),
                        build=json.load(open(build)),
                        note='Editable private border foliage crown. Front UVs are native screen-projection UVs; '
                             'keep them when editing geometry along camera rays. Re-export with the glTF exporter '
                             '(+Y up, extras on) and re-run the editor loader gate.'), indent=1))
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
print('MASTER', out, len(bpy.data.objects), [o.name for o in bpy.data.objects])

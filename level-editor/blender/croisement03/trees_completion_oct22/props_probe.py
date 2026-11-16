"""Read-only: print custom properties of mesh objects (never saves). blender -b <blend> --python props_probe.py -- <out.json>"""
import bpy, sys, json
out = sys.argv[sys.argv.index('--') + 1]
res = {o.name: {k: (o[k] if isinstance(o[k], (int, float, str)) else str(o[k])) for k in o.keys()} for o in bpy.data.objects if o.type == 'MESH'}
json.dump(res, open(out, 'w'), indent=1); print('PROPS_OK')

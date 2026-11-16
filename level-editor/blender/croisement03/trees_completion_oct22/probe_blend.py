"""Read-only material/face probe of a saved .blend (never saves). No rendering, so no render slot.
blender --background --factory-startup <file.blend> --python probe_blend.py -- <out.json>"""
import bpy, sys, json, hashlib
import numpy as np
out = sys.argv[sys.argv.index('--') + 1]
res = {'blend': bpy.data.filepath, 'objects': [], 'materials': {}}
def img_of(m):
    if not m or not m.use_nodes: return None
    for n in m.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image: return n.image
    return None
for o in bpy.data.objects:
    if o.type != 'MESH': continue
    me = o.data
    counts = {}
    for p in me.polygons:
        mn = me.materials[p.material_index].name if me.materials and p.material_index < len(me.materials) and me.materials[p.material_index] else None
        counts[mn] = counts.get(mn, 0) + 1
    res['objects'].append({'name': o.name, 'faces': len(me.polygons), 'verts': len(me.vertices), 'hidden_render': o.hide_render,
                           'parent': o.parent.name if o.parent else None, 'uv_layers': [u.name for u in me.uv_layers],
                           'color_attrs': [a.name for a in me.color_attributes], 'faces_by_material': counts,
                           'collections': [c.name for c in o.users_collection]})
for m in bpy.data.materials:
    im = img_of(m)
    d = {'image': im.name if im else None}
    if im is not None:
        px = np.array(im.pixels[:]).reshape(-1, 4) if im.size[0] else np.zeros((0, 4))
        a = px[:, 3] > 0
        rgb = (px[:, :3] * 255).round()
        gray = a & (np.ptp(rgb, axis=1) <= 2)
        d.update(size=list(im.size), packed=bool(im.packed_file), opaque_texels=int(a.sum()), neutral_gray_texels=int(gray.sum()))
        if gray.any():
            vals, cnt = np.unique(rgb[gray][:, 0], return_counts=True)
            d['gray_values_top'] = [[int(v), int(c)] for v, c in sorted(zip(vals, cnt), key=lambda t: -t[1])[:5]]
    else:
        bsdf = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if m.use_nodes else None
        d['base_color'] = list(bsdf.inputs['Base Color'].default_value) if bsdf else list(m.diffuse_color)
    res['materials'][m.name] = d
json.dump(res, open(out, 'w'), indent=1)
print('PROBE_OK', out)

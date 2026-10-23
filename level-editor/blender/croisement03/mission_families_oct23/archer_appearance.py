#!/usr/bin/env python3
"""Appearance variants of the APPROVED archer cover geometry v3 (round-3 receipt gallery-v3/user-approval-oct23-v1.json).

The v3 index buffer holds, per native pixel, 2 front triangles (native texels) then 2 back triangles (cushion back and
hidden flanks, inferred). This tool splits that index buffer into two primitives that share the SAME position/UV accessors
(positions, UVs and the triangle set are identical to the approved model) and gives the back primitive its own material
and texture:
  front   - the keyed native frame, exactly the approved texture bytes (protected, never edited)
  A       - back texture = the native frame (the approved v3 appearance as built: mirrored native texels)
  B       - back texture = native RGB x 0.72 (shaded leaf undersides) on texels >= 3 px inside the silhouette (EDT), native
            elsewhere: back and front meet at the silhouette (zero cushion depth) and depth ties there must not show a
            different colour in the game camera; alpha/mask identical
Usage: archer_appearance.py approved.glb out.glb A|B
"""
import io, json, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent)); import glbio
src, out, variant = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
doc, binc = glbio.load(src)
assert len(doc['meshes'][0]['primitives']) == 1 and len(doc['meshes']) == 1, 'expects the stake-free v3 model (option A, no stakes)'
p = doc['meshes'][0]['primitives'][0]; idx = glbio.accessor(doc, binc, p['indices']).astype(np.uint32)
assert len(idx) % 12 == 0
q = idx.reshape(-1, 12); front = np.ascontiguousarray(q[:, :6]).ravel(); back = np.ascontiguousarray(q[:, 6:]).ravel()
img = doc['images'][0]; native = glbio.view_bytes(doc, binc, img['bufferView'])
a = np.array(Image.open(io.BytesIO(native)).convert('RGBA')); b = a.copy()
if variant == 'B':
    from scipy import ndimage
    deep = ndimage.distance_transform_edt(np.pad(a[..., 3] > 0, 1))[1:-1, 1:-1] >= 3
    b[deep, :3] = np.clip(np.rint(a[deep, :3] * 0.72), 0, 255).astype(np.uint8)
buf = io.BytesIO(); Image.fromarray(b, 'RGBA').save(buf, 'PNG'); backpng = native if variant == 'A' else buf.getvalue()
orig = json.loads(json.dumps(doc))
views = [dict(v) for v in doc['bufferViews']]; blob = bytearray(binc)
def add(data):
    while len(blob) % 4: blob.append(0)
    views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data))); blob.extend(data); return len(views) - 1
acc = doc['accessors']
acc.append(dict(bufferView=add(front.tobytes()), componentType=5125, count=len(front), type='SCALAR'))
acc.append(dict(bufferView=add(back.tobytes()), componentType=5125, count=len(back), type='SCALAR'))
biv = add(backpng)
doc['images'].append(dict(name=img['name'].replace('-native', '') + f'-back-{variant}', mimeType='image/png', bufferView=biv))
doc['textures'].append(dict(sampler=0, source=len(doc['images']) - 1))
m0 = doc['materials'][0]; back_mat = json.loads(json.dumps(m0)); back_mat['name'] = m0['name'].replace('exact native', f'inferred back {variant}')
back_mat['pbrMetallicRoughness']['baseColorTexture'] = dict(index=len(doc['textures']) - 1); doc['materials'].append(back_mat)
doc['meshes'][0]['primitives'] = [dict(p, indices=len(acc) - 2, material=0), dict(p, indices=len(acc) - 1, material=1)]
doc['nodes'][0].setdefault('extras', {})['appearance_variant'] = variant
doc['bufferViews'] = views; doc['buffers'] = [dict(byteLength=len(blob))]
glbio.write(out, doc, bytes(blob))
d2, b2 = glbio.load(out)
tri = lambda d, bb, ps: np.sort(np.concatenate([glbio.accessor(d, bb, x['indices']).reshape(-1, 3) for x in ps]), axis=1)
t1 = tri(orig, binc, [p]); t2 = tri(d2, b2, d2['meshes'][0]['primitives'])
same = np.array_equal(t1[np.lexsort(t1.T[::-1])], t2[np.lexsort(t2.T[::-1])])
pos_same = glbio.accessor(d2, b2, p['attributes']['POSITION']).tobytes() == glbio.accessor(orig, binc, p['attributes']['POSITION']).tobytes()
uv_same = glbio.accessor(d2, b2, p['attributes']['TEXCOORD_0']).tobytes() == glbio.accessor(orig, binc, p['attributes']['TEXCOORD_0']).tobytes()
front_bytes = glbio.view_bytes(d2, b2, d2['images'][0]['bufferView']) == native
assert same and pos_same and uv_same and front_bytes
print(json.dumps(dict(source=src, source_sha256=hashlib.sha256(open(src, 'rb').read()).hexdigest(), out=str(out), sha256=hashlib.sha256(out.read_bytes()).hexdigest(), variant=variant,
                      front_tris=len(front) // 3, back_tris=len(back) // 3, triangle_set_identical=bool(same), positions_identical=bool(pos_same), uvs_identical=bool(uv_same), native_texture_bytes_identical=bool(front_bytes))))

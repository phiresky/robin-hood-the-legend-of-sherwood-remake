"""CPU structural comparison of two GLBs: JSON key diff, per-accessor data equality, image bytes equality.
python3 -I glb_compare.py <a.glb> <b.glb> <out.json>"""
import json, struct, sys, hashlib
def load(p):
    raw = open(p, 'rb').read(); n = struct.unpack_from('<I', raw, 12)[0]; doc = json.loads(raw[20:20 + n])
    off = 20 + n; bl = struct.unpack_from('<I', raw, off)[0]; binc = raw[off + 8: off + 8 + bl]
    return raw, doc, binc
def view(doc, binc, i):
    bv = doc['bufferViews'][i]; o = bv.get('byteOffset', 0); return binc[o:o + bv['byteLength']]
def acc_bytes(doc, binc, a):
    acc = doc['accessors'][a]
    if 'bufferView' not in acc: return b''
    v = view(doc, binc, acc['bufferView']); comp = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}[acc['componentType']]
    n = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[acc['type']]
    bs = doc['bufferViews'][acc['bufferView']].get('byteStride', comp * n); o = acc.get('byteOffset', 0)
    return b''.join(v[o + k * bs: o + k * bs + comp * n] for k in range(acc['count']))
ra, a, ba = load(sys.argv[1]); rb, b, bb = load(sys.argv[2])
def meshsig(doc, binc):
    out = []
    for m in doc.get('meshes', []):
        for p in m['primitives']:
            out.append({k: hashlib.sha256(acc_bytes(doc, binc, v)).hexdigest() for k, v in sorted(p['attributes'].items())} |
                       {'indices': hashlib.sha256(acc_bytes(doc, binc, p['indices'])).hexdigest() if 'indices' in p else None, 'material': p.get('material')})
    return out
def imgsig(doc, binc):
    return [hashlib.sha256(view(doc, binc, im['bufferView'])).hexdigest() if 'bufferView' in im else im.get('uri') for im in doc.get('images', [])]
res = {'a': sys.argv[1], 'b': sys.argv[2], 'a_sha256': hashlib.sha256(ra).hexdigest(), 'b_sha256': hashlib.sha256(rb).hexdigest(),
       'top_keys_a': sorted(a), 'top_keys_b': sorted(b),
       'mesh_primitives_equal': meshsig(a, ba) == meshsig(b, bb), 'primitive_count': [len(meshsig(a, ba)), len(meshsig(b, bb))],
       'images_equal': imgsig(a, ba) == imgsig(b, bb), 'image_count': [len(a.get('images', [])), len(b.get('images', []))],
       'materials_equal': a.get('materials') == b.get('materials'), 'samplers_textures_equal': (a.get('samplers'), a.get('textures')) == (b.get('samplers'), b.get('textures')),
       'nodes_equal': a.get('nodes') == b.get('nodes'), 'node_count': [len(a.get('nodes', [])), len(b.get('nodes', []))]}
if not res['nodes_equal']:
    diffs = []
    for i, (x, y) in enumerate(zip(a.get('nodes', []), b.get('nodes', []))):
        if x != y: diffs.append({'node': i, 'a': {k: v for k, v in x.items() if x.get(k) != y.get(k)}, 'b': {k: v for k, v in y.items() if x.get(k) != y.get(k)}})
    res['node_diffs_first'] = diffs[:6]; res['node_diff_count'] = len(diffs)
json.dump(res, open(sys.argv[3], 'w'), indent=1); print(json.dumps({k: v for k, v in res.items() if k not in ('node_diffs_first',)}))

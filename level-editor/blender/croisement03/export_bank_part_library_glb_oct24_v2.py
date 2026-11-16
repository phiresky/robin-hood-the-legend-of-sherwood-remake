"""v2 of export_bank_part_library_glb_oct24.py: also handles single-part assets (buffer 0 kept when no retained view uses it).

Replace ONE part mesh of an installed multi-part library GLB with a user-approved candidate mesh (pure Python, no Blender).

Usage: python3 export_bank_part_library_glb_oct24_v2.py <installed model.glb> <part node> <approved.glb> <origin x,y,z> <out dir>
Writes <out dir>/model.glb and <out dir>/export-report.json (the out dir must not exist).

Library shape kept exactly: every node (names, extras such as asset_group / source_obstacle, hierarchy, TRS),
scene 'default', and every other part's mesh, accessors, bufferViews, materials, textures, samplers, images and
external buffer/image URIs (shared library blobs) are left as they are. Only the target part node's mesh gets new
primitives built from the approved GLB:
  * approved vertices -> approved glTF world (node chain) -> Z-up scene coordinates (x, -z, y) -> minus the
    installed placement origin (descriptor source_origin_scene), i.e. the vertex frame of the installed rows under
    the 'map' wrapper; when the approved node chain is the Z-up wrapper rotation (composite within 1e-6 of the
    identity) the raw approved accessor values are used, so normals/UVs are byte copies;
  * approved materials are copied (name, colour factors, textures with their images embedded) with
    KHR_materials_unlit added: the library rows are unlit. v2: a material shaded by an emission texture (and no
    base colour texture) gets that texture as its unlit base colour, factor = emissive factor.
Accessors / bufferViews / materials / textures / samplers / images no longer referenced are dropped, keeping the
order of everything that stays; the embedded BIN keeps the bytes of every retained bufferView (offsets of views
before the first dropped one are unchanged). Descriptor 'resources' must be filtered to the URIs still referenced
(reported as 'external_uris'); for a group whose other parts still use the shared atlas and blob nothing changes.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_glb(path):
    raw = Path(path).read_bytes()
    magic, version, total = struct.unpack_from('<4sII', raw, 0)
    assert magic == b'glTF' and version == 2 and total == len(raw), path
    n, kind = struct.unpack_from('<II', raw, 12)
    assert kind == 0x4E4F534A
    doc = json.loads(raw[20:20 + n])
    off = 20 + n
    binary = None
    if off < len(raw):
        bl, bk = struct.unpack_from('<II', raw, off)
        assert bk == 0x004E4942
        binary = raw[off + 8:off + 8 + bl]
    buffers = []
    for b in doc['buffers']:
        if 'uri' in b:
            assert not b['uri'].startswith('data:'), 'data URIs unsupported'
            buffers.append((Path(path).parent / b['uri']).resolve(strict=True).read_bytes())
        else:
            assert binary is not None
            buffers.append(binary)
    return doc, buffers


def accessor(doc, buffers, i):
    a = doc['accessors'][i]
    assert 'sparse' not in a
    bv = doc['bufferViews'][a['bufferView']]
    dt = np.dtype(CT[a['componentType']])
    k = NC[a['type']]
    start = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride') or dt.itemsize * k
    data = buffers[bv['buffer']]
    rows = np.frombuffer(data, np.uint8, count=stride * (a['count'] - 1) + dt.itemsize * k, offset=start)
    out = np.lib.stride_tricks.as_strided(rows, shape=(a['count'], dt.itemsize * k), strides=(stride, 1)).copy()
    return out.view(dt).reshape(a['count'], k)


def quat_matrix(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def node_matrix(node):
    if 'matrix' in node:
        return np.array(node['matrix'], float).reshape(4, 4).T
    M = np.eye(4)
    M[:3, :3] = quat_matrix(node.get('rotation', [0, 0, 0, 1])) @ np.diag(node.get('scale', [1, 1, 1]))
    M[:3, 3] = node.get('translation', [0, 0, 0])
    return M


def world_matrices(doc):
    parent = {c: i for i, n in enumerate(doc['nodes']) for c in n.get('children', [])}
    def world(i):
        M = node_matrix(doc['nodes'][i])
        return world(parent[i]) @ M if i in parent else M
    return {i: world(i) for i in range(len(doc['nodes']))}


ZUP = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)  # glTF Y-up -> scene Z-up: (x, y, z) -> (x, -z, y)


def approved_primitives(path):
    """[(attributes {name: array}, indices, material dict, material images)] in the installed vertex frame (before origin)."""
    doc, buffers = read_glb(path)
    W = world_matrices(doc)
    mesh_nodes = [i for i, n in enumerate(doc['nodes']) if 'mesh' in n]
    assert len(mesh_nodes) == 1, 'approved GLB must hold exactly one mesh node'
    i = mesh_nodes[0]
    M = W[i]
    L = ZUP @ M[:3, :3]
    T = ZUP @ M[:3, 3]
    identity = bool(np.abs(L - np.eye(3)).max() < 1e-6 and np.abs(T).max() < 1e-6)
    prims = []
    for p in doc['meshes'][doc['nodes'][i]['mesh']]['primitives']:
        assert p.get('mode', 4) == 4 and 'targets' not in p
        attrs = {}
        for name, ai in p['attributes'].items():
            arr = accessor(doc, buffers, ai)
            if not identity and name == 'POSITION':
                arr = (arr.astype(np.float64) @ L.T + T).astype(np.float32)
            elif not identity and name in ('NORMAL', 'TANGENT'):
                n3 = arr[:, :3].astype(np.float64) @ np.linalg.inv(L).T
                n3 /= np.linalg.norm(n3, axis=1, keepdims=True)
                arr = np.c_[n3, arr[:, 3:]].astype(np.float32) if name == 'TANGENT' else n3.astype(np.float32)
            attrs[name] = arr
        idx = accessor(doc, buffers, p['indices']).reshape(-1) if 'indices' in p else np.arange(len(attrs['POSITION']))
        mat = doc['materials'][p['material']] if 'material' in p else {'name': 'default'}
        prims.append((attrs, idx, mat))
    return doc, buffers, prims, {'node_world_to_zup_identity': identity, 'approved_mesh_node': doc['nodes'][i].get('name')}


def build(installed, part, approved, origin, out):
    installed, approved, out = Path(installed), Path(approved), Path(out)
    assert not out.exists(), out
    doc, buffers = read_glb(installed)
    embedded = [i for i, b in enumerate(doc['buffers']) if 'uri' not in b]
    assert embedded == [0], 'installed GLB must carry its BIN chunk as buffer 0'
    pn = [i for i, n in enumerate(doc['nodes']) if n.get('name') == part]
    assert len(pn) == 1 and 'mesh' in doc['nodes'][pn[0]], part
    mesh_index = doc['nodes'][pn[0]]['mesh']
    assert sum(1 for n in doc['nodes'] if n.get('mesh') == mesh_index) == 1, 'target mesh shared by several nodes'
    before = json.loads(json.dumps(doc))
    adoc, abuf, prims, frame = approved_primitives(approved)
    origin = np.asarray(origin, np.float64)

    # ---- drop the old primitives, then everything only they referenced (order of the rest preserved)
    doc['meshes'][mesh_index]['primitives'] = []
    used_acc = {a for m in doc['meshes'] for p in m['primitives'] for a in list(p['attributes'].values()) + ([p['indices']] if 'indices' in p else [])}
    used_mat = {p['material'] for m in doc['meshes'] for p in m['primitives'] if 'material' in p}
    acc_map = {o: n for n, o in enumerate(sorted(used_acc))}
    mat_map = {o: n for n, o in enumerate(sorted(used_mat))}
    doc['accessors'] = [doc['accessors'][o] for o in sorted(used_acc)]
    for m in doc['meshes']:
        for p in m['primitives']:
            p['attributes'] = {k: acc_map[v] for k, v in p['attributes'].items()}
            if 'indices' in p:
                p['indices'] = acc_map[p['indices']]
            if 'material' in p:
                p['material'] = mat_map[p['material']]
    doc['materials'] = [doc['materials'][o] for o in sorted(used_mat)]
    used_tex = set()
    def walk_textures(value):
        if isinstance(value, dict):
            if 'index' in value and set(value) <= {'index', 'texCoord', 'scale', 'strength', 'extensions', 'extras'}:
                used_tex.add(value['index'])
            for v in value.values():
                walk_textures(v)
        elif isinstance(value, list):
            for v in value:
                walk_textures(v)
    walk_textures(doc['materials'])
    tex_map = {o: n for n, o in enumerate(sorted(used_tex))}
    def remap_textures(value):
        if isinstance(value, dict):
            if 'index' in value and set(value) <= {'index', 'texCoord', 'scale', 'strength', 'extensions', 'extras'}:
                value['index'] = tex_map[value['index']]
            for v in value.values():
                remap_textures(v)
        elif isinstance(value, list):
            for v in value:
                remap_textures(v)
    remap_textures(doc['materials'])
    textures = [doc['textures'][o] for o in sorted(used_tex)] if used_tex else []
    used_img = sorted({t['source'] for t in textures})
    used_smp = sorted({t['sampler'] for t in textures if 'sampler' in t})
    img_map = {o: n for n, o in enumerate(used_img)}
    smp_map = {o: n for n, o in enumerate(used_smp)}
    for t in textures:
        t['source'] = img_map[t['source']]
        if 'sampler' in t:
            t['sampler'] = smp_map[t['sampler']]
    images = [doc['images'][o] for o in used_img]
    samplers = [doc['samplers'][o] for o in used_smp]
    used_bv = sorted({a['bufferView'] for a in doc['accessors']} | {im['bufferView'] for im in images if 'bufferView' in im})
    bv_map = {o: n for n, o in enumerate(used_bv)}
    views = [doc['bufferViews'][o] for o in used_bv]
    for a in doc['accessors']:
        a['bufferView'] = bv_map[a['bufferView']]
    for im in images:
        if 'bufferView' in im:
            im['bufferView'] = bv_map[im['bufferView']]
    # buffer 0 (the embedded BIN) always stays, also when the replaced part was the asset's only mesh (single-part
    # assets such as croisement03-group-052: nothing else references it before the approved primitives are added)
    assert 'uri' not in doc['buffers'][0], 'buffer 0 must be the embedded BIN'
    used_buf = sorted({v['buffer'] for v in views} | {0})
    buf_map = {o: n for n, o in enumerate(used_buf)}
    doc['buffers'] = [doc['buffers'][o] for o in used_buf]
    buffers = [buffers[o] for o in used_buf]
    for v in views:
        v['buffer'] = buf_map[v['buffer']]
    # embedded BIN: retained views copied verbatim in their original order; unchanged offsets up to the first gap
    old_bin = buffers[0]
    new_bin = bytearray()
    for v in sorted((v for v in views if v['buffer'] == 0), key=lambda v: v.get('byteOffset', 0)):
        start = v.get('byteOffset', 0)
        new_bin += b'\0' * (-len(new_bin) % 4)
        if start >= len(new_bin) and all(b == 0 for b in old_bin[len(new_bin):start]):
            new_bin += old_bin[len(new_bin):start]  # keep the original padding/offset when nothing dropped before it
        v['byteOffset'] = len(new_bin)
        new_bin += old_bin[start:start + v['byteLength']]

    # ---- approved primitives into the part mesh
    def add_view(data, target=None):
        nonlocal new_bin
        new_bin += b'\0' * (-len(new_bin) % 4)
        view = {'buffer': 0, 'byteLength': len(data), 'byteOffset': len(new_bin)}
        if target:
            view['target'] = target
        new_bin += data
        views.append(view)
        return len(views) - 1

    def add_accessor(arr, ctype, kind, target, name, minmax=False):
        arr = np.ascontiguousarray(arr.astype(CT[ctype]))
        acc = {'name': name, 'type': kind, 'componentType': ctype, 'count': int(arr.shape[0]),
               'bufferView': add_view(arr.tobytes(), target)}
        if minmax:
            acc['min'] = [float(x) for x in arr.min(0)]
            acc['max'] = [float(x) for x in arr.max(0)]
        doc['accessors'].append(acc)
        return len(doc['accessors']) - 1

    image_cache = {}
    def copy_texture(info):
        tex = adoc['textures'][info['index']]
        src = tex['source']
        if src not in image_cache:
            im = adoc['images'][src]
            assert 'bufferView' in im, 'approved image must be embedded'
            bv = adoc['bufferViews'][im['bufferView']]
            data = abuf[bv['buffer']][bv.get('byteOffset', 0):bv.get('byteOffset', 0) + bv['byteLength']]
            images.append({k: v for k, v in im.items() if k in ('name', 'mimeType')} | {'bufferView': add_view(data)})
            image_cache[src] = len(images) - 1
        entry = {'source': image_cache[src]}
        if 'sampler' in tex:
            samplers.append(dict(adoc['samplers'][tex['sampler']]))
            entry['sampler'] = len(samplers) - 1
        textures.append(entry)
        return dict(info, index=len(textures) - 1)

    report_prims = []
    emissive_to_base = []
    for k, (attrs, idx, mat) in enumerate(prims):
        new_attrs = {}
        P = attrs['POSITION'].astype(np.float64) - origin
        Pf = P.astype(np.float32)
        assert np.abs(Pf.astype(np.float64) - P).max() < 1e-4
        new_attrs['POSITION'] = add_accessor(Pf, 5126, 'VEC3', 34962, f'{part}-position-{k}', minmax=True)
        for name in sorted(attrs):
            if name == 'POSITION':
                continue
            arr = attrs[name]
            ctype = {np.dtype(np.float32): 5126, np.dtype(np.uint16): 5123, np.dtype(np.uint8): 5121}[arr.dtype]
            new_attrs[name] = add_accessor(arr, ctype, {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4'}[arr.shape[1]], 34962,
                                           f'{part}-{name.lower()}-{k}')
        nverts = len(Pf)
        ictype = 5123 if nverts < 65536 else 5125
        iacc = add_accessor(idx.reshape(-1, 1), ictype, 'SCALAR', 34963, f'{part}-indices-{k}')
        m = json.loads(json.dumps(mat))
        if 'emissiveTexture' in m and 'baseColorTexture' not in m.get('pbrMetallicRoughness', {}):
            # Blender emission-shaded candidate (appearance bake): the unlit library row shows the emission texture as
            # its base colour (factor = emissive factor); the PBR base factor of the review shading is not used unlit.
            pbr = m.setdefault('pbrMetallicRoughness', {})
            pbr['baseColorTexture'] = m['emissiveTexture']
            pbr['baseColorFactor'] = list(m.get('emissiveFactor', [1, 1, 1])) + [1]
            emissive_to_base.append(m.get('name'))
        for key in ('pbrMetallicRoughness',):
            if key in m:
                for tkey in ('baseColorTexture', 'metallicRoughnessTexture'):
                    if tkey in m[key]:
                        m[key][tkey] = copy_texture(m[key][tkey])
        for tkey in ('normalTexture', 'occlusionTexture', 'emissiveTexture'):
            m.pop(tkey, None)  # unlit: only base colour is used
        m.setdefault('extensions', {})['KHR_materials_unlit'] = {}
        doc['materials'].append(m)
        doc['meshes'][mesh_index]['primitives'].append({'attributes': new_attrs, 'indices': iacc, 'material': len(doc['materials']) - 1, 'mode': 4})
        report_prims.append({'vertices': nverts, 'triangles': int(len(idx) // 3), 'attributes': sorted(attrs), 'material': m.get('name'),
                             'base_color_factor': m.get('pbrMetallicRoughness', {}).get('baseColorFactor')})
    doc['bufferViews'] = views
    doc['images'], doc['textures'], doc['samplers'] = images, textures, samplers
    for key in ('images', 'textures', 'samplers', 'materials'):
        if not doc[key]:
            doc.pop(key)
    used_ext = set(doc.get('extensionsUsed', [])) | {'KHR_materials_unlit'}
    doc['extensionsUsed'] = sorted(used_ext)
    new_bin += b'\0' * (-len(new_bin) % 4)
    # keep the installed key order of buffer 0 ({'byteLength'} only)
    doc['buffers'][0] = {'byteLength': len(new_bin), **{k: v for k, v in before['buffers'][0].items() if k != 'byteLength'}}

    chunk = json.dumps(doc, separators=(',', ':')).encode()
    chunk += b' ' * (-len(chunk) % 4)
    glb = struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(chunk) + 8 + len(new_bin)) + struct.pack('<II', len(chunk), 0x4E4F534A) + chunk \
        + struct.pack('<II', len(new_bin), 0x004E4942) + bytes(new_bin)
    out.mkdir(parents=True)
    (out / 'model.glb').write_bytes(glb)
    external = [b['uri'] for b in doc['buffers'] if 'uri' in b] + [im['uri'] for im in doc.get('images', []) if 'uri' in im]
    report = {'installed_model': str(installed), 'installed_model_sha256': sha(installed), 'approved_glb': str(approved),
              'approved_glb_sha256': sha(approved), 'part': part, 'origin': origin.tolist(), 'approved_frame': frame,
              'model': str(out / 'model.glb'), 'model_sha256': sha(out / 'model.glb'), 'primitives': report_prims,
              'external_uris': external, 'emissive_texture_to_unlit_base_colour': emissive_to_base,
              'retained_json_identical': {key: [json.dumps(x, sort_keys=True) for x in before[key]][:len(doc[key])] ==
                                          [json.dumps(x, sort_keys=True) for x in doc[key]][:len(doc[key])] for key in ('nodes', 'scenes')},
              'tool': str(Path(__file__).resolve()), 'tool_sha256': sha(__file__)}
    (out / 'export-report.json').write_text(json.dumps(report, indent=1) + '\n')
    return report


if __name__ == '__main__':
    a = sys.argv[1:]
    assert len(a) == 5, __doc__
    print(json.dumps(build(a[0], a[1], a[2], [float(x) for x in a[3].split(',')], a[4]), indent=1))

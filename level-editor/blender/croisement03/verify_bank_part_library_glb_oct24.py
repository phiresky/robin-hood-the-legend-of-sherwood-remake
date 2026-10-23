"""CPU verification of a part-replaced library GLB (export_bank_part_library_glb_oct24.py) against the installed
row and the user-approved candidate.

Usage: python3 verify_bank_part_library_glb_oct24.py <installed model.glb> <installed asset.json> <part node>
                                                     <approved.glb> <library model.glb> <out.json>
External URIs of the library GLB resolve against the INSTALLED model's directory (shared library blobs).

PASS requires:
  * node names + extras (asset_group on the group node, source_obstacle on parts), hierarchy and TRS, and the
    scenes array exactly equal to the installed row;
  * every OTHER part: decoded positions / UVs / indices byte-identical, accessor metadata, material, texture,
    sampler and image (URI or bytes) identical, same triangle count;
  * the replaced part: triangles (Z-up scene positions + per-corner UV0 + UV1 + normals) identical as a multiset
    to the approved GLB's world triangles (positions 1e-4 units, attributes 1e-6), all materials unlit with the
    approved names and colour factors;
  * the external URIs still referenced equal the descriptor 'resources' paths (so the descriptor stays valid).
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_bank_part_library_glb_oct24 import ZUP, accessor, read_glb, world_matrices  # noqa: E402

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_with_base(path, base_model):
    """read_glb, but external URIs resolve against base_model's directory."""
    import struct
    raw = Path(path).read_bytes()
    n = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20 + n])
    off = 20 + n
    bl = struct.unpack_from('<I', raw, off)[0]
    binary = raw[off + 8:off + 8 + bl]
    bufs = [(Path(base_model).parent / b['uri']).resolve(strict=True).read_bytes() if 'uri' in b else binary for b in doc['buffers']]
    return doc, bufs


def image_bytes(doc, bufs, i, base_model):
    im = doc['images'][i]
    if 'uri' in im:
        return 'uri:' + im['uri'], (Path(base_model).parent / im['uri']).resolve(strict=True).read_bytes()
    bv = doc['bufferViews'][im['bufferView']]
    return 'embedded', bufs[bv['buffer']][bv.get('byteOffset', 0):bv.get('byteOffset', 0) + bv['byteLength']]


def strip_acc(a):
    return {k: v for k, v in a.items() if k not in ('bufferView', 'byteOffset')}


def material_signature(doc, bufs, mi, base_model):
    m = json.loads(json.dumps(doc['materials'][mi]))
    sig = {'material': m, 'textures': []}
    def walk(value):
        if isinstance(value, dict):
            if isinstance(value.get('index'), int) and set(value) <= {'index', 'texCoord', 'scale', 'strength', 'extensions', 'extras'}:
                t = doc['textures'][value['index']]
                kind, data = image_bytes(doc, bufs, t['source'], base_model)
                im = {k: v for k, v in doc['images'][t['source']].items() if k != 'bufferView'}
                sig['textures'].append({'image': im, 'kind': kind, 'sha256': hashlib.sha256(data).hexdigest(),
                                        'sampler': doc['samplers'][t['sampler']] if 'sampler' in t else None})
                value['index'] = 'T'
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(sig['material'])
    return sig


def part_signature(doc, bufs, node_index, base_model):
    mesh = doc['meshes'][doc['nodes'][node_index]['mesh']]
    out = {'name': mesh.get('name'), 'primitives': []}
    tris = 0
    for p in mesh['primitives']:
        prim = {'mode': p.get('mode', 4), 'attributes': {}, 'material': material_signature(doc, bufs, p['material'], base_model) if 'material' in p else None}
        for k, ai in sorted(p['attributes'].items()):
            prim['attributes'][k] = {'meta': strip_acc(doc['accessors'][ai]), 'sha256': hashlib.sha256(accessor(doc, bufs, ai).tobytes()).hexdigest()}
        if 'indices' in p:
            idx = accessor(doc, bufs, p['indices'])
            prim['indices'] = {'meta': strip_acc(doc['accessors'][p['indices']]), 'sha256': hashlib.sha256(idx.tobytes()).hexdigest()}
            tris += len(idx) // 3
        out['primitives'].append(prim)
    out['triangles'] = tris
    return out


def corner_rows(doc, bufs, node_index, frame, origin):
    rows = []
    mesh = doc['meshes'][doc['nodes'][node_index]['mesh']]
    for p in mesh['primitives']:
        P = accessor(doc, bufs, p['attributes']['POSITION']).astype(np.float64)
        N = accessor(doc, bufs, p['attributes']['NORMAL']).astype(np.float64) if 'NORMAL' in p['attributes'] else np.zeros_like(P)
        U0 = accessor(doc, bufs, p['attributes']['TEXCOORD_0']).astype(np.float64) if 'TEXCOORD_0' in p['attributes'] else np.zeros((len(P), 2))
        U1 = accessor(doc, bufs, p['attributes']['TEXCOORD_1']).astype(np.float64) if 'TEXCOORD_1' in p['attributes'] else np.zeros((len(P), 2))
        if frame is not None:  # approved GLB: node chain -> glTF world -> Z-up
            L, T = frame
            P = P @ L.T + T
            N = N @ np.linalg.inv(L).T
        else:  # library part: Z-up vertices local to the placement origin
            P = P + origin
        name = doc['materials'][p['material']].get('name', '') if 'material' in p else ''
        cls = float(hashlib.sha256(name.encode()).digest()[0])
        I = accessor(doc, bufs, p['indices']).reshape(-1, 3)
        V = np.c_[P, N, U0, U1]
        for t in I:
            corners = [tuple(V[c]) for c in t]
            k = min(range(3), key=lambda i: tuple(np.round(corners[i][:3], 3)))
            rows.append(np.r_[np.concatenate([corners[(k + j) % 3] for j in range(3)]), cls])
    A = np.array(rows)
    # sort on rounded keys: float noise of a near-identity node transform must not reorder ties
    return A[np.lexsort(np.round(A, 3).T[::-1])]


def main(installed, descriptor, part, approved, library, out):
    idoc, ibuf = read_glb(installed)
    ldoc, lbuf = read_with_base(library, installed)
    adoc, abuf = read_glb(approved)
    desc = json.loads(Path(descriptor).read_text())
    origin = np.asarray(desc['source_origin_scene'], float)
    rep = {'installed_model': str(installed), 'installed_model_sha256': sha(installed), 'descriptor_sha256': sha(descriptor),
           'approved_glb': str(approved), 'approved_glb_sha256': sha(approved), 'library_glb': str(library), 'library_glb_sha256': sha(library),
           'part': part, 'origin': origin.tolist()}
    sig = lambda d: sorted((nd.get('name'), json.dumps(nd.get('extras'), sort_keys=True)) for nd in d['nodes'])
    rep['node_names_extras_equal_installed'] = sig(ldoc) == sig(idoc)
    rep['node_extras'] = sig(ldoc)
    rep['nodes_identical'] = ldoc['nodes'] == idoc['nodes']
    rep['scenes_identical'] = ldoc['scenes'] == idoc['scenes'] and ldoc.get('scene') == idoc.get('scene')
    rep['scene_name_default'] = ldoc['scenes'][ldoc.get('scene', 0)]['name'] == 'default'
    names = [n.get('name') for n in idoc['nodes']]
    target = names.index(part)
    others = {}
    for i, n in enumerate(idoc['nodes']):
        if 'mesh' in n and i != target:
            a, b = part_signature(idoc, ibuf, i, installed), part_signature(ldoc, lbuf, i, installed)
            others[n['name']] = {'identical': a == b, 'triangles': [a['triangles'], b['triangles']]}
    rep['other_parts'] = others
    rep['other_parts_identical'] = bool(others) and all(v['identical'] for v in others.values())
    # replaced part vs approved
    W = world_matrices(adoc)
    an = [i for i, n in enumerate(adoc['nodes']) if 'mesh' in n]
    assert len(an) == 1
    M = W[an[0]]
    La, Ta = ZUP @ M[:3, :3], ZUP @ M[:3, 3]
    wrapper = bool(np.abs(La - np.eye(3)).max() < 1e-6 and np.abs(Ta).max() < 1e-6)
    if wrapper:
        # The node chain is Blender's float32 encoding of the exact Z-up -> Y-up conversion (the editable master's
        # mesh lives in the raw coordinates); compare against the exact conversion and report the encoding noise.
        Praw = accessor(adoc, abuf, adoc['meshes'][adoc['nodes'][an[0]]['mesh']]['primitives'][0]['attributes']['POSITION']).astype(np.float64)
        rep['approved_node_wrapper'] = {'exact_zup_wrapper_within_1e-6': True,
                                        'float32_quaternion_noise_max_units': float(np.abs(Praw @ La.T + Ta - Praw).max())}
        La, Ta = np.eye(3), np.zeros(3)
    A = corner_rows(adoc, abuf, an[0], (La, Ta), None)
    Lr = corner_rows(ldoc, lbuf, target, None, origin)
    same = A.shape == Lr.shape
    cols_p = [c for j in range(3) for c in range(j * 10, j * 10 + 3)]
    cols_a = [c for j in range(3) for c in range(j * 10 + 3, j * 10 + 10)]
    one_to_one = False
    if same:
        # order-robust one-to-one matching on the 9 corner positions (rounded sorting alone can split ties)
        from scipy.spatial import cKDTree
        _, j = cKDTree(Lr[:, cols_p]).query(A[:, cols_p])
        one_to_one = len(set(j.tolist())) == len(j)
        Lr = Lr[j]
    dpos = float(np.abs(A[:, cols_p] - Lr[:, cols_p]).max()) if same else None
    dattr = float(np.abs(A[:, cols_a] - Lr[:, cols_a]).max()) if same else None
    dcls = bool(same and one_to_one and np.array_equal(A[:, -1], Lr[:, -1]))
    lmesh = ldoc['meshes'][ldoc['nodes'][target]['mesh']]
    amesh = adoc['meshes'][adoc['nodes'][an[0]]['mesh']]
    lmats = [ldoc['materials'][p['material']] for p in lmesh['primitives']]
    amats = [adoc['materials'][p['material']] for p in amesh['primitives']]
    unlit = all('KHR_materials_unlit' in m.get('extensions', {}) for m in lmats)
    colours = [m.get('pbrMetallicRoughness', {}).get('baseColorFactor') for m in lmats] == \
              [m.get('pbrMetallicRoughness', {}).get('baseColorFactor') for m in amats]
    mnames = [m.get('name') for m in lmats] == [m.get('name') for m in amats]
    rep['replaced_part'] = {'triangles': [len(A), len(Lr)], 'one_to_one': one_to_one, 'max_position_delta': dpos, 'max_attribute_delta': dattr,
                            'material_class_identical': dcls, 'materials_unlit': unlit, 'material_names_equal_approved': mnames,
                            'base_colour_equal_approved': colours, 'materials': lmats}
    part_ok = bool(same and one_to_one and dpos < 1e-4 and dattr < 1e-6 and dcls and unlit and colours and mnames)
    uris = sorted([b['uri'] for b in ldoc['buffers'] if 'uri' in b] + [im['uri'] for im in ldoc.get('images', []) if 'uri' in im])
    res = sorted(r['path'] for r in desc.get('resources', []))
    resolved = sorted(str(Path('3d-assets/croisement03') / Path(installed).parent.name / u) for u in uris)
    import os.path
    resolved = sorted(os.path.normpath(p) for p in resolved)
    rep['external_uris'] = uris
    rep['descriptor_resources'] = res
    rep['external_uris_equal_descriptor_resources'] = resolved == res
    for r in desc.get('resources', []):
        assert sha(Path(installed).parents[3] / r['path']) == r['sha256'], r
    ok = (rep['node_names_extras_equal_installed'] and rep['nodes_identical'] and rep['scenes_identical'] and rep['scene_name_default']
          and rep['other_parts_identical'] and part_ok and rep['external_uris_equal_descriptor_resources'])
    rep['replaced_part']['pass'] = part_ok
    rep['status'] = 'PASS_PART_REPLACED_OTHERS_IDENTICAL_EQUAL_APPROVED' if ok else 'FAIL'
    Path(out).write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps({k: v for k, v in rep.items() if k not in ('node_extras',)}, indent=1, default=str)[:4000])
    print(rep['status'])
    return 0 if ok else 1


if __name__ == '__main__':
    assert len(sys.argv) == 7, __doc__
    sys.exit(main(*sys.argv[1:7]))

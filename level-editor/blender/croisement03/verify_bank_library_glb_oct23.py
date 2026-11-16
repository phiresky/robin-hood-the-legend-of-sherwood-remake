"""CPU equivalence of the library-shaped bank GLBs with the user-approved gallery-v6 GLBs.

Usage: python3 verify_bank_library_glb_oct23.py <approved candidates dir> <export dir> <exact atlas png> <out json>

For every group: triangles (world positions, per-corner UVs, material class) of the approved
GLB (Blender default export: Y-up, no wrapper) and of the library GLB (map wrapper rotated -90 deg
about X, vertices local to the placement origin) must be identical within 1e-4 units / 1e-6 UV;
the exact-source material's embedded image must equal the exact atlas PNG pixel for pixel, with
nearest filtering; node names and extras (asset_group on the group node, source_obstacle on the
part) must equal the installed library row.
"""
import sys, json, struct, io, hashlib
from pathlib import Path
import numpy as np
from PIL import Image

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
ORIG = {'052': [379.0, -558.0, 0.0], '053': [165.0, -665.0, 0.0], '054': [352.0, -720.0, 0.0]}
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
INSTALLED = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library/3d-assets/croisement03')
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def glb(path):
    raw = Path(path).read_bytes()
    n = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20 + n])
    off = 20 + n
    blen = struct.unpack_from('<I', raw, off)[0]
    return doc, raw[off + 8:off + 8 + blen]


def acc(doc, binb, i):
    a = doc['accessors'][i]
    bv = doc['bufferViews'][a['bufferView']]
    dt = CT[a['componentType']]
    k = NC[a['type']]
    start = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride')
    if stride and stride != np.dtype(dt).itemsize * k:
        arr = np.frombuffer(binb, np.uint8, count=stride * a['count'], offset=start).reshape(a['count'], stride)
        arr = arr[:, :np.dtype(dt).itemsize * k].copy().view(dt)
    else:
        arr = np.frombuffer(binb, dt, count=a['count'] * k, offset=start)
    return arr.reshape(a['count'], k).astype(np.float64) if k > 1 else arr.astype(np.int64)


def tris(path, wrapper):
    doc, binb = glb(path)
    out = []
    mesh_nodes = [nd for nd in doc['nodes'] if 'mesh' in nd]
    assert len(mesh_nodes) == 1, len(mesh_nodes)
    for prim in doc['meshes'][mesh_nodes[0]['mesh']]['primitives']:
        P = acc(doc, binb, prim['attributes']['POSITION'])
        UVk = prim['attributes'].get('TEXCOORD_0')
        UV = acc(doc, binb, UVk) if UVk is not None else np.zeros((len(P), 2))
        I = acc(doc, binb, prim['indices']).reshape(-1, 3)
        mat = doc['materials'][prim['material']]
        exact = 'exact' in mat.get('name', '').lower()
        out.append((P, UV, I, exact, mat))
    return doc, binb, out


def world(P, mode, origin):
    if mode == 'yup':      # Blender default glTF export: (x, z, -y)
        return np.c_[P[:, 0], -P[:, 2], P[:, 1]]
    return P + np.asarray(origin)  # library: Z-up mesh under the rotated map wrapper


def canon(prims, mode, origin):
    rows = []
    for P, UV, I, exact, _ in prims:
        Wp = world(P, mode, origin)
        for t in I:
            key = np.r_[Wp[t].ravel(), UV[t].ravel(), float(exact)]
            # rotation-invariant corner order: start at the lexicographically smallest corner
            corners = [tuple(np.r_[Wp[c], UV[c]]) for c in t]
            k = min(range(3), key=lambda i: corners[i])
            rows.append(np.r_[np.concatenate([corners[(k + j) % 3] for j in range(3)]), float(exact)])
    A = np.array(rows)
    return A[np.lexsort(np.round(A, 3).T[::-1])]


def main(cdir, edir, atlas_png, out):
    cdir, edir = Path(cdir), Path(edir)
    atlas = np.array(Image.open(atlas_png).convert('RGBA'))
    rep = {'groups': {}, 'pins': {str(atlas_png): sha(atlas_png)}}
    ok = True
    for gid, origin in ORIG.items():
        a_path = cdir / f'group-{gid}.glb'
        l_path = edir / f'croisement03-group-{gid}/model.glb'
        _, _, pa = tris(a_path, 'yup')
        ldoc, lbin, pl = tris(l_path, 'lib')
        A, L = canon(pa, 'yup', None), canon(pl, 'lib', origin)
        same_count = len(A) == len(L)
        # order-robust: match every approved triangle to its nearest library triangle (one-to-one)
        from scipy.spatial import cKDTree
        tL = cKDTree(L)
        dist, j = tL.query(A)
        # duplicate coincident triangles exist; compare as multisets (exact full-precision sort)
        As = A[np.lexsort(A.T[::-1])]
        Ls = L[np.lexsort(L.T[::-1])]
        one_to_one = bool(same_count and np.allclose(As, Ls, atol=1e-4, rtol=0))
        M = L[j]
        dpos = float(np.abs(A[:, [0, 1, 2, 5, 6, 7, 10, 11, 12]] - M[:, [0, 1, 2, 5, 6, 7, 10, 11, 12]]).max())
        duv = float(np.abs(A[:, [3, 4, 8, 9, 13, 14]] - M[:, [3, 4, 8, 9, 13, 14]]).max())
        mat_same = bool(same_count and one_to_one and np.array_equal(A[:, -1], M[:, -1]))
        # embedded exact image
        img_ok, sampler = None, None
        for P, UV, I, exact, mat in pl:
            if exact:
                tex = ldoc['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]
                im = ldoc['images'][tex['source']]
                bv = ldoc['bufferViews'][im['bufferView']]
                data = lbin[bv.get('byteOffset', 0):bv.get('byteOffset', 0) + bv['byteLength']]
                emb = np.array(Image.open(io.BytesIO(data)).convert('RGBA'))
                img_ok = bool(im['mimeType'] == 'image/png' and np.array_equal(emb, atlas))
                sampler = ldoc['samplers'][tex.get('sampler', 0)] if 'sampler' in tex else None
        unlit = all('KHR_materials_unlit' in m.get('extensions', {}) for m in ldoc['materials'])
        names = [nd.get('name') for nd in ldoc['nodes']]
        struct_ok = (ldoc['scenes'][ldoc.get('scene', 0)]['name'] == 'default' and 'map' in names and f'group-{gid}' in names
                     and f'building-{gid}' in names)
        # node names + extras must equal the installed library row (the editor resolves asset_group from them)
        inst = INSTALLED / f'croisement03-group-{gid}/model.glb'
        idoc, _ = glb(inst)
        sig = lambda d: sorted((nd.get('name'), json.dumps(nd.get('extras'), sort_keys=True)) for nd in d['nodes'])
        extras_ok = sig(ldoc) == sig(idoc)
        struct_ok = struct_ok and extras_ok
        g_ok = bool(same_count and dpos < 1e-4 and duv < 1e-6 and mat_same and img_ok and unlit and struct_ok
                    and sampler is not None and sampler.get('magFilter') == 9728)
        ok &= g_ok
        rep['groups'][gid] = {'approved_glb': str(a_path), 'approved_glb_sha256': sha(a_path), 'library_glb': str(l_path),
                              'library_glb_sha256': sha(l_path), 'triangles': [len(A), len(L)], 'max_position_delta': dpos,
                              'max_uv_delta': duv, 'material_class_identical': mat_same, 'exact_atlas_png_pixel_identical': img_ok,
                              'sampler': sampler, 'all_materials_unlit': unlit, 'node_structure_ok': struct_ok, 'node_names_extras_equal_installed': extras_ok,
                              'installed_glb_sha256': sha(inst), 'node_extras': sig(ldoc),
                              'nodes': names, 'pass': g_ok}
    rep['status'] = 'PASS_LIBRARY_GLBS_EQUAL_APPROVED_GEOMETRY' if ok else 'FAIL'
    Path(out).write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps({g: {k: v for k, v in r.items() if k not in ('nodes',)} for g, r in rep['groups'].items()}, indent=1, default=str))
    print(rep['status'])


if __name__ == '__main__':
    main(*sys.argv[1:5])

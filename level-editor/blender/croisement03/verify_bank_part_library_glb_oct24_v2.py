"""v2 of verify_bank_part_library_glb_oct24.py for export_bank_part_library_glb_oct24_v2.py (single-part assets and
emission-shaded approved candidates). Same checks, except:
  * other parts: vacuously identical when the asset has no other part (reported as 'single_part_asset');
  * replaced part triangles: full corner rows (positions + normals + UV0 + UV1 + material class) paired one-to-one
    by sorting on rounded keys; multiset equal when every paired row is within 1e-4 (positions) / 1e-6 (attributes)
    and the material classes are equal;
  * materials: unlit, names equal approved; base colour = approved base colour, or for an emission-shaded approved
    material base texture = the approved emission texture (same image bytes, texCoord, sampler) and base factor =
    emissive factor;
  * external URIs still referenced are a subset of the installed descriptor 'resources' (the staged descriptor keeps
    exactly the referenced ones).
Usage: python3 verify_bank_part_library_glb_oct24_v2.py <installed model.glb> <installed asset.json> <part node>
                                                        <approved.glb> <library model.glb> <out.json>
"""
import hashlib, json, os, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_bank_part_library_glb_oct24 import ZUP, accessor, read_glb, world_matrices  # noqa: E402
from verify_bank_part_library_glb_oct24 import corner_rows, part_signature, read_with_base  # noqa: E402

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def image_bytes(doc, bufs, tex_index):
    tex = doc['textures'][tex_index]
    im = doc['images'][tex['source']]
    bv = doc['bufferViews'][im['bufferView']]
    data = bufs[bv['buffer']][bv.get('byteOffset', 0):bv.get('byteOffset', 0) + bv['byteLength']]
    return hashlib.sha256(data).hexdigest(), doc['samplers'][tex['sampler']] if 'sampler' in tex else None


def main(installed, descriptor, part, approved, library, out):
    idoc, ibuf = read_glb(installed)
    ldoc, lbuf = read_with_base(library, installed)
    adoc, abuf = read_glb(approved)
    desc = json.loads(Path(descriptor).read_text())
    origin = np.asarray(desc['source_origin_scene'], float)
    rep = {'installed_model': str(installed), 'installed_model_sha256': sha(installed), 'descriptor_sha256': sha(descriptor),
           'approved_glb': str(approved), 'approved_glb_sha256': sha(approved), 'library_glb': str(library), 'library_glb_sha256': sha(library),
           'part': part, 'origin': origin.tolist(), 'tool_sha256': sha(__file__)}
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
    rep['single_part_asset'] = not others
    rep['other_parts_identical'] = all(v['identical'] for v in others.values())
    W = world_matrices(adoc)
    an = [i for i, n in enumerate(adoc['nodes']) if 'mesh' in n]
    assert len(an) == 1
    M = W[an[0]]
    La, Ta = ZUP @ M[:3, :3], ZUP @ M[:3, 3]
    if np.abs(La - np.eye(3)).max() < 1e-6 and np.abs(Ta).max() < 1e-6:
        rep['approved_node_wrapper'] = 'exact Z-up wrapper (float32 noise ignored, as in v1)'
        La, Ta = np.eye(3), np.zeros(3)
    A = corner_rows(adoc, abuf, an[0], (La, Ta), None)
    Lr = corner_rows(ldoc, lbuf, target, None, origin)
    cols_p = [c for j in range(3) for c in range(j * 10, j * 10 + 3)]
    cols_a = [c for j in range(3) for c in range(j * 10 + 3, j * 10 + 10)]
    same = A.shape == Lr.shape
    multiset = False
    dpos = dattr = None
    rounded_keys_identical = None
    if same:
        def key(X):
            R = X.copy()
            R[:, cols_p] = np.round(R[:, cols_p], 3)
            R[:, cols_a] = np.round(R[:, cols_a], 5)
            return R
        ka, kl = key(A), key(Lr)
        oa, ol = np.lexsort(ka.T[::-1]), np.lexsort(kl.T[::-1])
        rounded_keys_identical = bool(np.array_equal(ka[oa], kl[ol]))
        dpos = float(np.abs(A[oa][:, cols_p] - Lr[ol][:, cols_p]).max())
        dattr = float(np.abs(A[oa][:, cols_a] - Lr[ol][:, cols_a]).max())
        cls_equal = bool(np.array_equal(A[oa][:, -1], Lr[ol][:, -1]))
        # the sorted pairing is a bijection; tiny deltas over ALL paired rows prove multiset equality (rounded keys can
        # differ by one ulp at a rounding boundary, which only matters if the pairing were wrong)
        multiset = bool(dpos < 1e-4 and dattr < 1e-6 and cls_equal)
    lmesh = ldoc['meshes'][ldoc['nodes'][target]['mesh']]
    amesh = adoc['meshes'][adoc['nodes'][an[0]]['mesh']]
    lmats = [ldoc['materials'][p['material']] for p in lmesh['primitives']]
    amats = [adoc['materials'][p['material']] for p in amesh['primitives']]
    unlit = all('KHR_materials_unlit' in m.get('extensions', {}) for m in lmats)
    mnames = [m.get('name') for m in lmats] == [m.get('name') for m in amats]
    mat_rows, mats_ok = [], len(lmats) == len(amats)
    for lm, am in zip(lmats, amats):
        lp, ap = lm.get('pbrMetallicRoughness', {}), am.get('pbrMetallicRoughness', {})
        if 'baseColorTexture' in ap or 'emissiveTexture' not in am:
            ok = lp.get('baseColorFactor') == ap.get('baseColorFactor') and (
                ('baseColorTexture' not in ap) or image_bytes(ldoc, lbuf, lp['baseColorTexture']['index']) == image_bytes(adoc, abuf, ap['baseColorTexture']['index']))
            mode = 'base colour copied'
        else:
            ok = ('baseColorTexture' in lp and image_bytes(ldoc, lbuf, lp['baseColorTexture']['index']) == image_bytes(adoc, abuf, am['emissiveTexture']['index'])
                  and lp['baseColorTexture'].get('texCoord', 0) == am['emissiveTexture'].get('texCoord', 0)
                  and lp.get('baseColorFactor') == list(am.get('emissiveFactor', [1, 1, 1])) + [1])
            mode = 'emission texture -> unlit base colour'
        mats_ok &= bool(ok)
        mat_rows.append({'name': lm.get('name'), 'mode': mode, 'pass': bool(ok)})
    rep['replaced_part'] = {'triangles': [len(A), len(Lr)], 'multiset_equal': multiset,
                            'rounded_keys_identical': rounded_keys_identical if same else None, 'max_position_delta': dpos, 'max_attribute_delta': dattr,
                            'materials_unlit': unlit, 'material_names_equal_approved': mnames, 'materials': mat_rows}
    part_ok = bool(same and multiset and dpos < 1e-4 and dattr < 1e-6 and unlit and mnames and mats_ok)
    uris = sorted([b['uri'] for b in ldoc['buffers'] if 'uri' in b] + [im['uri'] for im in ldoc.get('images', []) if 'uri' in im])
    res = sorted(r['path'] for r in desc.get('resources', []))
    resolved = sorted(os.path.normpath(str(Path('3d-assets/croisement03') / Path(installed).parent.name / u)) for u in uris)
    rep['external_uris'] = uris
    rep['descriptor_resources_installed'] = res
    rep['external_uris_subset_of_descriptor_resources'] = set(resolved) <= set(res)
    for r in desc.get('resources', []):
        assert sha(Path(installed).parents[3] / r['path']) == r['sha256'], r
    ok = (rep['node_names_extras_equal_installed'] and rep['nodes_identical'] and rep['scenes_identical'] and rep['scene_name_default']
          and rep['other_parts_identical'] and part_ok and rep['external_uris_subset_of_descriptor_resources'])
    rep['replaced_part']['pass'] = part_ok
    rep['status'] = 'PASS_PART_REPLACED_OTHERS_IDENTICAL_EQUAL_APPROVED' if ok else 'FAIL'
    Path(out).write_text(json.dumps(rep, indent=1) + '\n')
    print(rep['status'])
    return 0 if ok else 1


if __name__ == '__main__':
    assert len(sys.argv) == 7, __doc__
    sys.exit(main(*sys.argv[1:7]))

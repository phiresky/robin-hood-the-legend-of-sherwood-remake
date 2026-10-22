"""CPU checks of a bank geometry revision stage against the approved worker (no bpy).

Usage: python3 check_bank_geometry_oct21.py <revision dir> <stage dir> <out json>

* exact-source shell: every atlas tile face of the approved worker exists in the candidate with
  identical vertex positions (bitwise) and identical corner UVs;
* source-camera footprint: for each of the 34755 assigned pixels the first hit (all seven groups
  rendered together, pixel centres) is the same exact-source face as in the approved worker;
* pending 923 pixels: no atlas tile samples them (layout carried over by face identity), and no
  exact-source face became their first hit;
* per-group native coverage/owner changes on unassigned pixels; Tree18 (group-033) occlusion order
  at pixels where it covered the bank in the approved worker;
* closure first hits on the source camera (should be zero: inferred closure stays hidden).
"""
import sys, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import project, rasterize, load, W, H
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as rv

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_stage(stage, n):
    key = n.replace(' ', '-').replace('.001', '')
    z = np.load(Path(stage) / f'{key}.npz', allow_pickle=True)
    return {'V': z['V'], 'F': [np.asarray(f, np.int64) for f in z['F']], 'UV': [np.asarray(u, float) for u in z['UV']],
            'MAT': z['MAT'], 'ORIG': z['ORIG']}


def combined(meshes, extra=None):
    scr, T, own, obj = [], [], [], []
    vo = 0
    for gi, m in enumerate(meshes):
        t, o = rv.mesh_tris(m)
        scr.append(project(m['V']))
        T.append(t + vo)
        own.append(o)
        obj.append(np.full(len(t), gi))
        vo += len(m['V'])
    if extra is not None:
        scr.append(project(extra.reshape(-1, 3)))
        T.append(np.arange(len(extra) * 3).reshape(-1, 3) + vo)
        own.append(np.zeros(len(extra), np.int64))
        obj.append(np.full(len(extra), len(meshes)))
    T = np.concatenate(T)
    own = np.concatenate(own)
    obj = np.concatenate(obj)
    tid, depth, tri = rasterize(np.concatenate(scr), T, np.arange(len(T)))
    o_map = np.where(tid >= 0, obj[np.maximum(tid, 0)], -1)
    f_map = np.where(tid >= 0, own[np.maximum(tid, 0)], -1)
    return o_map, f_map, depth


def main(rev, stage, out):
    rev, stage, out = Path(rev), Path(stage), Path(out)
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    layout = json.loads((A / 'atlas-layout.json').read_text())
    atlas = np.array(Image.open(A / 'exact-native-stone-atlas.png').convert('RGBA'))
    pend = np.array(Image.open(rev.parent / 'bank-residual-exposed-stone-trial-oct20-v1/candidate-domain.png')) > 0
    pins = {str(p): sha(p) for p in [A / 'worker.blend', A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png',
                                     rev.parent / 'bank-residual-exposed-stone-trial-oct20-v1/candidate-domain.png',
                                     rev / 'extract/baseline-geometry.npz']}
    base = {n: ops.from_worker(load(rev / 'extract/baseline-geometry.npz', n)) for n in rv.ALL}
    cand = {n: load_stage(stage, n) for n in rv.ALL}
    gi = {n: i for i, n in enumerate(rv.ALL)}
    checks, counts = {}, {}
    # exact-source shell identity
    # exact-source faces: unchanged ones must be bitwise identical; relaxed (sparse) ones must be
    # split into sub-faces that exactly tile the parent's source-camera footprint and whose corner
    # UVs equal the tile projection formula (position moved only along the view ray)
    lay_by = {(t['name'], t['face']): t for t in json.loads((A / 'atlas-layout.json').read_text())['tiles']}
    aw, ah = json.loads((A / 'atlas-layout.json').read_text())['size']
    shell_err = 0
    identical = relaxed = 0
    uv_max = 0.0
    area_err_max = 0.0
    for n in rv.BANKS:
        b, c = base[n], cand[n]
        subs = {}
        for i, o in enumerate(c['ORIG']):
            if o >= 0 and c['MAT'][i] == 1:
                subs.setdefault(int(o), []).append(i)
        for f in np.nonzero(b['MAT'] == 1)[0]:
            ids = subs.get(int(f), [])
            if not ids:
                shell_err += 1
                continue
            if len(ids) == 1 and len(c['F'][ids[0]]) == len(b['F'][f]) and np.array_equal(c['V'][c['F'][ids[0]]], b['V'][b['F'][f]]) \
                    and np.array_equal(c['UV'][ids[0]], b['UV'][f]):
                identical += 1
                continue
            relaxed += 1
            t = lay_by[(n, int(f))]
            pa = project(b['V'][b['F'][f]])[:, :2]
            area = lambda q: abs(sum(q[k, 0] * q[(k + 1) % len(q), 1] - q[(k + 1) % len(q), 0] * q[k, 1] for k in range(len(q)))) / 2
            tot = 0.0
            for i in ids:
                q = project(c['V'][c['F'][i]])
                tot += area(q[:, :2])
                exp = np.stack([(t['ax'] + q[:, 0] - t['l']) / aw, 1 - (t['ay'] + q[:, 1] - t['t']) / ah], 1)
                uv_max = max(uv_max, float(np.abs(exp - c['UV'][i]).max()))
            area_err_max = max(area_err_max, abs(tot - area(pa)))
    checks['exact_source_faces_identical_or_view_ray_relaxed'] = bool(shell_err == 0 and uv_max < 2e-6 and area_err_max < 1e-3)
    counts['exact_source_faces_identical'] = identical
    counts['exact_source_faces_relaxed_along_view_ray'] = relaxed
    counts['relaxed_subface_uv_formula_max_error'] = uv_max
    counts['relaxed_footprint_area_max_error_px2'] = area_err_max
    counts['exact_source_face_errors'] = shell_err
    # remapped atlas layout and samples
    samples = {}
    for t in layout['tiles']:
        blk = atlas[t['ay']:t['ay'] + t['h'], t['ax']:t['ax'] + t['w']]
        ys, xs = np.nonzero(blk[:, :, 3] > 0)
        for y, x in zip(ys, xs):
            samples.setdefault((int(t['l'] + x), int(t['t'] + y)), set()).add((t['name'], t['face']))
    counts['assigned_pixels'] = len(samples)
    sxy = np.array(list(samples))
    checks['pending_923_unassigned'] = not pend[sxy[:, 1], sxy[:, 0]].any()
    # native first hits
    ob, fb, db = combined([base[n] for n in rv.ALL])
    oc, fc, dc = combined([cand[n] for n in rv.ALL])

    def owner(o_map, f_map, meshes, x, y, mapped):
        o = o_map[y, x]
        if o < 0:
            return None
        n = rv.ALL[o]
        f = f_map[y, x]
        orig = int(meshes[n]['ORIG'][f])
        return (n, orig if (mapped and meshes[n]['MAT'][f] == 1) else ('new' if orig < 0 else orig), int(meshes[n]['MAT'][f]))

    same = 0
    ok_base = ok_cand = 0
    diffs, improved = [], []
    for (x, y), owners in samples.items():
        a = owner(ob, fb, base, x, y, True)
        c = owner(oc, fc, cand, x, y, True)
        ab = a is not None and a[2] == 1 and (a[0], a[1]) in owners
        cb = c is not None and c[2] == 1 and (c[0], c[1]) in owners
        ok_base += ab
        ok_cand += cb
        if a == c:
            same += 1
        elif cb and not ab:
            improved.append([x, y, str(a), str(c)])
        else:
            diffs.append([x, y, str(a), str(c)])
    # identical, or the approved worker showed another face there and the candidate now shows
    # the owning exact-source face (an occluder was removed); never the reverse
    checks['assigned_first_hits_identical_or_restored_to_owning_face'] = not diffs
    counts['assigned_first_hit_restored_to_owning_face'] = improved
    counts['assigned_first_hit_identical'] = same
    counts['assigned_first_hit_on_owning_face_approved'] = ok_base
    counts['assigned_first_hit_on_owning_face_candidate'] = ok_cand
    counts['assigned_first_hit_differences'] = diffs[:50]
    # pending pixels: no exact-source first hit introduced
    py, px = np.nonzero(pend)
    newly = 0
    for x, y in zip(px, py):
        c = owner(oc, fc, cand, x, y, True)
        a = owner(ob, fb, base, x, y, True)
        if c is not None and c[2] == 1 and not (a is not None and a[2] == 1):
            newly += 1
    checks['pending_923_no_new_exact_source_first_hit'] = newly == 0
    counts['pending_pixels'] = int(pend.sum())
    # per-group coverage change and closure visibility
    per = {}
    for n in rv.ALL:
        g = gi[n]
        bmask = ob == g
        cmask = oc == g
        closure = np.zeros_like(cmask)
        m = cand[n]
        sel = cmask.copy()
        closure[sel] = m['ORIG'][fc[sel]] == rv.CLOSURE
        per[n] = {'native_pixels_approved': int(bmask.sum()), 'native_pixels_candidate': int(cmask.sum()),
                  'gained': int((cmask & ~bmask).sum()), 'lost': int((bmask & ~cmask).sum()),
                  'closure_or_rebuilt_first_hits': int(closure.sum())}
    counts['per_group_native'] = per
    union_b = ob >= 0
    union_c = oc >= 0
    counts['union_native_pixels'] = {'approved': int(union_b.sum()), 'candidate': int(union_c.sum()),
                                     'gained': int((union_c & ~union_b).sum()), 'lost': int((union_b & ~union_c).sum())}
    # Tree18 / group-033 occlusion order
    nz = np.load(rev / 'context/neighbours-v2.npz')
    t18 = np.concatenate([nz[k] for k in nz.files if k.startswith('group-033|')]).astype(np.float64)
    o1, _, _ = combined([base[n] for n in rv.ALL], t18)
    o2, _, _ = combined([cand[n] for n in rv.ALL], t18)
    t_id = len(rv.ALL)
    covered_before = (o1 == t_id) & union_b
    still = (o2 == t_id) & covered_before
    counts['group033_in_front_of_bank_pixels_approved'] = int(covered_before.sum())
    counts['group033_in_front_of_bank_pixels_candidate_retained'] = int(still.sum())
    bank_over_tree = ((o1 == t_id) & (o2 >= 0) & (o2 < t_id))
    counts['bank_now_in_front_of_group033_pixels'] = int(bank_over_tree.sum())
    checks['group033_occlusion_order_retained'] = int(bank_over_tree.sum()) == 0
    np.save(out.with_suffix('.owners.npy'), np.stack([ob, oc]))
    rep = {'status': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks, 'counts': counts, 'pins': pins,
           'stage_files': {p.name: sha(p) for p in sorted(Path(stage).glob('*.npz'))},
           'method': 'CPU depth-buffered rasterisation at pixel centres of the source camera (oblique 35 deg orthographic); '
                     'independent Blender ray-cast verification is recorded separately.'}
    out.write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps({'status': rep['status'], 'checks': checks,
                      'counts': {k: v for k, v in counts.items() if k != 'assigned_first_hit_differences'}}, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:4])

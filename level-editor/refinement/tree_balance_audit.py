"""Tree balance audit: is a reconstructed tree's crown displaced toward (or away from) the original camera?

Every reconstructed tree was lifted from one oblique orthographic painting. A geometry point can slide along its camera ray without
changing the original view, so the painting fixes the lateral (screen-x) placement and the height-vs-depth *combination* of every
crown/branch point, but not where along the ray it sits. That depth was guessed. A crown pushed toward the camera reads, from the
side, as a tree whose crown leans forward/backward over thin air.

Camera convention (scene camera {kind: oblique-orthographic, elevation_deg: 35}; the decoded GLB world frame used by every CPU proof):
  glTF world (gx, gy, gz), Y up; a placement {dx, dy, dz} adds (dx, dz / cos e, dy / sin e);
  native screen  sx = gx,  sy = gz * sin e - gy * cos e.
  A ray (sx, sy fixed) is  d = (0, sin e, cos e): moving +t along it rises t*sin e and comes t*cos e toward the camera.
  "Toward the camera" on the ground plane is therefore +gz; the lateral (screen-x) axis is +gx.

Per tree (one placed asset; area-weighted triangle centroids in world units = map pixels):
  base      horizontal centroid of the wood surface in the lowest 8 % of the tree height (all geometry when the tree has no wood)
  crown     centroid of the foliage surface (crown/leaf/lobe/canopy parts); upper wood = wood above 50 % height
  offsets   crown - base split into toward-camera (+gz) and lateral (+gx), normalised by height H (top - base height)
  lean      trunk axis base -> wood centroid at 25-45 % height, upper-wood axis base -> upper wood centroid; degrees from vertical,
            split into the camera and lateral planes (positive = top toward the camera / screen right)

Usage: python3 tree_balance_audit.py [--maps croisement01,croisement02,croisement03,york] [--out DIR] [--dump-labels]
Needs decoded models from work/active/tree-balance-dec03/tools/decode.mjs in tmp/tree-balance-dec03/decoded/<map>/ (meshopt and
compact-foliage instancing are resolved there; uncompressed models are read from the library directly)."""
import argparse, json, math, re, struct, sys
from pathlib import Path
import numpy as np

R = Path(__file__).resolve().parents[2]
L = R / 'level-editor/library'
DEC = R / 'tmp/tree-balance-dec03/decoded'
MAPS = ['croisement01', 'croisement02', 'croisement03', 'york']

# ---- minimal glTF reader (decoded, uncompressed GLB) ------------------------------------------------------------------------------
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def load_glb(path):
    """(doc, [buffer bytes...]); buffer 0 is the GLB BIN chunk, others may be external blobs (uri relative to the model)."""
    b = Path(path).read_bytes()
    assert b[:4] == b'glTF', path
    n = struct.unpack('<I', b[12:16])[0]
    doc = json.loads(b[20:20 + n])
    off = 20 + n
    binc = b''
    if off < len(b):
        ln = struct.unpack('<I', b[off:off + 4])[0]
        binc = b[off + 8:off + 8 + ln]
    if 'KHR_meshopt_compression' in doc.get('extensionsRequired', []):
        raise RuntimeError(f'{path}: meshopt-compressed; run tools/decode.mjs first')
    bufs = [(Path(path).parent / bf['uri']).read_bytes() if 'uri' in bf else binc for bf in doc.get('buffers', [])]
    return doc, bufs


def accessor(doc, bufs, i):
    a = doc['accessors'][i]
    dt = np.dtype(CT[a['componentType']]); nc = NC[a['type']]; cnt = a['count']
    assert 'sparse' not in a, 'sparse accessor'
    if 'bufferView' not in a:
        return np.zeros((cnt, nc), dt)
    bv = doc['bufferViews'][a['bufferView']]; binc = bufs[bv['buffer']]
    start = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride', 0) or dt.itemsize * nc
    raw = np.frombuffer(binc, np.uint8, count=stride * (cnt - 1) + dt.itemsize * nc, offset=start)
    return np.lib.stride_tricks.as_strided(raw, (cnt, dt.itemsize * nc), (stride, 1)).copy().view(dt).reshape(cnt, nc)


def local_matrix(n):
    if 'matrix' in n:
        return np.array(n['matrix'], float).reshape(4, 4).T
    t = np.array(n.get('translation', [0, 0, 0]), float)
    x, y, z, w = n.get('rotation', [0, 0, 0, 1]); s = np.array(n.get('scale', [1, 1, 1]), float)
    Rm = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                   [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                   [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4); M[:3, :3] = Rm * s; M[:3, 3] = t
    return M


def walk(doc):
    """(node index, world matrix, ancestor chain [self, parent, ...]) for every scene-reachable node."""
    out = []
    st = [(i, np.eye(4), []) for i in doc['scenes'][doc.get('scene', 0)]['nodes']]
    while st:
        i, P, chain = st.pop()
        M = P @ local_matrix(doc['nodes'][i]); ch = [i] + chain
        out.append((i, M, ch))
        st += [(c, M, ch) for c in doc['nodes'][i].get('children', [])]
    return out


# ---- part classification -----------------------------------------------------------------------------------------------------------
CROWN = re.compile(r'crown|foliage|leaf|leaves|canopy|lobe|cluster|back-fill|fringe|blade|understory|shrub|bush|hedge|ivy|sapling crown')
WOOD = re.compile(r'wood|trunk|branch|stem|root|bark|limb|fork|support|bough|twig|stump')


def node_text(n):
    """The node's own label: the last ' / ' component of its name, part name and descriptive extras."""
    ex = n.get('extras', {}) or {}
    parts = [n.get('name', '').split(' / ')[-1], str(ex.get('part_name', '')), str(ex.get('projection_component', '')),
             str(ex.get('inferred_crown_structure_kind', '')), str(ex.get('source_node', '')) if not str(ex.get('source_node', '')).startswith('building') else '']
    if ex.get('private_native_physical_crown'): parts.append('crown')
    return ' '.join(parts).lower()


def classify(doc, chain, prim):
    """'wood' | 'crown' | 'unlabeled' for one primitive; nearest labelled ancestor wins; wood-structure words win within a label
    ('crown support' is wood)."""
    for i in chain:
        n = doc['nodes'][i]
        if 'asset_group' in (n.get('extras') or {}) and i != chain[0]:
            break   # asset-group names describe the whole tree ('Tree08 branching wood'), never one part
        t = node_text(n)
        if 'support' in t or (WOOD.search(t) and not CROWN.search(t)): return 'wood', t
        if CROWN.search(t): return 'crown', t
        if WOOD.search(t): return 'wood', t
    mat = doc['materials'][prim['material']].get('name', '').lower() if 'material' in prim else ''
    if 'support' in mat or (WOOD.search(mat) and not CROWN.search(mat)): return 'wood', 'material:' + mat
    if CROWN.search(mat): return 'crown', 'material:' + mat
    # a bare source obstacle (building-NNN) in a tree asset is the painted trunk/stem column
    for i in chain:
        n = doc['nodes'][i]; ex = n.get('extras') or {}
        if 'source_obstacle' in ex or re.match(r'building-\d+', n.get('name', '')): return 'wood', 'source-obstacle'
    return 'unlabeled', ''


def triangles(doc, binc, M, prim):
    if prim.get('mode', 4) != 4: return None
    pos = accessor(doc, binc, prim['attributes']['POSITION']).astype(float)
    pos = pos @ M[:3, :3].T + M[:3, 3]
    idx = accessor(doc, binc, prim['indices']).astype(np.int64).reshape(-1, 3) if 'indices' in prim else np.arange(len(pos)).reshape(-1, 3)
    return pos[idx]


# ---- scene -------------------------------------------------------------------------------------------------------------------------
TREEISH = re.compile(r'\btree|shrub|canopy|\bcrown\b|trunk|\boak\b|birch|sapling|foliage|understory|bush')
SKIP = re.compile(r'stump|fallen|firewood|\blog\b|stall|barrel|house|tower|masquage|vegetable')
# York's only painted tree (a bare winter tree in the north garden) has no reconstructed tree geometry: it is painted onto the
# enclosure's low (<= 26 unit) shell, so the enclosure is not a tree for this audit.
EXCLUDE = {'york-north-garden-tree-enclosure': 'bare garden tree is painted on the enclosure shell (max 26 units high); no tree geometry'}


def scene(map_):
    return json.loads((L / f'scenes/{map_}.rhlos-map.json').read_text())


def placed_items(map_):
    """(placement id, asset id, model path, world offset, descriptor name) for every non-removed placed tree-like asset."""
    sc = scene(map_); e = math.radians(sc['camera']['elevation_deg']); S, C = math.sin(e), math.cos(e)
    src = {a['id']: a for a in sc['assetSources']}
    out = []
    for pl in sc['placements']:
        if pl.get('removed'): continue
        t = pl['transform']; assert t.get('rot_deg', 0) == 0, (map_, pl['id'], 'rotated placement')
        pt = [q['transform'] for q in pl.get('parts', {}).values() if 'transform' in q]
        assert all(q.get('rot_deg', 0) == 0 for q in pt)
        dx, dy, dz = t['dx'] + sum(q['dx'] for q in pt), t['dy'] + sum(q['dy'] for q in pt), t['dz'] + sum(q['dz'] for q in pt)
        hidden = {k for k, q in pl.get('parts', {}).items() if q.get('hidden') or q.get('removed')}
        for a in pl['assets']:
            desc = json.loads((L / src[a]['descriptor']).read_text())
            name = desc.get('name', '')
            key = f'{a} {name} {pl.get("name", "")}'.lower()
            if not TREEISH.search(key) or SKIP.search(key) or a in EXCLUDE: continue
            dec = DEC / map_ / f'{a}.glb'
            out.append(dict(placement=pl['id'], asset=a, name=name, model=dec if dec.exists() else L / src[a]['model'],
                            offset=np.array([dx, dz / C, dy / S]), hidden=hidden, S=S, C=C))
    return out


# ---- per-tree measures -------------------------------------------------------------------------------------------------------------
def tri_area_centroid(T):
    a = 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    return a, T.mean(1)


def wmean(c, w, m=None):
    if m is not None: c, w = c[m], w[m]
    s = w.sum()
    return (c * w[:, None]).sum(0) / s if s > 0 else None


def lean_deg(base, top):
    """Lean of the axis base->top from vertical, split into camera (gz) and lateral (gx) planes, degrees."""
    d = top - base
    if d[1] <= 1e-6: return None
    return dict(total=round(math.degrees(math.atan2(math.hypot(d[0], d[2]), d[1])), 1),
                camera=round(math.degrees(math.atan2(d[2], d[1])), 1), lateral=round(math.degrees(math.atan2(d[0], d[1])), 1))


def measure(item, dump=False):
    doc, binc = load_glb(item['model'])
    parts = {'wood': [], 'crown': [], 'unlabeled': []}; labels = {}; sub = {}
    for i, M, chain in walk(doc):
        n = doc['nodes'][i]
        if 'mesh' not in n: continue
        if any(doc['nodes'][j].get('name') in item['hidden'] or (doc['nodes'][j].get('extras') or {}).get('source_node') in item['hidden'] for j in chain):
            continue
        assert 'EXT_mesh_gpu_instancing' not in n.get('extensions', {}), f"{item['asset']}: instanced node left (decode.mjs expands them)"
        for p in doc['meshes'][n['mesh']]['primitives']:
            T = triangles(doc, binc, M, p)
            if T is None or not len(T): continue
            k, why = classify(doc, chain, p)
            parts[k].append(T + item['offset'])
            if k == 'crown':
                nm = n.get('name', '').lower()
                sk = 'shell' if 'observed' in nm else 'back-fill' if 'back-fill' in nm else 'leaf-clusters' if 'leaf cluster' in nm else 'other'
                sub.setdefault(sk, []).append(T + item['offset'])
            lab = f"{k}: {n.get('name', '')} [{why}]"; labels[lab] = labels.get(lab, 0) + len(T)
    if dump:
        return labels
    if not any(parts.values()):
        print(f"WARNING {item['asset']}: no visible triangles (all parts hidden?); skipped", file=sys.stderr); return None
    allT = np.concatenate([np.concatenate(v) for v in parts.values() if v])
    A = {k: tri_area_centroid(np.concatenate(v)) if v else (np.zeros(0), np.zeros((0, 3))) for k, v in parts.items()}
    aa, ca = tri_area_centroid(allT)
    wa, wc = A['wood']
    # ground contact: lowest wood (or lowest geometry when there is no wood)
    if wa.sum() > 0:
        gb = np.concatenate(parts['wood']).reshape(-1, 3)[:, 1].min()
    else:
        gb = allT.reshape(-1, 3)[:, 1].min()
    top = allT.reshape(-1, 3)[:, 1].max(); H = top - gb
    band = lambda c, lo, hi: (c[:, 1] >= gb + lo * H) & (c[:, 1] <= gb + hi * H)
    if wa.sum() > 0 and band(wc, 0, .08).any():
        base = wmean(wc, wa, band(wc, 0, .08)); base_src = 'wood'
    else:
        base = wmean(ca, aa, band(ca, 0, .08)); base_src = 'all' if wa.sum() == 0 else 'all (no wood in lowest band)'
        if base is None:   # no triangle centroid in the lowest band (a few large triangles): lowest-vertex triangles instead
            lo = allT.reshape(-1, 3)[:, 1] <= gb + .08 * H
            base = allT.reshape(-1, 3)[lo].mean(0); base_src += ', vertex fallback'
    base = np.array([base[0], gb, base[2]])
    ca_c, cc_ = A['crown']
    crown = wmean(cc_, ca_c) if ca_c.sum() > 0 else None
    upper_w = wmean(wc, wa, wc[:, 1] >= gb + .5 * H) if wa.sum() > 0 and (wc[:, 1] >= gb + .5 * H).any() else None
    trunk_mid = wmean(wc, wa, band(wc, .25, .45)) if wa.sum() > 0 and band(wc, .25, .45).any() else None
    allc = wmean(ca, aa)
    upper_all = wmean(ca, aa, ca[:, 1] >= gb + .5 * H)
    top_all = wmean(ca, aa, ca[:, 1] >= gb + 2 / 3 * H)
    # camera-plane shear of the canopy: area-weighted slope d(gz)/d(gy) of everything above 30 % height (crown and branches). A
    # balanced crown has ~0; a crown sheared along the camera rays (higher = further toward the camera) has a positive slope.
    sm = ca[:, 1] >= gb + .3 * H
    shear = lat_shear = None
    if sm.sum() > 10:
        w = aa[sm]; y = ca[sm, 1]; z = ca[sm, 2]; ym = (w * y).sum() / w.sum(); zm = (w * z).sum() / w.sum()
        vy = (w * (y - ym) ** 2).sum()
        xm = (w * ca[sm, 0]).sum() / w.sum()
        if vy > 0:
            shear = round(math.degrees(math.atan((w * (y - ym) * (z - zm)).sum() / vy)), 1)
            lat_shear = round(math.degrees(math.atan((w * (y - ym) * (ca[sm, 0] - xm)).sum() / vy)), 1)

    def off(p):
        if p is None: return None
        return dict(toward_camera=round(float(p[2] - base[2]), 2), lateral=round(float(p[0] - base[0]), 2),
                    toward_camera_rel=round(float((p[2] - base[2]) / H), 4), lateral_rel=round(float((p[0] - base[0]) / H), 4),
                    height_rel=round(float((p[1] - gb) / H), 3))
    # the crown point used for ranking: foliage when present, else geometry above half height
    rank_src, rank_p = ('crown', crown) if crown is not None else ('upper-all', upper_all)
    rec = dict(placement=item['placement'], asset=item['asset'], name=item['name'], height=round(float(H), 1),
               base=[round(float(v), 2) for v in base], base_source=base_src,
               area=dict(wood=round(float(wa.sum()), 1), crown=round(float(ca_c.sum()), 1), unlabeled=round(float(A['unlabeled'][0].sum()), 1)),
               crown=off(crown), upper_wood=off(upper_w), all=off(allc), upper_all=off(upper_all), top_third=off(top_all), canopy_shear_deg=shear, lateral_shear_deg=lat_shear,
               rank_source=rank_src, toward_camera_rel=off(rank_p)['toward_camera_rel'], lateral_rel=off(rank_p)['lateral_rel'],
               trunk_lean=lean_deg(base, trunk_mid) if trunk_mid is not None else None,
               upper_wood_lean=lean_deg(base, upper_w) if upper_w is not None else None,
               crown_lean=lean_deg(base, rank_p))
    # the wood (branches + crown supports) footprint toward the camera: how far the wood reaches in front of the base
    # compact crowns: the observed shell (painted front surface, what the native view shows) vs the inferred cluster volume
    rec['crown_parts'] = {}
    for sk, v in sub.items():
        a_, c_ = tri_area_centroid(np.concatenate(v)); rec['crown_parts'][sk] = off(wmean(c_, a_))
    if 'shell' in rec['crown_parts']:
        # A balanced crown's painted front surface still lies in front of the base: for a crown of half-width a (screen x, art-
        # fixed) centred over the base, the camera-facing half's centroid sits a/2 along the ray, a/2 cos(e) horizontally.
        xs = cc_[:, 0]; half = (np.percentile(xs, 98) - np.percentile(xs, 2)) / 2; nat = 0.5 * half * item['C'] / H
        rec['shell_natural_rel'] = round(float(nat), 4)
        rec['shell_excess_rel'] = round(float(rec['crown_parts']['shell']['toward_camera_rel'] - nat), 4)
    raw = Path(str(item['model'])[:-4] + '.raw.glb')   # decoded instanced model: the back-fill clusters the expanded master drops
    if raw.exists():
        rd, rb = load_glb(raw)
        for i, M, ch in walk(rd):
            n = rd['nodes'][i]; inst = n.get('extensions', {}).get('EXT_mesh_gpu_instancing')
            if not inst or 'back-fill' not in n.get('name', ''): continue
            Tr = accessor(rd, rb, inst['attributes']['TRANSLATION']).astype(float) @ M[:3, :3].T + M[:3, 3] + item['offset']
            w = accessor(rd, rb, inst['attributes']['SCALE']).astype(float).prod(1) ** (2 / 3)   # ~ card area
            rec['crown_parts']['back-fill'] = off(wmean(Tr, w))
    if wa.sum() > 0:
        wv = np.concatenate(parts['wood']).reshape(-1, 3)
        rec['wood_reach'] = dict(front=round(float((wv[:, 2].max() - base[2]) / H), 3), back=round(float((base[2] - wv[:, 2].min()) / H), 3))
    return rec


SHRUBNAME = re.compile(r'shrub|understory|bank|mound|bush|boulder|rock|fringe')


def category(r):
    key = f"{r['asset']} {r['name']}".lower()
    if SHRUBNAME.search(key) or (r['height'] < 100 and not re.search(r'\btree', key)): return 'shrub'
    if r['area']['crown'] == 0: return 'trunk-only'
    if r['area']['wood'] == 0: return 'crown-only'
    return 'tree'


C01_NOTE = 'C01 is audit-only: its trees are being rebuilt in work/active/croisement01/trees-c02method-nov27 (another agent).'


def report(rows, out, thr):
    """tree-balance.md + tree-balance.png from the measured rows."""
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    for r in rows: r['category'] = category(r)
    trees = [r for r in rows if r['category'] in ('tree', 'crown-only')]
    # Thresholds come from the art-constrained lateral counterpart of each toward-camera measure: the painting fixes lateral
    # (screen-x) placement, so the lateral spread over all crowned trees is the natural asymmetry of these painted trees. A
    # toward-camera value beyond the 95th percentile of its lateral counterpart is not natural asymmetry; it is guessed depth.
    p95 = lambda v: round(float(np.percentile(np.abs([x for x in v if x is not None]), 95)), 3)
    T = dict(com=thr, top=max(thr, p95([r['top_third']['lateral_rel'] for r in trees])),
             shear=max(15.0, p95([r['lateral_shear_deg'] for r in trees])))
    lat = np.abs([r['lateral_rel'] for r in trees]); tc = np.array([r['toward_camera_rel'] for r in trees])
    shear = np.array([r['canopy_shear_deg'] for r in trees if r['canopy_shear_deg'] is not None])
    lshear = np.array([r['lateral_shear_deg'] for r in trees if r['lateral_shear_deg'] is not None])
    stats = dict(n_trees=len(trees), lateral_abs_p50=round(float(np.percentile(lat, 50)), 3), lateral_abs_p90=round(float(np.percentile(lat, 90)), 3),
                 lateral_abs_p95=round(float(np.percentile(lat, 95)), 3), toward_camera_mean=round(float(tc.mean()), 3),
                 toward_camera_median=round(float(np.median(tc)), 3), shear_mean_deg=round(float(shear.mean()), 1),
                 shear_median_deg=round(float(np.median(shear)), 1), shear_positive_share=round(float((shear > 0).mean()), 3),
                 lateral_shear_mean_deg=round(float(lshear.mean()), 1), lateral_shear_abs_p95_deg=p95(lshear),
                 top_third_lateral_abs_p95=p95([r['top_third']['lateral_rel'] for r in trees]), thresholds=T)

    def flags(r):
        return [f for f, ok in (('crown-toward-camera', r['toward_camera_rel'] > T['com']), ('crown-away', r['toward_camera_rel'] < -T['com']),
                                ('top-toward-camera', r['top_third']['toward_camera_rel'] > T['top']),
                                ('canopy-sheared', (r['canopy_shear_deg'] or 0) > T['shear']),
                                ('shell-toward-camera', (r.get('shell_excess_rel') or 0) > T['com']),
                                ('backfill-toward-camera', ((r.get('crown_parts') or {}).get('back-fill') or {}).get('toward_camera_rel', 0) > T['com'])) if ok]
    for r in rows:
        r['flags'] = flags(r); r['front_heavy'] = any(f in r['flags'] for f in ('crown-toward-camera', 'top-toward-camera', 'canopy-sheared', 'shell-toward-camera', 'backfill-toward-camera'))
    per = {}
    for m in MAPS:
        rs = [r for r in rows if r['map'] == m]
        d = {}
        for cat in ('tree', 'crown-only', 'trunk-only', 'shrub'):
            c = [r for r in rs if r['category'] == cat]
            d[cat] = dict(n=len(c), toward=sum(r['toward_camera_rel'] > T['com'] for r in c), away=sum(r['toward_camera_rel'] < -T['com'] for r in c),
                          top_toward=sum('top-toward-camera' in r['flags'] for r in c), sheared=sum('canopy-sheared' in r['flags'] for r in c),
                          shell_toward=sum('shell-toward-camera' in r['flags'] for r in c), backfill_toward=sum('backfill-toward-camera' in r['flags'] for r in c), front_heavy=sum(r['front_heavy'] for r in c), flagged=[r['asset'] for r in c if r['front_heavy']])
        per[m] = d
    rows.sort(key=lambda r: -r['toward_camera_rel'])
    (out / 'tree-balance.json').write_text(json.dumps(dict(
        camera='oblique-orthographic, elevation 35 deg; glTF world: toward camera = +gz, lateral = +gx, ray = (0, sin35, cos35)',
        thresholds=T, stats=stats, per_map=per, excluded=EXCLUDE, note=C01_NOTE, method=__doc__, trees=rows), indent=1) + '\n')
    # ---- markdown ----
    L_ = [f'# Tree balance audit', '', f'Threshold: crown centre more than {thr:.2f} x height toward/away from the camera (horizontal, '
          'along the camera view direction projected on the ground), measured from the trunk base. ' + C01_NOTE, '',
          f"Art-constrained lateral offsets of {stats['n_trees']} trees with crowns: |lateral| median {stats['lateral_abs_p50']}, "
          f"p90 {stats['lateral_abs_p90']}, p95 {stats['lateral_abs_p95']}. Toward-camera offsets: mean {stats['toward_camera_mean']}, "
          f"median {stats['toward_camera_median']}. Canopy shear (slope of depth vs height above 30 % H): mean {stats['shear_mean_deg']} deg, "
          f"median {stats['shear_median_deg']} deg, positive (top toward camera) in {stats['shear_positive_share']*100:.0f} % of trees; "
          f"the art-constrained lateral shear has mean {stats['lateral_shear_mean_deg']} deg and |p95| {stats['lateral_shear_abs_p95_deg']} deg.", '',
          f"Flags (front-heavy = any of the first three): crown-toward-camera = crown centroid > {T['com']} H toward the camera; "
          f"top-toward-camera = centroid of the top third > {T['top']} H; shell-toward-camera = compact crown's observed shell centroid more than {T['com']} H in front of where a balanced crown's front half would sit (half the crown half-width x cos 35); backfill-toward-camera = back-fill cluster centroid (the crown seen off-angle) > {T['com']} H; canopy-sheared = depth-vs-height slope above 30 % H > {T['shear']} deg; "
          f"crown-away = crown centroid < -{T['com']} H.", '',
          '## Counts per map', '', '| map | category | n | crown toward | crown away | top third toward | sheared | shell excess toward | back-fill toward | front-heavy (any) |', '|---|---|---|---|---|---|---|---|---|---|']
    for m, d in per.items():
        for cat, v in d.items():
            if v['n']: L_.append(f"| {m} | {cat} | {v['n']} | {v['toward']} | {v['away']} | {v['top_toward']} | {v['sheared']} | {v['shell_toward']} | {v['backfill_toward']} | {v['front_heavy']} |")
    L_ += ['', 'York: no reconstructed tree geometry (' + '; '.join(f'{k}: {v}' for k, v in EXCLUDE.items()) + ').', '',
           '## Ranked (toward-camera crown offset, all categories)', '',
           '| # | map | asset | cat | H | crown tc/H | lateral/H | top-third tc/H | shell tc/H (excess) | leaf clusters tc/H | back-fill tc/H | shear deg (lat) | trunk lean cam/lat deg | flags |', '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for k, r in enumerate(rows, 1):
        pp = lambda k: f"{r['crown_parts'][k]['toward_camera_rel']:+.3f}" if (r.get('crown_parts') or {}).get(k) else '-'
        tl = r['trunk_lean']; tls = f"{tl['camera']:+.0f}/{tl['lateral']:+.0f}" if tl else '-'
        L_.append(f"| {k} | {r['map'].replace('croisement0', 'C')} | {r['asset']} | {r['category']} | {r['height']:.0f} | {r['toward_camera_rel']:+.3f} | "
                  f"{r['lateral_rel']:+.3f} | {r['top_third']['toward_camera_rel']:+.3f} | {pp('shell')}{f" ({r['shell_excess_rel']:+.3f})" if r.get('shell_excess_rel') is not None else ''} | {pp('leaf-clusters')} | {pp('back-fill')} | {r['canopy_shear_deg']} ({r['lateral_shear_deg']}) | {tls} | {', '.join(r['flags'])} |")
    (out / 'tree-balance.md').write_text('\n'.join(L_) + '\n')
    # ---- figure: per map, lateral vs toward-camera scatter (top) and toward-camera histogram (bottom) ----
    cols = {'tree': '#2a78d6', 'crown-only': '#1baf7a', 'trunk-only': '#eda100', 'shrub': '#eb6834'}
    ms = [m for m in MAPS if any(r['map'] == m for r in rows)]
    fig, ax = plt.subplots(3, len(ms), figsize=(4.6 * len(ms), 12.6), squeeze=False)
    for j, m in enumerate(ms):
        rs = [r for r in rows if r['map'] == m]; a0, a1 = ax[0, j], ax[1, j]
        for cat, c in cols.items():
            q = [r for r in rs if r['category'] == cat]
            if q: a0.scatter([r['lateral_rel'] for r in q], [r['toward_camera_rel'] for r in q], s=36, c=c, label=f'{cat} ({len(q)})', edgecolors='#fcfcfb', linewidths=1.5)
        for y in (T['com'], -T['com']): a0.axhline(y, c='#52514e', lw=1, ls='--')
        a0.axhline(0, c='#c3c2b7', lw=.8); a0.axvline(0, c='#c3c2b7', lw=.8)
        for r in rs:
            if abs(r['toward_camera_rel']) > T['com'] and r['category'] in ('tree', 'crown-only'):
                a0.annotate(r['asset'].split('-', 1)[1], (r['lateral_rel'], r['toward_camera_rel']), fontsize=7, color='#52514e', xytext=(4, 2), textcoords='offset points')
        a0.set_xlim(-.6, .6); a0.set_ylim(-.6, .6); a0.set_xlabel('lateral offset / height (screen right +)'); a0.set_ylabel('toward-camera offset / height')
        a0.set_title(f'{m}: crown centre vs trunk base', fontsize=10, loc='left'); a0.legend(fontsize=7, loc='lower left', frameon=False); a0.set_aspect('equal')
        bins = np.linspace(-.6, .6, 25)
        tv = [np.clip(r['toward_camera_rel'], -.6, .6) for r in rs if r['category'] in ('tree', 'crown-only')]
        sv = [np.clip(r['toward_camera_rel'], -.6, .6) for r in rs if r['category'] not in ('tree', 'crown-only')]
        a1.hist([tv, sv], bins=bins, stacked=True, color=['#2a78d6', '#eb6834'], label=['trees with crowns', 'shrubs / trunk-only'], edgecolor='#fcfcfb', linewidth=1)
        for x in (T['com'], -T['com']): a1.axvline(x, c='#52514e', lw=1, ls='--')
        a1.set_xlabel('toward-camera offset / height (clipped to +-0.6)'); a1.set_ylabel('count'); a1.legend(fontsize=7, frameon=False)
        a1.set_title(f'{m}: distribution', fontsize=10, loc='left')
        a2 = ax[2, j]; sb = np.linspace(-60, 80, 29)
        ts = [r for r in rs if r['category'] in ('tree', 'crown-only') and r['canopy_shear_deg'] is not None]
        a2.hist([np.clip(r['canopy_shear_deg'], -60, 80) for r in ts], bins=sb, color='#2a78d6', label='toward-camera shear (guessed depth)', edgecolor='#fcfcfb', linewidth=1)
        a2.hist([np.clip(r['lateral_shear_deg'], -60, 80) for r in ts], bins=sb, histtype='step', color='#eb6834', linewidth=2, label='lateral shear (pinned by the art)')
        for x in (T['shear'], -T['shear']): a2.axvline(x, c='#52514e', lw=1, ls='--')
        a2.set_xlabel('canopy shear, deg (top toward camera / right +)'); a2.set_ylabel('trees'); a2.legend(fontsize=7, frameon=False, loc='upper left')
        a2.set_title(f'{m}: canopy shear above 30 % height', fontsize=10, loc='left')
        for a_ in (a0, a1, a2):
            for sp in ('top', 'right'): a_.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(out / 'tree-balance.png', dpi=90, facecolor='#fcfcfb')
    return stats, per


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--maps', default=','.join(MAPS)); ap.add_argument('--out', default=str(R / 'level-editor/work/active/tree-balance-dec03/audit'))
    ap.add_argument('--dump-labels', action='store_true'); ap.add_argument('--threshold', type=float, default=0.15)
    ap.add_argument('--report-only', action='store_true', help='rebuild md/png from an existing tree-balance.json')
    a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    rows = []; dump = {}
    if a.report_only:
        rows = json.loads((out / 'tree-balance.json').read_text())['trees']; stats, per = report(rows, out, a.threshold)
        print(json.dumps(dict(stats=stats, per_map=per))); return
    for m in a.maps.split(','):
        for it in placed_items(m):
            if a.dump_labels:
                dump[f"{m}/{it['asset']}"] = measure(it, dump=True); continue
            r = measure(it)
            if r is None: continue
            r['map'] = m; rows.append(r)
            uw = r['upper_wood']
            print(f"{m:12s} {it['asset']:44s} H={r['height']:6.1f} tc={r['toward_camera_rel']:+.3f} lat={r['lateral_rel']:+.3f} [{r['rank_source']:9s}] "
                  f"top_tc={r['top_third']['toward_camera_rel']:+.3f} shear={r['canopy_shear_deg']} uwood_tc={uw['toward_camera_rel'] if uw else float('nan'):+.3f} "
                  f"reach={r.get('wood_reach')} lean={r['trunk_lean']}", file=sys.stderr)
    if a.dump_labels:
        (out / 'labels.json').write_text(json.dumps(dump, indent=1) + '\n'); return
    stats, per = report(rows, out, a.threshold)
    print(json.dumps(dict(stats=stats, per_map=per)))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""3D clearance of candidate endpoints against every INSTALLED Croisement03 placement (library scene, read-only).
World frame: glTF y-up; placed assets use the scene gameTransformMatrix (x+dx, depth+dy/sin35, height+dz/cos35, rotation
about the vertical through the group pivot is 0 for all C3 placements touched here - asserted). Endpoints sit at their contract
position. For every endpoint vertex inside a placed asset's AABB, an upward ray parity test against that asset's triangles
decides 'inside'. Reports per site/asset AABB overlap and interior vertex counts.
Memory: assets are loaded one at a time and only their AABB is kept; triangles are re-read per overlapping site and
culled to the endpoint's xz box; the parity test is chunked so each broadcast holds <= ~2e6 point-triangle pairs.
Usage: clearance.py holes|mounds out.json
"""
import json, math, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio
S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
W = Path(__file__).resolve().parents[1]
LIB = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library')
fam = sys.argv[1]
sites = json.loads((W / fam / 'sites.json').read_text())['sites']
sc = json.loads((LIB / 'scenes/croisement03.rhlos-map.json').read_text())
src = {a['id']: a for a in sc['assetSources']}
placed = []
def asset_tris(q):
    doc, b = glbio.load(LIB / src[q['asset']]['model'])
    tris = [x[3] for x in glbio.triangles(doc, b, doc.get('scene', 0))]
    return np.concatenate(tris) + q['offset']
no_mesh = []
for pl in sc['placements']:
    t = pl['transform']
    for a in pl['assets']:
        if a not in src: continue
        doc, b = glbio.load(LIB / src[a]['model'])
        if not doc.get('meshes'): no_mesh.append(a); continue
        assert t['rot_deg'] == 0, pl['id']
        off = np.array([t['dx'], t['dz'] / C, t['dy'] / S])
        lo = np.full(3, np.inf); hi = np.full(3, -np.inf)
        for x in glbio.triangles(doc, b, doc.get('scene', 0)):
            P = x[3].reshape(-1, 3) + off; lo = np.minimum(lo, P.min(0)); hi = np.maximum(hi, P.max(0))
        placed.append(dict(id=pl['id'], asset=a, offset=off, lo=lo, hi=hi))
        del doc, b
ends = {}
for ph in ('initial', 'applied'):
    d, b = glbio.load(W / fam / 'candidate-v1' / f'{ph}.glb')
    ends[ph] = np.concatenate([x[3] for x in glbio.triangles(d, b, 0)]).reshape(-1, 3)
def inside_count(P, T):
    if not len(P): return 0
    lo, hi = P.min(0), P.max(0)
    keep = ~((T[..., 0].max(1) < lo[0]) | (T[..., 0].min(1) > hi[0]) | (T[..., 2].max(1) < lo[2]) | (T[..., 2].min(1) > hi[2]) | (T[..., 1].max(1) < lo[1]))
    T = T[keep]
    if not len(T): return 0
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    cnt = np.zeros(len(P), int)
    step = max(1, int(2e6 // len(T)))
    for i in range(0, len(P), step):
        p = P[i:i + step, None, :]
        # barycentric in xz plane
        v0 = (c - a)[None, :, [0, 2]]; v1 = (b - a)[None, :, [0, 2]]; v2 = p[..., [0, 2]] - a[None, :, [0, 2]]
        d00 = (v0 * v0).sum(-1); d01 = (v0 * v1).sum(-1); d11 = (v1 * v1).sum(-1); d20 = (v2 * v0).sum(-1); d21 = (v2 * v1).sum(-1)
        den = d00 * d11 - d01 * d01; ok = np.abs(den) > 1e-12
        u = np.where(ok, (d11 * d20 - d01 * d21) / np.where(ok, den, 1), -1); v = np.where(ok, (d00 * d21 - d01 * d20) / np.where(ok, den, 1), -1)
        hit = (u >= 0) & (v >= 0) & (u + v <= 1)
        y = a[None, :, 1] + u * (c - a)[None, :, 1] + v * (b - a)[None, :, 1]
        cnt[i:i + step] = (hit & (y > p[..., 1])).sum(1)
    return int((cnt % 2 == 1).sum())
rows = []
for s in sites:
    ep = np.array(s['endpoint_position'], float); r = dict(site=s['id'], status=s['status'], display_position=s['display_position'], contacts=[])
    for ph, V in ends.items():
        P = V + ep; lo, hi = P.min(0), P.max(0)
        for q in placed:
            if (q['hi'] < lo).any() or (q['lo'] > hi).any(): continue
            m = ((P >= q['lo']) & (P <= q['hi'])).all(1)
            r['contacts'].append(dict(phase=ph, placement=q['id'], asset=q['asset'], vertices_in_aabb=int(m.sum()), vertices_inside=inside_count(P[m], asset_tris(q))))
    rows.append(r)
    print(s['id'], s['status'], [(c['phase'][0], c['asset'].replace('croisement03-', ''), c['vertices_in_aabb'], c['vertices_inside']) for c in r['contacts']], flush=True)
Path(sys.argv[2]).write_text(json.dumps(dict(status='READ_ONLY_CLEARANCE_AUDIT', method=__doc__, family=fam, assets_without_meshes=no_mesh, scene_sha256=__import__('hashlib').sha256((LIB / 'scenes/croisement03.rhlos-map.json').read_bytes()).hexdigest(), rows=rows), indent=1) + '\n')

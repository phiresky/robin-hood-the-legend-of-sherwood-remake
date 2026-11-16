#!/usr/bin/env python3
"""Per-instance footprint and receiver-dependency audit for the 14 C3 mission patch families.

Reads (read-only): work/active/croisement03/state-scope.json, source-states/mission-patches,
baseline/Croisement03.rhp.json (sight obstacles + native masks), baseline/masks.
Footprint = union over initial/transition/final frames of opaque pixels (alpha>=128 and RGB565 != 0x07c0).
Receiver test: footprint pixels inside each sight obstacle's ground polygon (z_bottom) and inside its
screen silhouette approximation (ground polygon unioned with polygon lifted by z_top); native mask overlap.
"""
import json, sys, hashlib, collections
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
ACT = ROOT / 'level-editor/work/active/croisement03'
OUT = Path(sys.argv[1])
W, H = 1408, 960
BANK = {52, 53, 54, 94, 95, 96, 97}

hier = json.load(open(ACT / 'asset-hierarchy.json'))
owner = {int(p['source'].split('-')[1]): p['group'] for p in hier['parts']}
rhp = json.load(open(ACT / 'baseline/Croisement03.rhp.json'))
scope = json.load(open(ACT / 'state-scope.json'))
mman = json.load(open(ACT / 'baseline/masks/manifest.json'))

def poly_mask(pts):
    im = Image.new('L', (W, H), 0)
    if len(pts) >= 3:
        ImageDraw.Draw(im).polygon([tuple(p) for p in pts], fill=255)
    return np.array(im) > 0

ground, silhouette = {}, {}
for i, so in enumerate(rhp['sight_obstacles']):
    g = [(p['x'], p['y']) for p in so['points']]
    top = [(p['x'], p['y'] - p['z_top']) for p in so['points']]
    ground[i] = poly_mask(g)
    s = ground[i].copy()
    for a, b, c, d in zip(g, g[1:] + g[:1], top[1:] + top[:1], top):
        s |= poly_mask([a, b, c, d])
    silhouette[i] = s | poly_mask(top)

masks = {}
for m in mman['masks']:
    a = np.array(Image.open(ACT / 'baseline/masks' / m['png'])) > 0
    full = np.zeros((H, W), bool)
    x0, y0 = m['box_top_left']; h, w = a.shape
    xs, ys = max(0, x0), max(0, y0)
    xe, ye = min(W, x0 + w), min(H, y0 + h)
    if xe > xs and ye > ys:
        full[ys:ye, xs:xe] = a[ys - y0:ye - y0, xs - x0:xe - x0]
    masks[m['index']] = full

def opaque(path):
    a = np.array(Image.open(path).convert('RGBA'))
    r, g, b = (a[..., 0].astype(int) >> 3), (a[..., 1].astype(int) >> 2), (a[..., 2].astype(int) >> 3)
    return (a[..., 3] >= 128) & (((r << 11) | (g << 5) | b) != 0x07C0)

rows = []
for fam, lst in scope['profile_families'].items():
    for inst in lst:
        fp = {k: np.zeros((H, W), bool) for k in ('initial', 'transition', 'final', 'last_transition')}
        for st, rec in inst['states'].items():
            frames = rec['frames']
            for idx, fr in enumerate(frames):
                op = opaque(ACT / 'source-states' / fr['image'])
                x0, y0, w, h = fr['bbox']
                full = np.zeros((H, W), bool)
                xs, ys, xe, ye = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
                if xe > xs and ye > ys:
                    full[ys:ye, xs:xe] = op[ys - y0:ye - y0, xs - x0:xe - x0]
                fp[st] |= full
                if st == 'transition' and idx == len(frames) - 1:
                    fp['last_transition'] |= full
        union = fp['initial'] | fp['transition'] | fp['final']
        n = int(union.sum())
        gr = {owner.get(i, 'obstacle-%03d' % i): int((union & ground[i]).sum()) for i in ground if (union & ground[i]).any()}
        sil = {owner.get(i, 'obstacle-%03d' % i): int((union & silhouette[i]).sum()) for i in silhouette if (union & silhouette[i]).any()}
        bank_g = sum(int((union & ground[i]).sum()) for i in BANK)
        bank_s = sum(int((union & silhouette[i]).sum()) for i in BANK)
        mk = {i: int((union & masks[i]).sum()) for i in masks if (union & masks[i]).any()}
        ys, xs = np.nonzero(union)
        rows.append(dict(family=fam, id=inst['id'], mission=inst['mission'], runtime_patch_index=inst['runtime_patch_index'],
                         origin=[inst['sprite']['position_x'], inst['sprite']['position_y'], inst['sprite']['elevation']],
                         frames={k: v['frame_count'] for k, v in inst['states'].items()},
                         footprint_pixels=n, footprint_bbox=[int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if n else None,
                         onmap_fraction=1.0,
                         ground_overlap_by_owner=gr, silhouette_overlap_by_owner=sil,
                         bank_ground_pixels=bank_g, bank_silhouette_pixels=bank_s, native_mask_overlap=mk))
fams = collections.OrderedDict()
for r in rows:
    f = fams.setdefault(r['family'], dict(instances=0, sites=set(), missions=set(), bank_ground_max=0, bank_sil_max=0, owners=collections.Counter(), sil_owners=collections.Counter()))
    f['instances'] += 1; f['sites'].add(tuple(r['origin'])); f['missions'].add(r['mission'])
    f['bank_ground_max'] = max(f['bank_ground_max'], r['bank_ground_pixels']); f['bank_sil_max'] = max(f['bank_sil_max'], r['bank_silhouette_pixels'])
    f['owners'].update(r['ground_overlap_by_owner']); f['sil_owners'].update(r['silhouette_overlap_by_owner'])
summary = {k: dict(instances=v['instances'], sites=sorted(v['sites']), missions=sorted(v['missions']), bank_ground_pixels_max=v['bank_ground_max'],
                   bank_silhouette_pixels_max=v['bank_sil_max'], ground_owner_pixels=dict(v['owners'].most_common()), silhouette_owner_pixels=dict(v['sil_owners'].most_common()))
           for k, v in fams.items()}
OUT.mkdir(parents=True, exist_ok=True)
json.dump(dict(status='READ_ONLY_FOOTPRINT_AUDIT', method=__doc__, bank_obstacles=sorted(BANK),
               inputs={str(p.relative_to(ROOT)): hashlib.sha256(open(p, 'rb').read()).hexdigest() for p in [ACT / 'state-scope.json', ACT / 'baseline/Croisement03.rhp.json', ACT / 'asset-hierarchy.json']},
               families=summary, instances=rows), open(OUT / 'site-dependencies.json', 'w'), indent=1)
for k, v in summary.items():
    print(k, v['instances'], 'sites', len(v['sites']), 'bankG', v['bank_ground_pixels_max'], 'bankS', v['bank_silhouette_pixels_max'], 'ground', dict(list(v['ground_owner_pixels'].items())[:5]))

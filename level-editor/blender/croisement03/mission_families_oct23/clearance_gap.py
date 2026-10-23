#!/usr/bin/env python3
"""Vertical gap check for clearance contacts: for each (site, placement) pair flagged in clearance-<fam>.json, the
lowest asset triangle vertex (after xz-clipping the asset to the endpoint footprint box) vs the endpoint's top.
Gap > 0 means the asset geometry is entirely above the endpoint there (e.g. a crown overhead), so parity 'inside'
counts from open foliage sheets are not contacts. Memory: one asset at a time.
Usage: clearance_gap.py holes|mounds"""
import json, sys, math
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio
S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
W = Path(__file__).resolve().parents[1]; LIB = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library')
fam = sys.argv[1]; rep = json.loads((W / f'analysis/clearance-{fam}.json').read_text())
sc = json.loads((LIB / 'scenes/croisement03.rhlos-map.json').read_text()); src = {a['id']: a for a in sc['assetSources']}; pls = {p['id']: p for p in sc['placements']}
ends = {}
for ph in ('initial', 'applied'):
    d, b = glbio.load(W / fam / 'candidate-v1' / f'{ph}.glb'); ends[ph] = np.concatenate([x[3] for x in glbio.triangles(d, b, 0)]).reshape(-1, 3)
sites = {s['id']: s for s in json.loads((W / fam / 'sites.json').read_text())['sites']}
for r in rep['rows']:
    for c in r['contacts']:
        P = ends[c['phase']] + np.array(sites[r['site']]['endpoint_position']); lo, hi = P.min(0), P.max(0)
        t = pls[c['placement']]['transform']; off = np.array([t['dx'], t['dz'] / C, t['dy'] / S])
        doc, b = glbio.load(LIB / src[c['asset']]['model'])
        V = np.concatenate([x[3].reshape(-1, 3) for x in glbio.triangles(doc, b, doc.get('scene', 0))]) + off
        m = (V[:, 0] >= lo[0]) & (V[:, 0] <= hi[0]) & (V[:, 2] >= lo[2]) & (V[:, 2] <= hi[2])
        c['asset_min_height_in_footprint'] = float(V[m, 1].min()) if m.any() else None
        c['endpoint_top'] = float(hi[1]); c['vertical_gap'] = None if not m.any() else float(V[m, 1].min() - hi[1])
        c['asset_vertices_in_footprint'] = int(m.sum())
        # heightfield: endpoint max height per 0.5-unit xz cell; asset vertices strictly below it penetrate the endpoint volume
        g = 0.5; ix = ((P[:, 0] - lo[0]) / g).astype(int); iz = ((P[:, 2] - lo[2]) / g).astype(int)
        hf = np.full((ix.max() + 1, iz.max() + 1), -np.inf); np.maximum.at(hf, (ix, iz), P[:, 1])
        Q = V[m]; qx = np.clip(((Q[:, 0] - lo[0]) / g).astype(int), 0, hf.shape[0] - 1); qz = np.clip(((Q[:, 2] - lo[2]) / g).astype(int), 0, hf.shape[1] - 1)
        c['asset_vertices_under_endpoint_surface'] = int((Q[:, 1] < hf[qx, qz] - 1e-3).sum())
        print(r['site'], c['phase'], c['asset'], c['vertices_inside'], 'asset verts in footprint', int(m.sum()), 'min h', c['asset_min_height_in_footprint'], 'under', c['asset_vertices_under_endpoint_surface'], 'top', round(hi[1], 2))
(W / f'analysis/clearance-{fam}.json').write_text(json.dumps(rep, indent=1) + '\n')

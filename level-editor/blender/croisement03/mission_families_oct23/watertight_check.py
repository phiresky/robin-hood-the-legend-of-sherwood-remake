#!/usr/bin/env python3
"""Edge-manifold check of the aperture terrain (outside + all caps, scene current-apertures, wells excluded):
every edge must be shared by exactly 2 triangles except edges on the map rectangle border. Usage: watertight_check.py glb out.json"""
import sys, json, collections
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent)); import glbio
d, b = glbio.load(sys.argv[1]); E = collections.Counter(); n = 0
for ni, pi, mat, T in glbio.triangles(d, b, 1):
    if 'sealed well' in d['nodes'][ni]['name']: continue
    q = np.round(T * 8 * 1000).astype(np.int64)  # in y-up after root rotation; x and z
    for t in q:
        n += 1
        for i in range(3):
            a, c = tuple(t[i][[0, 2]]), tuple(t[(i + 1) % 3][[0, 2]]); E[(min(a, c), max(a, c))] += 1
xs = [k[0][0] for k in E] + [k[1][0] for k in E]; zs = [k[0][1] for k in E] + [k[1][1] for k in E]
X0, X1, Z0, Z1 = min(xs), max(xs), min(zs), max(zs)
on_border = lambda e: (e[0][0] == e[1][0] and e[0][0] in (X0, X1)) or (e[0][1] == e[1][1] and e[0][1] in (Z0, Z1))
bad = [k for k, v in E.items() if (v != 2 and not on_border(k)) or (on_border(k) and v != 1)]
r = dict(status='PASS' if not bad else 'FAIL', triangles=n, edges=len(E), non_manifold_edges=len(bad), sample=[[[int(v) for v in p] for p in k] for k in bad[:5]])
Path(sys.argv[2]).write_text(json.dumps(r, indent=1) + '\n'); print(r)

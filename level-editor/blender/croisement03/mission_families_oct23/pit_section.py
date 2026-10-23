#!/usr/bin/env python3
"""Ground-level (y = 0) cross-section of the saved hole applied endpoint, as closed loops in sprite-local screen
coordinates (x, z*sin35). Segment endpoints are chained with a 1e-4 tolerance; open chains are reported.
Usage: pit_section.py applied.glb out.json"""
import sys, json, math
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent)); import glbio
S = math.sin(math.radians(35))
d, b = glbio.load(sys.argv[1]); res = {}
for ni, pi, mat, T in glbio.triangles(d, b):
    segs = []
    for t in T:
        pts = []
        for i in range(3):
            a, c = t[i], t[(i + 1) % 3]
            if (a[1] < 0) != (c[1] < 0):
                s = a[1] / (a[1] - c[1]); p = a + s * (c - a); pts.append((round(float(p[0]), 4), round(float(p[2] * S), 4)))
        if len(pts) == 2 and pts[0] != pts[1]: segs.append(tuple(pts))
    adj = {}
    for p, q in segs: adj.setdefault(p, []).append(q); adj.setdefault(q, []).append(p)
    used = set(); loops = []; open_ = 0
    for p0, q0 in segs:
        if (p0, q0) in used or (q0, p0) in used: continue
        loop = [p0, q0]; used.add((p0, q0))
        while True:
            cur, prev = loop[-1], loop[-2]
            nxt = [n for n in adj[cur] if (cur, n) not in used and (n, cur) not in used]
            if not nxt: break
            used.add((cur, nxt[0])); loop.append(nxt[0])
            if nxt[0] == loop[0]: break
        closed = loop[-1] == loop[0]
        if not closed: open_ += 1; continue
        P = np.array(loop[:-1]); a = 0.5 * float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))
        loops.append(dict(area=abs(a), n=len(P), centroid=P.mean(0).round(2).tolist(), points=P.tolist()))
    loops.sort(key=lambda l: -l['area'])
    res[f'prim{pi}-{d["materials"][mat]["name"][-30:]}'] = dict(segments=len(segs), closed_loops=len(loops), open_chains=open_, loops=loops)
    print(pi, len(segs), 'loops', len(loops), 'open', open_, [(round(l['area'], 1), l['centroid']) for l in loops[:5]])
Path(sys.argv[2]).write_text(json.dumps(res) + '\n')

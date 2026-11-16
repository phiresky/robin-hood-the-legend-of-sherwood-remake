#!/usr/bin/env python3
"""Content equivalence of a master re-export vs the approved GLB: per material name, the multiset of triangles
(world positions, all TEXCOORD sets) and the image bytes. Usage: compare_master.py approved.glb reexport.glb out.json"""
import sys, json, re, hashlib
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent)); import glbio
def load(p):
    d, b = glbio.load(p); W = glbio.node_matrices(d); out = {}
    for ni, n in enumerate(d['nodes']):
        if 'mesh' not in n: continue
        for pr in d['meshes'][n['mesh']]['primitives']:
            name = re.sub(r'\.\d{3}$', '', d['materials'][pr['material']]['name'])
            pos = glbio.accessor(d, b, pr['attributes']['POSITION']).astype(float) @ W[ni][:3, :3].T + W[ni][:3, 3]
            idx = glbio.accessor(d, b, pr['indices']).astype(np.int64).reshape(-1, 3) if 'indices' in pr else np.arange(len(pos)).reshape(-1, 3)
            uvs = [glbio.accessor(d, b, pr['attributes'][k]).astype(float) for k in sorted(pr['attributes']) if k.startswith('TEXCOORD')]
            rows = np.concatenate([pos[idx].reshape(len(idx), -1)] + [u[idx].reshape(len(idx), -1) for u in uvs], 1)
            # canonicalise vertex order inside each triangle and triangle order
            t = rows.reshape(len(idx), 3, -1); t = np.sort(np.round(t, 4).view([('', float)] * t.shape[2]).reshape(len(idx), 3), axis=1).view(float).reshape(len(idx), -1)
            out.setdefault(name, []).append(t)
    imgs = sorted(hashlib.sha256(glbio.view_bytes(d, b, im['bufferView'])).hexdigest() for im in d.get('images', []))
    return {k: np.concatenate(v)[np.lexsort(np.concatenate(v).T[::-1])] for k, v in out.items()}, imgs
A, ia = load(sys.argv[1]); B, ib = load(sys.argv[2])
rep = dict(materials_equal=sorted(A) == sorted(B), triangles={k: [len(A[k]), len(B.get(k, []))] for k in A})
dev = {k: float(np.abs(A[k] - B[k]).max()) if k in B and A[k].shape == B[k].shape else None for k in A}
rep['max_abs_deviation'] = dev; rep['images_identical'] = ia == ib; rep['image_count'] = [len(ia), len(ib)]
rep['status'] = 'EQUIVALENT' if rep['materials_equal'] and all(v is not None and v <= 1e-3 for v in dev.values()) else 'DIFFERENT'
Path(sys.argv[3]).write_text(json.dumps(rep, indent=1) + '\n'); print(rep['status'], {k: v for k, v in list(dev.items())[:4]}, rep['images_identical'])

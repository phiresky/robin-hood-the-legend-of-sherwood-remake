"""Frozen review cameras for the bank geometry revision (pure python).

Usage: python3 bank_geometry_frames_oct21.py <revision dir> <stage dir> <out frames.json>

Per target (each group alone and the whole bank) and per saved bookmark direction 'Bank view0..7'
(view0 = original game camera direction), the orthographic frame is fitted to the UNION of the
approved and candidate geometry so before/after sheets share identical cameras. Two extra frames
reproduce the original game camera at exactly one source pixel per render pixel over the bank crop.
"""
import sys, json
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import load, unproject
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as rv
import check_bank_geometry_oct21 as ck

GROUPS = {'group-052': ['Candidate bank 52'], 'group-053': ['Candidate bank 53'], 'group-054': ['Candidate bank 54'],
          'group-094': ['building-094.001'], 'group-095': ['building-095.001'], 'group-096': ['building-096.001'],
          'group-097': ['building-097.001']}
NATIVE_CROP = (0, 80, 704, 560)  # x0, y0, x1, y1 in source pixels


def main(rev, stage, out):
    rev = Path(rev)
    meta = json.loads((rev / 'extract/baseline-geometry.json').read_text())
    base = {n: ops.from_worker(load(rev / 'extract/baseline-geometry.npz', n))['V'] for n in rv.ALL}
    cand = {n: ck.load_stage(stage, n)['V'] for n in rv.ALL}
    targets = dict(GROUPS)
    targets['whole'] = list(rv.ALL)
    frames = []
    for t, names in targets.items():
        P = np.concatenate([base[n] for n in names] + [cand[n] for n in names])
        res = 512 if t == 'whole' else 384
        for i in range(8):
            M = np.array(meta['cameras'][f'Bank view{i}']['matrix_world'])
            Rm = M[:3, :3]
            loc = P @ Rm  # camera-axis coordinates
            lo, hi = loc.min(0), loc.max(0)
            c = (lo + hi) / 2
            pos = Rm @ np.array([c[0], c[1], hi[2] + 3000.0])
            W = np.eye(4)
            W[:3, :3] = Rm
            W[:3, 3] = pos
            frames.append({'key': f'{t}-view{i}', 'target': t, 'view': i, 'objects': names, 'mode': 'solid',
                           'matrix_world': W.tolist(), 'ortho_scale': float(max(hi[0] - lo[0], hi[1] - lo[1]) * 1.1),
                           'resolution': [res, res]})
    # original game camera, one source pixel per render pixel
    x0, y0, x1, y1 = NATIVE_CROP
    M = np.array(meta['cameras']['Bank view0']['matrix_world'])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    pos = unproject(np.array(cx), np.array(cy), np.array(-4000.0))
    W = np.eye(4)
    W[:3, :3] = M[:3, :3]
    W[:3, 3] = pos
    for mode in ('textured', 'solid'):
        frames.append({'key': f'native-{mode}', 'target': 'whole', 'view': 0, 'objects': list(rv.ALL), 'mode': mode,
                       'matrix_world': W.tolist(), 'ortho_scale': float(max(x1 - x0, y1 - y0)),
                       'resolution': [x1 - x0, y1 - y0], 'native_crop': [x0, y0, x1, y1]})
    Path(out).write_text(json.dumps({'frames': frames, 'native_crop': NATIVE_CROP,
                                     'view0': 'Bank view0 = original game camera direction (35 deg oblique orthographic)'}, indent=1) + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:4])

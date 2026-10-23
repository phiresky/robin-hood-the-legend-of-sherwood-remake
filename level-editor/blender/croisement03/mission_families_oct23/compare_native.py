#!/usr/bin/env python3
"""Compare a 1:1 game-camera render (rect = native frame placement) against the native frame.
Usage: compare_native.py render.png native.png [tol]  -> JSON (opaque native px, covered, exact<=tol, mean abs)."""
import sys, json
import numpy as np
from PIL import Image
r = np.array(Image.open(sys.argv[1]).convert('RGBA')).astype(int); n = np.array(Image.open(sys.argv[2]).convert('RGBA')).astype(int)
tol = int(sys.argv[3]) if len(sys.argv) > 3 else 2
rr, gg, bb = n[..., 0] >> 3, n[..., 1] >> 2, n[..., 2] >> 3
op = (n[..., 3] >= 128) & (((rr << 11) | (gg << 5) | bb) != 0x07C0)
assert r.shape[:2] == n.shape[:2], (r.shape, n.shape)
cov = op & (r[..., 3] > 127); d = np.abs(r[..., :3] - n[..., :3]).max(-1)
extra = (~op) & (r[..., 3] > 127)
print(json.dumps(dict(native_opaque=int(op.sum()), covered=int(cov.sum()), exact_within_tol=int((cov & (d <= tol)).sum()), tol=tol,
                      mean_abs_on_covered=float(np.abs(r[..., :3] - n[..., :3])[cov].mean()) if cov.any() else None, extra_outside_native=int(extra.sum()))))

"""Texel-centre coverage of UV triangles (shared by restore_fill.py and render_card.py)."""
import numpy as np


def coverage(uvs, tris, W, H):
    """Texel centres inside any UV triangle."""
    cov = np.zeros((H, W), bool)
    for t in tris:
        p = np.array([uvs[i] for i in t]) * [W, H]
        x0, y0 = np.floor(p.min(0)).astype(int); x1, y1 = np.ceil(p.max(0)).astype(int)
        x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(W, x1 + 1), min(H, y1 + 1)
        if x1 <= x0 or y1 <= y0: continue
        X, Y = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
        (ax, ay), (bx, by), (cx, cy) = p
        d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(d) < 1e-12: continue
        l1 = ((by - cy) * (X - cx) + (cx - bx) * (Y - cy)) / d; l2 = ((cy - ay) * (X - cx) + (ax - cx) * (Y - cy)) / d; l3 = 1 - l1 - l2
        cov[y0:y1, x0:x1] |= (l1 >= -1e-6) & (l2 >= -1e-6) & (l3 >= -1e-6)
    return cov

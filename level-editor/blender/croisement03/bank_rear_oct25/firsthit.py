"""First-hit sampler for two-sided approved stone; no fallback or geometry edits."""
import numpy as np
from mathutils import Matrix,Vector
NAVY=np.array([16,32,51]);HIT_TOL=.08;VIEW0_BAND=.3
class Sampler:
    def __init__(self, views, sheet, mask, solid, tree):
        self.views, self.sheet, self.tree = views, sheet.astype(np.float64), tree
        self.edit = mask[..., 3] == 0
        navy = np.abs(sheet[..., :3].astype(int) - NAVY).max(2) <= 12
        dark = (sheet[..., :3].max(2) <= 15) & (solid[..., :3].max(2) >= 90)
        self.support = self.edit & ~navy & ~dark
        self.rejected_support = int((self.edit & ~self.support).sum())
        self.cams = []
        for v in views:
            Mw = Matrix(v['camera_matrix_world']); inv = Mw.inverted()
            d = np.array(Mw.to_3x3() @ Vector((0, 0, 1)))
            self.cams.append((np.array(inv, np.float64), d / np.linalg.norm(d), v))
        self.view_counts = [0] * len(views)

    def run(self, pos, nrm):
        n = len(pos)
        scores = np.stack([np.abs(nrm @ d) for _, d, _ in self.cams], 1)  # (n, views)
        order = np.argsort(-scores, 1, kind='stable')
        # view0 preference: move view 0 to the front where it is within VIEW0_BAND of the best facing view
        pref = (scores[:, 0] > 0) & (scores[:, 0] >= scores.max(1) - VIEW0_BAND)
        rest = np.array([[v for v in row if v != 0] for row in order[pref]], np.int64).reshape(-1, len(self.cams) - 1)
        order[pref] = np.concatenate([np.zeros((int(pref.sum()), 1), np.int64), rest], 1)
        colors = np.zeros((n, 3)); done = np.zeros(n, bool); src_view = np.full(n, -1)
        for rank in range(len(self.cams)):
            vi = order[:, rank]
            for v, (inv, d, view) in enumerate(self.cams):
                sel = np.flatnonzero(~done & (vi == v) & (scores[np.arange(n), v] > 0))
                if not len(sel):
                    continue
                p = pos[sel]; loc = p @ inv[:3, :3].T + inv[:3, 3]
                c = view['crop']; s = view['ortho_scale']
                px = c['left'] + (.5 + loc[:, 0] / s) * c['width']
                py = c['top'] + (.5 - loc[:, 1] / s) * c['height']
                ix, iy = np.floor(px).astype(int), np.floor(py).astype(int)
                ok = (ix >= c['left']) & (ix < c['left'] + c['width']) & (iy >= c['top']) & (iy < c['top'] + c['height'])
                ok[ok] = self.edit[iy[ok], ix[ok]]
                # bilinear over supported editable pixels inside the tile
                fx, fy = px - .5, py - .5
                x0, y0 = np.floor(fx).astype(int), np.floor(fy).astype(int); ax, ay = fx - x0, fy - y0
                acc = np.zeros((len(sel), 3)); wsum = np.zeros(len(sel))
                for dx, dy, w in ((0, 0, (1 - ax) * (1 - ay)), (1, 0, ax * (1 - ay)), (0, 1, (1 - ax) * ay), (1, 1, ax * ay)):
                    xx = np.clip(x0 + dx, c['left'], c['left'] + c['width'] - 1); yy = np.clip(y0 + dy, c['top'], c['top'] + c['height'] - 1)
                    sup = self.support[yy, xx] & ok
                    acc += self.sheet[yy, xx, :3] * (w * sup)[:, None]; wsum += w * sup
                ok &= wsum > 1e-6
                dvec = Vector(d)
                for k in np.flatnonzero(ok):
                    q = Vector(p[k]); hit, _, _, _ = self.tree.ray_cast(q + dvec * 3000.0, -dvec)
                    if hit is None or (hit - q).length > HIT_TOL:
                        ok[k] = False
                idx = sel[ok]
                colors[idx] = acc[ok] / wsum[ok, None]; done[idx] = True; src_view[idx] = v
                self.view_counts[v] += int(ok.sum())
        return colors, done, src_view


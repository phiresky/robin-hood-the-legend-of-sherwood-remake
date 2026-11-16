#!/usr/bin/env python3
"""Croisement02 -> Croisement03 palette transfer learned from exact same-profile native frame pairs.

The shared profiles 'Croisement01 - hole' and 'Croisement01 - hiding Pc' have identical offsets, delays,
sounds and opaque masks in Trapcr02 and Trapcr03; only RGB differs (per-map palette). Every opaque pixel
pair (same frame, same coordinate) is a correspondence C02 rgb -> C03 rgb.
Mapping: exact LUT where the C02 colour was observed (majority C03 value); otherwise inverse-distance
k-nearest-neighbour delta in RGB over the observed C02 colours. Leave-one-frame-out accuracy is reported.
"""
import glob, json, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

D = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data/Animations/Day')
PROFILES = ['Croisement01 - hole', 'Croisement01 - hiding Pc']
K = 8


def opaque(a):
    r, g, b = (a[..., 0].astype(int) >> 3), (a[..., 1].astype(int) >> 2), (a[..., 2].astype(int) >> 3)
    return (a[..., 3] >= 128) & (((r << 11) | (g << 5) | b) != 0x07C0)


def pairs():
    out = []
    for prof in PROFILES:
        for f2 in sorted(glob.glob(str(D / 'Trapcr02.rhs.d' / prof / '*/*.png'))):
            rel = f2.split(prof + '/')[1]
            f3 = D / 'Trapcr03.rhs.d' / prof / rel
            a2 = np.array(Image.open(f2).convert('RGBA')); a3 = np.array(Image.open(f3).convert('RGBA'))
            assert a2.shape == a3.shape
            m2, m3 = opaque(a2), opaque(a3)
            assert (m2 == m3).all(), (prof, rel)
            out.append(dict(frame=prof + '/' + rel, c2=a2[m2][:, :3].astype(int), c3=a3[m3][:, :3].astype(int),
                            sha02=hashlib.sha256(open(f2, 'rb').read()).hexdigest(), sha03=hashlib.sha256(open(f3, 'rb').read()).hexdigest()))
    return out


class Transfer:
    def __init__(self, c2, c3):
        key = c2[:, 0] * 65536 + c2[:, 1] * 256 + c2[:, 2]
        order = np.argsort(key, kind='stable')
        key, c3s = key[order], c3[order]
        uniq, start = np.unique(key, return_index=True)
        lut = {}
        for i, u in enumerate(uniq):
            seg = c3s[start[i]: start[i + 1] if i + 1 < len(uniq) else len(key)]
            vals, counts = np.unique(seg, axis=0, return_counts=True)
            lut[int(u)] = vals[np.argmax(counts)]
        self.lut = lut
        self.src = np.array([[u >> 16, (u >> 8) & 255, u & 255] for u in lut], float)
        self.delta = np.array([lut[u] for u in lut], float) - self.src
        self.tree = cKDTree(self.src)

    def __call__(self, rgb):
        rgb = np.asarray(rgb, int).reshape(-1, 3)
        key = rgb[:, 0] * 65536 + rgb[:, 1] * 256 + rgb[:, 2]
        out = np.empty_like(rgb)
        exact = np.array([int(k) in self.lut for k in key], bool)
        if exact.any():
            out[exact] = np.array([self.lut[int(k)] for k in key[exact]])
        if (~exact).any():
            d, i = self.tree.query(rgb[~exact].astype(float), k=K)
            w = 1.0 / np.maximum(d, 1e-6)
            delta = (self.delta[i] * w[..., None]).sum(1) / w.sum(1)[:, None]
            out[~exact] = np.clip(np.rint(rgb[~exact] + delta), 0, 255).astype(int)
        return out, exact


def build():
    P = pairs()
    c2 = np.concatenate([p['c2'] for p in P]); c3 = np.concatenate([p['c3'] for p in P])
    return Transfer(c2, c3), P


if __name__ == '__main__':
    out = Path(sys.argv[1])
    T, P = build()
    # leave-one-frame-out evaluation (kNN path only for colours unseen in other frames)
    errs, exact_n, n = [], 0, 0
    for i, p in enumerate(P):
        rest = [q for j, q in enumerate(P) if j != i]
        t = Transfer(np.concatenate([q['c2'] for q in rest]), np.concatenate([q['c3'] for q in rest]))
        pred, ex = t(p['c2'])
        errs.append(np.abs(pred - p['c3']).mean(1)); exact_n += int(ex.sum()); n += len(ex)
    e = np.concatenate(errs)
    base = np.concatenate([np.abs(p['c2'] - p['c3']).mean(1) for p in P])
    rep = dict(status='PALETTE_TRANSFER_MODEL', method=__doc__, frames=len(P), correspondences=int(sum(len(p['c2']) for p in P)),
               unique_c02_colours=len(T.lut), k=K,
               leave_one_frame_out=dict(mean_abs_rgb_error=float(e.mean()), p95=float(np.percentile(e, 95)), max=float(e.max()),
                                        lut_hit_fraction=exact_n / n, untransferred_mean_abs_rgb_difference=float(base.mean())),
               frames_pins=[dict(frame=p['frame'], c02=p['sha02'], c03=p['sha03']) for p in P])
    out.mkdir(parents=True, exist_ok=True)
    (out / 'palette-transfer.json').write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps({k: v for k, v in rep.items() if k not in ('frames_pins', 'method')}, indent=1))

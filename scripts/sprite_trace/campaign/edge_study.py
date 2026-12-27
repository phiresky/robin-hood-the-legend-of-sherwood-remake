"""Compare one-pixel silhouette treatments on disjoint native sprite poses."""

import argparse
import base64
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from fidelity import embedded_frames
from reconstruct_pixels import decode, reader
from scipy.ndimage import binary_erosion

light = np.array([0.2126, 0.7152, 0.0722])


def extract(pic):
    masks = (pic != 0) & (pic != 0xFFFF0000)
    rgb = pic.view("u1").reshape(*pic.shape, 4)[:, :, :3].astype("f")
    return rgb, masks


def edges(rgb, mask):
    rgb = np.pad(rgb, ((3, 3), (3, 3), (0, 0)))
    mask = np.pad(mask, 3)
    inside = binary_erosion(mask)
    pts = []
    for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        y, x = np.where(
            mask
            & ~np.roll(mask, (-dy, -dx), (0, 1))
            & np.roll(inside, (dy, dx), (0, 1))
        )
        pts.append(
            np.c_[
                rgb[y, x],
                rgb[y - dy, x - dx],
                rgb[y - 2 * dy, x - 2 * dx],
                np.full(len(x), dy),
                np.full(len(x), dx),
            ]
        )
    return np.vstack(pts)


def study(root, b):
    with ZipFile(root / "incremental" / (b + ".zip")) as z:
        rows, get = reader(z)
        cases = []
        for a in (
            "WaitingUpright",
            "WalkingUpright",
            "RunningUpright",
            "WaitingAlerted",
            "StandingUp",
            "WalkingSword",
            "WalkingBackwards",
            "StrikingRightSword",
            "Sitting",
            "FallingBackwards",
        ):
            subset = [r for r in rows if r["action"] == a]
            if len(subset) != 16:
                continue
            for i in sorted({0, len(subset[0]["frames"]) // 2}):
                for r in subset:
                    d = r["direction"]
                    x, y, raw = embedded_frames(
                        Path("CastViewer/assets"), b, r["action_id"]
                    )[d][i]
                    orig, m = extract(decode(base64.b64decode(raw)))
                    u, v, _, model = get(r, r["frames"][i])
                    rgb, n = extract(model)
                    w, h = (
                        max(m.shape[1] + int(x), n.shape[1] + int(u)) - int(min(x, u)),
                        max(m.shape[0] + int(y), n.shape[0] + int(v)) - int(min(v, y)),
                    )

                    def put(c, mask, xx, yy, u=u, v=v, x=x, y=y, h=h, w=w):
                        xx, yy = int(xx - min(u, x)), int(yy - min(v, y))
                        canvas = np.zeros((h, w, 3), "f")
                        canvas[yy : yy + mask.shape[0], xx : xx + mask.shape[1]] = c
                        valid = np.zeros((h, w), bool)
                        valid[yy : yy + mask.shape[0], xx : xx + mask.shape[1]] = mask
                        return canvas, valid

                    ref, rm = put(orig, m, x, y)
                    cur, cm = put(rgb, n, u, v)
                    contour = cm & ~binary_erosion(cm)
                    common = rm & contour
                    cases.append(
                        (a, d, edges(orig, m), edges(rgb, n), ref[common], cur[common])
                    )

    def sample(j):
        q = np.concatenate([c[j] for c in cases])
        out, inner, deep = q[:, :3], q[:, 3:6], q[:, 6:9]
        lum = inner @ light
        # Treat a locally stable interior as a proxy for the unblended color.
        ok = np.max(abs(inner - deep), axis=1) < 32
        detail = {}
        for key, f in [
            ("top", q[:, 9] == -1),
            ("bottom", q[:, 9] == 1),
            ("left", q[:, 10] == -1),
            ("right", q[:, 10] == 1),
            ("dark", lum < 75),
            ("bright", lum > 140),
            ("all", lum >= 0),
        ]:
            select = ok & f
            o = out[select]
            p = inner[select]
            detail[key] = [
                len(o),
                round(float((o - p).mean(0) @ light), 2),
                np.round((o - p).mean(0), 2).tolist(),
            ]
        return detail

    train = [t for t in cases if t[0].startswith(("Waiting", "Walking"))]
    test = [t for t in cases if t[0] not in {e[0] for e in train}]
    if not train or not test:
        raise ValueError(f"{b}: need separate training and test poses")

    def values(subset, j):
        return np.vstack([v[j] for v in subset])

    def evaluate(pair):
        t, c = [values(pair, j) for j in [4, 5]]
        return [
            (
                float(np.abs(t - np.clip(c * (1 - g) + g * color, 0, 255)).mean()),
                g,
                color.tolist(),
            )
            for color in map(
                np.array,
                [[0, 0, 0], [64, 39, 20], [100, 65, 35], [70, 70, 70], [45, 45, 45]],
            )
            for g in (0, 0.05, 0.1, 0.15, 0.25, 0.35)
        ]

    first = evaluate(train)
    last = evaluate(test)
    idx = min(range(len(first)), key=lambda i: first[i][0])
    return {
        "views": len(cases),
        "source": sample(2),
        "model": sample(3),
        "baseline": last[0],
        "selected": last[idx],
        "held_out": last,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    print(json.dumps({bank: study(args.root, bank) for bank in args.banks}, indent=2))

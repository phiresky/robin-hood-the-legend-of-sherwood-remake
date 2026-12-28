"""Restore Guard A's meal, hand motion and thrown bone in the 70-key Special action."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from armfit import align, unit
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd import prop_scale
from hood_fit import add_prop
from precision_feet import world
from repair_cast import append_track, refit, save, tracks_for, validate
from repair_mounted import _dimensions, _hand
from spatial_splat import Renderer

# Centers from multiview component centroids. Axes fit the second moments
# of the same pixels. The sprite loses the airborne bone at key 40.
FLIGHT = [
    ((9.21, 61.90, 1.97), (0.51, 2.35, -4.02)),
    ((15.59, 58.21, -6.67), (-1.83, -2.08, -3.76)),
    ((15.66, 28.81, -16.43), (-0.61, -4.73, 0.28)),
]


def parts(px, meat):
    pos, norm, color, tri = [], [], [], []
    i = np.arange(82)
    y = (i + 0.5) / 41 - 1
    r = np.sqrt(1 - y * y)
    t = i * 2.39996323
    v = np.stack([r * np.cos(t), y, r * np.sin(t)], 1)
    hull = ConvexHull(v)
    faces = hull.simplices.copy()
    p, q, s = v[faces].transpose(1, 0, 2)
    rev = (np.cross(q - p, s - p) * p).sum(1) < 0
    faces[rev] = faces[rev, ::-1]

    def ball(offset, size, rgb):
        tri.extend(faces + len(pos))
        pos.extend(v * size + offset)
        n = v / size
        norm.extend(n / np.linalg.norm(n, axis=1, keepdims=True))
        color.extend(np.broadcast_to(rgb, v.shape))

    if meat:
        ball([0, 2.2, 0], [1.35, 2.9, 1.45], [0.42, 0.155, 0.037])
        ball([0.2, 3.55, 0.1], [1.48, 1.65, 1.38], [0.55, 0.24, 0.055])
    else:
        ball([0, 0, 0], [0.57, 4.35, 0.54], [0.74, 0.56, 0.27])
        for sign in (-1, 1):
            for x in (-0.43, 0.43):
                ball([x, 3.87 * sign, 0], [0.63, 0.69, 0.66], [0.82, 0.7, 0.41])
    return np.array(pos) / px, np.array(norm), np.array(color), np.array(tri)


def put(src, dest):
    """Add the same meshes to uniform donors without changing their skeletons."""
    if not src.stem.startswith("Guard A") or src.resolve() == dest.resolve():
        raise ValueError("Supply a Guard A GLB and a separate output")
    a, doc = subset(src, ("",))
    if "Drumstick bone" in a.names:
        raise ValueError("Meal already present")
    data = bytearray(a.data)
    px = prop_scale(a, src.stem)
    c = next(c for c in a.a.animations if c.name == "Special")
    raw = next(c for c in doc["animations"] if c["name"] == "Special")
    tr = tracks_for(a, c)
    n = len(c.extras["frames"])
    if n != 70 or c.extras["loop"]:
        raise ValueError("Unexpected meal timing")
    for meat, name in enumerate(["Drumstick bone", "Roast"]):
        node = add_prop(doc, data, name, parts(px, meat))
        loc = np.zeros((n + 1, 3))
        q = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
        scale = np.zeros((n + 1, 3))
        for k in range(3, 40):
            if k < 37:
                m = world(a, tr, k)
                w = m[a.names["LeftHand"], :3, 3]
                palm = w * px + 1.8 * unit(w - m[a.names["LeftForeArm"], :3, 3])
                direction = unit(np.array([-0.53, 0.78, -0.47]))
                if k == 3:
                    direction = unit(np.array([-3.4, 4.8, -1.7]))
                if k == 36:
                    direction = unit(np.array([-1, 4, 0]))
                center = palm + 1.65 * direction
            else:
                center, direction = FLIGHT[k - 37]
            loc[k] = np.array(center) / px
            q[k] = Rotation.from_matrix(
                align(np.array([0.0, 1.0, 0.0]), unit(np.array(direction)))
            ).as_quat()
            scale[k] = max(0, (35 - k) / 32) ** 0.52 if meat else 1
        for keys in (q, loc):
            keys[:3] = keys[3]
            keys[40:] = keys[39]
        for kind, values in (("scale", scale), ("translation", loc), ("rotation", q)):
            append_track(doc, data, raw, (node, kind), validate(values, kind, n, False))
            if kind == "scale":
                raw["samplers"][raw["channels"][-1]["sampler"]][
                    "interpolation"
                ] = "STEP"
    save(dest, doc, data)


def gesture(bank, c, a, tr, idle, gpu):
    # Register the legs to a standing pose and recover the elbow from the
    # palm positions measured in the front and side views.
    if len(c.extras["frames"]) != 70:
        raise ValueError("Unexpected meal timing")
    bind, h, px = _dimensions(a, bank)
    points = {
        1: (5, 31, 4),
        2: (-3.5, 31, 6),
        3: (1, 34, 12.5),
        4: (3.5, 39.4, 13),
        35: (3, 40, 13.4),
        36: (4.2, 46, 15),
        37: (11.5, 54.5, 9),
        38: (3, 43, 16.3),
        39: (9, 34, 12),
    }
    for k in range(70):
        for key in tr:
            if key[0].endswith(("Leg", "Foot", "ToeBase")) or key[0] == "Hips":
                tr[key][k] = idle[key][0]
            if key[0].startswith("Left") and key[0].endswith(
                ("Arm", "Hand", "Shoulder")
            ):
                tr[key][k] = idle[key][0]
        if 1 <= k <= 39:
            p = points.get(k, (3.75, 40.5 + 0.65 * np.cos(k * np.pi * 0.5), 13.1))
            _hand(a, bind, world(a, tr, k), h, tr, k, "Left", np.array(p) / px)
    solve(gpu, bank, c, a, tr, 8)
    for k in range(70):
        tighten(a, tr, k, px, ("Right",))


def run(src, dest):
    if src.stem != "Guard A00" or src.resolve() == dest.resolve():
        raise ValueError("Use a Guard A00 GLB and a separate output")
    a, _ = subset(src, ("WaitingUpright",))
    idle = tracks_for(a, next(c for c in a.a.animations if c.name == "WaitingUpright"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        trial = Path(tmp) / src.name
        gpu = Renderer()
        try:

            def fit(bank, c, a, tr, orig):
                gesture(bank, c, a, tr, idle, gpu)

            refit(src, trial, only={"Special"}, hook=fit)
        finally:
            gpu.close()
        put(trial, dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out / args.src.name)

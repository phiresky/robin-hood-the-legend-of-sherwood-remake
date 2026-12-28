"""Fit crossbow equip and wall lookout poses after stock_extract, before uniform_review."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from arm_swivel import smooth
from batches import height
from carryfit import subset
from guard_bank import solve
from guard_parry import rotate_towards
from halberd import prop_scale
from precision_feet import world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_fall import LEAN_KEYS
from stock_playback import axes, correct, grasp

EQUIP = ("TransitionEquipBow", "TransitionUnequipBow")
# Exact sprite matches across all sixteen facings, including both endpoints.
RAISE_KEYS = (2, 1, 0, 1, 2)
# Warm glove centers triangulated in sprite pixels. During the first two
# keys out of idle the hand is still close to the stock.
PALMS = {0: (-3.2, 35, 26.8), 1: (-0.5, 34, 24)}
HELD = (-3.8, 36.8, 25.4)


def glove(a):
    indices = np.arange(len(a.j)), a.w.argmax(1)
    mask = (a.w[indices] > 0.55) & (a.j[indices] == a.ids.index(a.names["LeftHand"]))
    if not mask.any():
        raise ValueError("Missing left glove vertices")
    return mask


def seed(bank, c, a, tr, orig, donors, gpu):
    n = len(c.extras["frames"])
    if n != len(RAISE_KEYS if c.name in EQUIP else LEAN_KEYS[c.name]):
        raise ValueError(c.name)

    def copy(dst, src, k):
        for key in tr:
            if key in donors[src]:
                tr[key][dst] = donors[src][key][k]

    if c.name not in LEAN_KEYS:
        for i, k in enumerate(RAISE_KEYS):
            copy(i, "TransitionRaisingSword", k)
    if c.name in LEAN_KEYS and c.name != "LeaningOut":
        end = 0 if c.name.startswith("TransitionWaiting") else 3
        copy(end, "WaitingUpright", 0)
        copy(3 - end, "LeaningOut", 1)
        px = prop_scale(a, bank)
        i = 3 - end
        for key in tr:
            if key[0] == "Crossbow":
                tr[key][i] = orig[key][i]
        m = world(a, tr, i)
        # Preserve the measured hand location in stock coordinates.
        target = grasp(a, world(a, orig, i), orig, i, px)[0]
        correct(
            a,
            tr,
            i,
            px,
            a.transforms(),
            height(bank) / px,
            m,
            "Right",
            axes(tr, i) @ (target - grasp(a, m, tr, i, px)[0]),
        )
    if c.name == "LeaningOut":
        for i, k in enumerate([1, 1, 2, 3, 2, 1]):
            copy(i, "LeaningOut", k)
    solve(gpu, bank, c, a, tr, 20)
    if c.name not in LEAN_KEYS:
        i = 0 if c.name == "TransitionEquipBow" else 4
        px = prop_scale(a, bank)
        m = world(a, tr, i)
        ref = world(a, donors["WaitingUpright"], -2 if i == 0 else 0)
        root = a.names["Hips"]
        h = a.names["LeftHand"]
        d = ((ref[h, :3, 3] - ref[root, :3, 3]) - (m[h, :3, 3] - m[root, :3, 3])) * px
        # Limit the left hand jump at the adjoining upright pose.
        if np.linalg.norm(d) > 9.7:
            d *= 1 - 9.7 / np.linalg.norm(d)
            correct(a, tr, i, px, a.transforms(), height(bank) / px, m, "Left", d)
            tr["Crossbow", "translation"][i] += d * 0.48 / px
    if c.name in LEAN_KEYS and c.name != "LeaningOut":
        smooth(a, tr, c)
    _crossbow(c.name, tr, len(c.extras["frames"]))


def raise_hand(bank, c, a, tr, gpu):
    px = prop_scale(a, bank)
    mask = glove(a)
    for k, i in enumerate(LEAN_KEYS[c.name]):
        if i in (2, 3):
            continue
        pos = PALMS.get(i, HELD)
        target = np.array(pos) / px
        if i != 1:
            m = world(a, tr, k)
            elbow = m[a.names["LeftForeArm"], :3, 3]
            rotate_towards(
                a,
                tr,
                k,
                m,
                "LeftArm",
                "LeftShoulder",
                elbow,
                np.array([5, 29, 18]) / px,
                0.93,
            )
        for j, parent, amount in [
            ("ForeArm", "Arm", 0.67),
            ("Arm", "Shoulder", 0.22),
            ("Hand", "ForeArm", 0.87),
            ("ForeArm", "Arm", 0.53),
        ]:
            m = world(a, tr, k)
            actual = a.skin(m)[mask].mean(0)
            rotate_towards(
                a, tr, k, m, "Left" + j, "Left" + parent, actual, target, amount
            )
    solve(gpu, bank, c, a, tr, 14)
    _crossbow(c.name, tr, len(c.extras["frames"]))


def finish_hand(bank, c, a, tr, orig):
    """Fit shoulder through wrist to the glove center and pale sleeve."""
    px = prop_scale(a, bank)
    mask = glove(a)
    for k, i in enumerate(LEAN_KEYS[c.name]):
        if i in (1, 2, 3):
            continue
        pos = PALMS.get(i, HELD)
        keys = [
            ("Left" + part, "rotation")
            for part in ("Shoulder", "Arm", "ForeArm", "Hand")
        ]
        q0 = Rotation.from_quat([tr[key][k] for key in keys])
        ids = [a.names[key[0]] for key in keys]
        m = world(a, tr, k)
        w = m[ids]
        scale = np.linalg.norm(w[0, :3, 0])
        base = w[:, :3, 3] * px
        palm = a.skin(m)[mask].mean(0) * px
        offsets = np.diff(np.vstack([base, palm]), axis=0)
        bones = np.linalg.solve(w[:, :3, :3] / scale, offsets[:, :, None])
        parent = (w[0, :3, :3] / scale) @ q0[0].as_matrix().T

        def loss(x, parent=parent, bones=bones, q0=q0, base=base, pos=pos):
            r = parent
            use = []
            for d, local in zip(
                bones, (q0 * Rotation.from_rotvec(x.reshape(4, 3))).as_matrix()
            ):
                r = r @ local
                use.append((r @ d).ravel())
            p = base[0] + np.cumsum(use, axis=0)
            return np.r_[
                x * np.repeat([1.6, 2, 1.5, 2], 3),
                (p[-1] - pos) * 1.5,
                (p[1] - [5, 28, 23]) * 1.2,
                (p[2] - [0, 34, 25]) * 0.4,
            ]

        opt = least_squares(loss, np.zeros(12), bounds=(-0.68, 0.68))
        if not opt.success:
            raise RuntimeError(opt.message)
        for key, q in zip(
            keys, (q0 * Rotation.from_rotvec(opt.x.reshape(4, 3))).as_quat()
        ):
            tr[key][k] = q


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    out.mkdir(exist_ok=True, parents=True)
    actor, _ = subset(src, ("TransitionRaisingSword", "WaitingUpright", "LeaningOut"))
    donors = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        second = Path(tmp) / "raised" / src.name
        gpu = Renderer()
        try:
            refit(
                src,
                first,
                only=set(LEAN_KEYS) | set(EQUIP),
                hook=lambda *args: seed(*args, donors, gpu),
            )
            refit(
                first,
                second,
                only=set(LEAN_KEYS),
                hook=lambda bank, c, a, tr, orig: raise_hand(bank, c, a, tr, gpu),
            )
        finally:
            gpu.close()
        refit(second, dst, only=set(LEAN_KEYS), hook=finish_hand)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)

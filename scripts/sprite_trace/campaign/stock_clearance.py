"""Separate intersecting glove surfaces while retaining both grasp frames on the stock."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height, reference_height
from crossbow_recovery import _world
from hand_intersections import audit, count, regions
from passenger_gear import reach_arm
from pixel_guard import _snapshot, rejected
from repair_cast import refit


def spread(axial, width):
    mid = np.clip(axial.mean(), -7 + width / 2, 7 - width / 2)
    return mid + np.array([-width / 2, width / 2]) - axial


def fit(src, dst):
    if not src.stem.startswith("Crossbowman") or dst.resolve() == src.parent.resolve():
        raise ValueError("Use a crossbowman bank and separate output directory")
    dst.mkdir(exist_ok=True, parents=True)
    _, spans, _, _, props, *_ = _snapshot(src, src.stem)
    visible, gaps, *_ = props["Crossbow"]

    def hook(bank, c, a, tr, orig):
        if ("Crossbow", "scale") not in tr:
            return
        size = reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
        px = height(bank) / size
        bind = a.transforms()
        if not hasattr(a, "_hand_regions"):
            a._hand_regions = regions(a)
        for i in range(len(c.extras["frames"])):
            j = spans[c.name].start + i
            if not visible[j] or max(gaps[j]) > 2:
                continue
            w = _world(a, tr, i)
            if not count(a, w, px, a._hand_regions):
                continue
            z = Rotation.from_quat(tr["Crossbow", "rotation"][i]).as_matrix()[:, 2]
            origin = tr["Crossbow", "translation"][i]
            sides = ["Right", "Left"]
            axial = np.array(
                [(w[a.names[s + "Grasp"], :3, 3] - origin) @ z * px for s in sides]
            )
            # Always restart from the input orientations. Retain the smallest
            # correction with no surface crossings and no detached hand.
            saved = {key: t[i].copy() for key, t in tr.items()}
            for width in (5.2, 6.5, 7.5, 8.5):
                if axial[1] - axial[0] >= width:
                    continue
                shift = spread(axial, width)
                for side, offset in zip(sides, shift):
                    h = a.names[side + "Hand"]
                    f = a.names[side + "ForeArm"]
                    goal = w[h, :3, 3] + z * offset / px
                    now = w
                    for _ in range(2):
                        reach_arm(
                            a,
                            tr,
                            i,
                            now,
                            bind,
                            size,
                            side,
                            goal + unit(goal - now[f, :3, 3]) * 0.032 * size,
                        )
                        now = _world(a, tr, i)
                    tr[side + "Hand", "rotation"][i] = Rotation.from_matrix(
                        np.linalg.solve(now[f, :3, :3], w[h, :3, :3])
                    ).as_quat()
                after = _world(a, tr, i)
                errors = [
                    np.linalg.norm(
                        (after[a.names[s + "Grasp"], :3, 3] - origin) * px - z * p
                    )
                    for s, p in zip(sides, axial + shift)
                ]
                if max(errors) <= 1.5 and not count(a, after, px, a._hand_regions):
                    break
                for key, val in saved.items():
                    tr[key][i] = val

    refit(src, dst / src.name, hook=hook)
    return rejected(src.stem, src, dst / src.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    print(fit(a.src, a.out))
    print(audit(a.out / a.src.name))

"""Preserve sustained archer grips on the curved bow between native samples."""

import numpy as np
from scipy.spatial import cKDTree

from archer_contacts import offset
from stock_swing import grip

# Sample both curved limbs to recover the grip distance along the bow.
coords = np.arange(-20.5, 20.501, 0.05)
tree = cKDTree([offset(d) for d in coords])


def local(w, names, px):
    def palm(side):
        wr = w[:, names[side + "Hand"], :3, 3]
        arm = wr - w[:, names[side + "ForeArm"], :3, 3]
        return wr + 0.05 * arm / np.linalg.norm(arm, axis=1, keepdims=True)

    u = np.stack([palm("Right"), palm("Left")], axis=1)
    bow = w[:, names["Bow"]]
    return ((u - bow[:, None, :3, 3]) * px) @ bow[:, :3, :3]


def distances(points, bow):
    gap, idx = tree.query(points)
    gap[np.linalg.norm(bow[:, :3, 1], axis=1) < 0.999] = np.inf
    return gap, idx


def check_grip(w, names, px, idx, samples):
    gap, _ = distances(local(w, names, px), w[:, names["Bow"]])
    for k, (l, r) in enumerate(zip(idx[:-1] * samples, idx[1:] * samples)):
        hold = (gap[l] <= 2) & (gap[r] <= 2)
        for hand in np.flatnonzero(hold):
            yield k, int(hand), float(gap[l : r + 1, hand].max())


def close_grip(a, c, tr, w, px, steps):
    out = set()
    if ("Bow", "scale") not in tr:
        return out
    bow = w[:, a.names["Bow"]]
    points = local(w, a.names, px)
    gap, idx = distances(points, bow)
    for k in range(len(c.extras["frames"])):
        l, r = k * steps, (k + 1) * steps
        hold = (gap[l] <= 2) & (gap[r] <= 2)
        if not hold.any() or gap[l : r + 1, hold].max() < 2.01:
            continue
        out.add(k)
        d0, d1 = coords[idx[[l, r]]]
        e0 = points[l] - np.stack([offset(d) for d in d0])
        e1 = points[r] - np.stack([offset(d) for d in d1])
        goals = []
        for i in range(l + 1, r):
            t = (i - l) / steps
            d = d0 + (d1 - d0) * t
            target = np.stack([offset(x) for x in d]) + e0 + (e1 - e0) * t
            palms = points[i].copy()
            palms[hold] = target[hold]
            # Share the displacement between the bow and arms only when
            # both hands carry the bow. Keep the two endpoint keys untouched.
            if hold.all():
                shift = np.mean(points[i] - palms, axis=0) * 0.76
                tr["Bow", "translation"][i] += shift @ bow[i, :3, :3].T / px
                palms += shift
            desired = palms @ bow[i, :3, :3].T + bow[i, :3, 3] * px
            grip(a, tr, i, px, palms=desired, weapon="Bow", wrist_extension=0.05)
            goals.append(desired)
        # A different elbow solution on adjacent samples can twist the arm
        # even with both palms exactly on target. Smooth the interior rotations
        # and project the hands back onto their grip after each iteration.
        for _ in range(13):
            high = 0.0
            for (j, kind), v in tr.items():
                if kind == "rotation" and j.endswith(("Arm", "Shoulder", "Hand")):
                    q = v[l : r + 1]
                    high = max(
                        high,
                        np.rad2deg(
                            2 * np.arccos(np.clip(abs((q[:-1] * q[1:]).sum(1)), 0, 1))
                        ).max(),
                    )
            if high < 16:
                break
            for (j, kind), v in tr.items():
                if kind == "rotation" and j.endswith(("Arm", "Shoulder", "Hand")):
                    q = v[l : r + 1]
                    pair = np.where(
                        (q[:-1] * q[1:]).sum(1, keepdims=True) < 0, -1.0, 1.0
                    )
                    new = q[1:-1] * 0.36 + 0.32 * (
                        q[:-2] * pair[:-1] + q[2:] * pair[1:]
                    )
                    q[1:-1] = new / np.linalg.norm(new, axis=1, keepdims=True)
            for i, desired in enumerate(goals, l + 1):
                grip(a, tr, i, px, palms=desired, weapon="Bow", wrist_extension=0.05)
    return out

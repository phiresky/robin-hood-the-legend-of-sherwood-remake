"""Audit fitted hand contacts and arm strain at shared timestamps and midpoints."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from arm_twist_skin import ArmEdges
from carryfit import subset
from guard_restore_ik import norm, unit
from halberd import prop_scale
from john_restore_playback import read
from stock_playback import world_matrices


def evaluate(actor, c, t):
    times, tr, inter = read(actor, c)
    ids = np.clip(np.searchsorted(times, t, side="right") - 1, 0, len(times) - 2)
    u = ((t - times[ids]) / (times[ids + 1] - times[ids]))[:, None]
    sampled = {}
    for k, v in tr.items():
        if inter[k] == "STEP":
            sampled[k] = v[np.where(u[:, 0] == 1, ids + 1, ids)]
        elif inter[k] != "LINEAR":
            raise ValueError(inter[k])
        elif k[1] == "rotation":
            src = Rotation.from_quat(v[ids])
            angle = (src.inv() * Rotation.from_quat(v[ids + 1])).as_rotvec()
            sampled[k] = (src * Rotation.from_rotvec(u * angle)).as_quat()
        else:
            sampled[k] = v[ids] + u * (v[ids + 1] - v[ids])
    return world_matrices(actor, sampled)


def audit(path, after):
    a, d = subset(path, ())
    b, e = subset(after, ())
    if not all(
        d[field] == e[field] for field in ("nodes", "meshes", "skins", "materials")
    ):
        raise ValueError("Body changed")
    edges = {side: ArmEdges(a, side, limit=4096) for side in ("Right", "Left")}
    px = prop_scale(
        a,
        path.stem + "03"
        if path.stem
        in ["Guard A", "Guard B", "Soldier A", "Soldier B", "Archer", "Crossbowman"]
        else path.stem,
    )
    scores = []
    peak = np.zeros(4)
    for ca, cb in zip(d["animations"], e["animations"], strict=True):
        if ca["name"] != cb["name"] or ca["extras"] != cb["extras"]:
            raise ValueError("Timing changed")
        if ca == cb:
            continue
        source = a.get(ca["samplers"][0]["input"]).ravel()
        times = b.get(cb["samplers"][0]["input"]).ravel().astype(float)
        if not np.isin(source, times).all():
            raise ValueError("Dropped an animation key")
        t = np.r_[times, (times[1:] + times[:-1]) * 0.5]
        before = evaluate(a, ca, t)
        fitted = evaluate(b, cb, t)
        for side, surface in edges.items():
            if not len(surface.edges):
                continue
            hand = [a.names[side + "Hand"]]
            if side + "Grip" in a.names:
                hand.append(a.names[side + "Grip"])
            fore = a.names[side + "ForeArm"]
            trans = (
                norm(
                    before[:, [fore, *hand]][:, :, :3, 3]
                    - fitted[:, [fore, *hand]][:, :, :3, 3]
                )
                * px
            )
            src = unit(before[:, hand, :3, :3].reshape(-1, 3, 3).transpose(0, 2, 1))
            dst = unit(fitted[:, hand, :3, :3].reshape(-1, 3, 3).transpose(0, 2, 1))
            turn = np.degrees(
                Rotation.from_matrix(src @ dst.transpose(0, 2, 1))
                .magnitude()
                .reshape(len(t), -1)
            )
            peak = np.maximum(
                peak,
                [
                    trans[: len(times)].max(),
                    turn[: len(times)].max(),
                    trans.max(),
                    turn.max(),
                ],
            )
            energy = []
            for w in [before, fitted]:
                edge = surface.edge_vectors(w)
                scale = np.linalg.norm(edge, axis=1)
                energy.append(np.mean((scale - 1) ** 2, axis=1))
            p, q = energy
            scores.append(
                (
                    ca["name"],
                    side,
                    float(p.sum()),
                    float(q.sum()),
                    len(p),
                    float(np.max(p)),
                    float(np.max(q)),
                )
            )
    z = np.array([v[2:] for v in scores]).sum(0)
    if scores:
        print(
            path.stem,
            len(scores) // 2,
            "max offset/angle keys + mids",
            peak,
            "arm edge RMS",
            np.sqrt(z[:2] / z[2]),
            flush=True,
        )
        if np.any(peak > [0.001, 0.005, 0.05, 0.2]):
            raise ValueError("Hand contact changed")
        for reverse in [False, True]:
            print(
                sorted(scores, key=lambda x: (x[3] - x[2]) / x[4], reverse=reverse)[:3],
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("after", type=Path)
    audit(**vars(parser.parse_args()))

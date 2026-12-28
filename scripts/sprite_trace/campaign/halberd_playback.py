"""Keep closed hands on guard polearms and greatswords between native poses in GLB viewers.

The native bank remains the sprite source. This separate export fits the pole
translation and six arm rotations at intermediate times. Every source sample
is copied back verbatim and verified after decoding the playback GLB.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from carryfit import subset
from halberd_hands import SIDES, frame, prop_scale
from repair_cast import save, tracks_for
from stock_playback import (
    check_bottle,
    checked_samples,
    follow_bottle,
    sample_tracks,
    world_matrices,
    write_samples,
)


def weapon(a):
    if "Staff" in a.names:
        return "Staff"
    return "Pole" if "Pole" in a.names else "Sword"


def scale_bank(src):
    return src.stem if src.stem == "RobinHood" else src.stem.rstrip("0") + "00"


def collect(a, px, steps, tol):
    prop = weapon(a)
    by_clip = {}
    groups = []
    for c in a.a.animations:
        # During archery the fingers close on the bow while the staff stays packed.
        if prop == "Staff" and "Bow" in c.name:
            continue
        tr = tracks_for(a, c)
        if not any((s + "Curl1", "rotation") in tr for s in SIDES):
            continue
        dense = sample_tracks(a, c, tr, steps)
        w = world_matrices(a, dense)
        o = w[:, a.names[prop], :3, 3]
        d = Rotation.from_quat(dense[prop, "rotation"]).as_matrix()[:, :, 1]
        g = w[:, [a.names[s + "Grasp"] for s in SIDES]][:, :, :3, 3]
        gap = np.linalg.norm(np.cross(g - o[:, None], d[:, None]), axis=2) * px
        enabled = np.stack(
            [
                (
                    Rotation.from_quat(tr[s + "Curl1", "rotation"]).magnitude() > 0.5
                    if (s + "Curl1", "rotation") in tr
                    else np.zeros(len(c.extras["frames"]) + 1, bool)
                )
                for s in SIDES
            ],
            1,
        )
        # A closed left fist holds the arrow through the extraction.
        if prop == "Sword" and c.name.startswith("ExtractingArrow"):
            enabled[5:9, 1] = False
        selected = {}
        for k, both in enumerate(enabled[:-1] & enabled[1:]):
            if not both.any():
                continue
            chunk = slice(k * steps, (k + 1) * steps + 1)
            if np.max(gap[chunk][:, both]) <= tol:
                continue
            selected[k] = len(groups)
            groups.append((w[chunk], both))
        if (
            selected
            or ("Ale bottle", "translation") in dense
            or pull_distances(a, c, tr, px) is not None
        ):
            by_clip[c.name] = (dense, selected)
    return by_clip, groups


def smooth(a, px, groups):
    prop = weapon(a)
    torch.set_num_threads(1)
    w, held = map(np.stack, zip(*groups))
    n, m = w.shape[:2]
    bind = a.transforms()

    def tensor(x):
        return torch.as_tensor(x, dtype=torch.float64)

    def xyz(name):
        return w[:, :, a.names[name], :3, 3] * px

    def basis(name):
        R = w[:, :, a.names[name], :3, :3]
        return R / np.linalg.norm(R, axis=-2, keepdims=True)

    origin = xyz(prop)
    axis = basis(prop)[..., 1]
    limbs = []
    for j, s in enumerate(SIDES):
        mask = np.flatnonzero(held[:, j])
        root = xyz(s + "Arm")
        bones = np.stack([xyz(s + k) for k in ("Arm", "ForeArm", "Hand", "Grasp")], 2)
        R = np.stack([basis(s + k) for k in ("Arm", "ForeArm", "Hand")], 2)
        offsets = R.swapaxes(-1, -2) @ np.diff(bones, axis=2)[..., None]
        local = R.copy()
        local[:, :, 1:] = R[:, :, :-1].swapaxes(-1, -2) @ R[:, :, 1:]
        width = np.linalg.solve(bind[a.names[s + "Hand"], :3, :3], frame(s)[:, 2])
        along = ((bones[:, :, 3] - origin) * axis).sum(-1)
        t = np.linspace(0, 1, m)
        slide = along[:, :1] * (1 - t) + along[:, -1:] * t
        goal = origin + axis * slide[..., None]
        limbs.append(
            (
                mask,
                tensor(local[mask]),
                tensor(offsets[mask]),
                tensor((goal - root)[mask]),
                tensor(width / np.linalg.norm(width)),
            )
        )
    dirs = tensor(axis)

    def sq(x):
        return x.square().sum()

    # Use one translation for the pole and local rotations for both arms.
    # Fixed endpoint corrections prevent drift at native keys. Penalize
    # acceleration as well as displacement to avoid abrupt grip changes.
    def loss(x, contact):
        delta = torch.tensor(x.reshape(n, m - 2, 21), requires_grad=True)
        q = torch.nn.functional.pad(delta, (0, 0, 1, 1))
        shift = q[:, :, :3] * 6
        rot = q[:, :, 3:].reshape(n, m, 2, 3, 3)
        b, c, d = rot.unbind(-1)
        z = b * 0
        K = torch.stack([z, -d, c, d, z, -b, -c, b, z], -1).view(n, m, 2, 3, 3, 3)
        T = torch.eye(3) + 2 * (K + K @ K) / (1 + rot.square().sum(-1)[..., None, None])
        cost = (
            0.08 * sq(shift)
            + sq(rot)
            + 70 * sq(torch.diff(q, dim=1))
            + 620 * sq(torch.diff(q, n=2, dim=1))
        )
        for j, (mask, local, offsets, goal, width) in enumerate(limbs):
            u, e, h = (local @ T[mask, :, j]).unbind(2)
            e = u @ e
            h = e @ h
            endpoint = (torch.stack([u, e, h], 2) @ offsets).sum(2).squeeze(-1)
            diff = endpoint - goal - shift[mask]
            slide = (diff * dirs[mask]).sum(-1, keepdim=True)
            cost += (
                contact * sq(diff - slide * dirs[mask])
                + (contact if prop in ("Sword", "Staff") else 1.25) * sq(slide)
                + (7 + 2 * contact if prop == "Staff" else 7)
                * sq(h @ width - dirs[mask])
            )
        cost.backward()
        return cost.item(), delta.grad.numpy().ravel()

    x = np.zeros(n * (m - 2) * 21)
    stages = (4.0, 80.0, 270.0)
    if prop == "Staff":
        stages += (1800.0, 6000.0)
    for contact in stages:
        res = minimize(
            loss,
            x,
            args=(contact,),
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": 190},
        )
        if res.status not in (0, 1) or not np.isfinite(res.fun):
            raise ValueError(res.message)
        x = res.x
        print(n, res.nit, res.fun, flush=True)
    q = x.reshape(n, m - 2, 21)
    return q[:, :, :3] * 6 / px, q[:, :, 3:].reshape(n, m - 2, 2, 3, 3)


def release(a, dense, steps):
    """Clear the sliding right hand as the left lets go of the halberd."""
    span = slice(2 * steps, 3 * steps + 1)
    tr = {k: v[span] for k, v in dense.items()}
    w = world_matrices(a, tr)
    parent = Rotation.from_matrix(w[1:-1, a.names["LeftShoulder"], :3, :3])
    t = np.arange(1, steps) / steps
    # Zero velocity at each end of the outward arc.
    angle = 21 * np.sin(np.pi * t) ** 2
    delta = Rotation.from_euler("y", angle[:, None], degrees=True)
    seq = tr["LeftArm", "rotation"][1:-1]
    seq[:] = (parent.inv() * delta * parent * Rotation.from_quat(seq)).as_quat()


def reach_under(a, dense, steps):
    """Route the empty hand below the spear hand as it starts to reach."""
    span = slice(1, steps)
    w = world_matrices(a, {k: v[span] for k, v in dense.items()})
    parent = Rotation.from_matrix(w[:, a.names["RightShoulder"], :3, :3])
    t = np.arange(1, steps) / steps
    arc = np.sin(np.pi * t) ** 2
    delta = Rotation.from_rotvec(np.radians([20, 20, 20])[None, :] * arc[:, None])
    arm = dense["RightArm", "rotation"][span]
    arm[:] = (parent.inv() * delta * parent * Rotation.from_quat(arm)).as_quat()


def bottle_hand(src):
    return "LeftGrasp" if src.stem.startswith("Guard A") else "RightGrasp"


def arrow_gap(tr, palm, span):
    axis = Rotation.from_quat(tr["ExtractionArrow", "rotation"][span]).as_matrix()[
        :, :, 1
    ]
    delta = tr["ExtractionArrow", "translation"][span] - palm[span]
    dist = (axis * delta).sum(1)
    length = tr["ExtractionArrow", "scale"][span, 1] * 0.54
    error = np.linalg.norm(delta - axis * np.clip(dist, 0, length)[:, None], axis=1)
    return error, dist, axis


def pull_distances(a, c, tr, px):
    if weapon(a) == "Staff":
        return None
    if weapon(a) == "Sword" and c.name.startswith("ExtractingArrow"):
        palm = world_matrices(a, tr)[:, a.names["LeftGrasp"], :3, 3]
        error, dist, _ = arrow_gap(tr, palm, slice(5, 9))
        if error.max() * px >= 0.05:
            raise ValueError(f"{c.name}: missed arrow at a native pose")
        return dist
    if (
        c.name != "ExtractingArrowSword"
        or ("ExtractionArrow", "translation") not in tr
        or len(c.extras["frames"]) != 8
    ):
        return None
    palm = world_matrices(a, tr)[:, a.names["LeftGrasp"], :3, 3]
    error, dist, _ = arrow_gap(tr, palm, slice(3, 6))
    # Older banks use a wrist target instead of a grasp-center track.
    if error.max() * px < 0.01 and np.allclose(dist[1:] * px, 8, atol=0.01):
        return dist
    return None


def follow_arrow(a, dense, steps, dist, *, start=3):
    stop = start + len(dist) - 1
    span = slice(start * steps, stop * steps + 1)
    palm = world_matrices(a, dense)[:, a.names["LeftGrasp"], :3, 3]
    _, _, axis = arrow_gap(dense, palm, span)
    along = np.interp(
        np.arange((stop - start) * steps + 1), np.arange(len(dist)) * steps, dist
    )
    dense["ExtractionArrow", "translation"][span] = palm[span] + axis * along[:, None]


# Native interval and shoulder-space arc in degrees. The free arm must
# clear the holding hand on release and on the approach to a catch.
ARCS = {
    "StrikingStraightStrongSword": (0, [-32, 0, 0]),
    "TransitionWaitingSwordParryingSword": (0, [-1.5, 0, 0]),
    "StandingUpSword": (6, [-8, 0, 0]),
    "TransitionClimbingLadderUpWaitingUprightAlerted": (5, [0, 0, 26]),
}


def arc(dense, name, steps):
    k, rot = ARCS[name]
    seq = dense["LeftArm", "rotation"][k * steps + 1 : (k + 1) * steps]
    angle = np.sin(np.arange(1, steps) * np.pi / steps)
    if name.startswith("TransitionClimbing"):
        angle *= np.arange(1, steps) / steps
    turn = Rotation.from_rotvec(angle[:, None] * np.radians(rot))
    seq[:] = (turn * Rotation.from_quat(seq)).as_quat()


def export(src, dst, steps, *, correct=None):
    a, d = subset(src, ("",))
    if "playbackSubdivisions" in (a.a.asset.extras or {}) or any(
        s + "Curl1" not in a.names for s in SIDES
    ):
        raise ValueError("Expected a native finger rig")
    px = prop_scale(a, scale_bank(src))
    binary = bytearray(a.data)
    prop = weapon(a)
    tolerance = {"Staff": 0.001, "Sword": 0.22, "Pole": 0.34}
    clips, groups = collect(a, px, steps, tolerance[prop])
    if groups:
        shift, turn = smooth(a, px, groups)
    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        if c.name not in clips:
            continue
        dense, selected = clips[c.name]
        n = len(c.extras["frames"])
        knots = set(selected)
        if prop == "Sword" and c.name in ARCS:
            knots.add(ARCS[c.name][0])
        pull = pull_distances(a, c, tracks_for(a, c), px)
        if pull is not None:
            knots.update((5, 6, 7) if prop == "Sword" else (3, 4))
        if ("Ale bottle", "translation") in dense:
            knots.update(range(n))
        idx = np.array(
            [i for i in range(n * steps + 1) if i % steps == 0 or i // steps in knots]
        )
        for k, r in selected.items():
            span = slice(k * steps + 1, (k + 1) * steps)
            dense[prop, "translation"][span] += shift[r]
            for j, side in enumerate(SIDES):
                for b, bone in enumerate(("Arm", "ForeArm", "Hand")):
                    ar = dense[side + bone, "rotation"]
                    delta = Rotation.from_quat(
                        np.column_stack([turn[r, :, j, b], np.ones(steps - 1)])
                    )
                    ar[span] = (Rotation.from_quat(ar[span]) * delta).as_quat()
        if (
            src.stem.startswith("Guard A")
            and c.name == "TransitionWaitingAlertedWaitingUpright"
        ):
            if 2 not in selected:
                raise ValueError("Missing halberd release interval")
            release(a, dense, steps)
        if ("Ale bottle", "translation") in dense:
            if src.stem.startswith("Guard B"):
                reach_under(a, dense, steps)
            follow_bottle(a, dense, bottle_hand(src))
        if pull is not None:
            follow_arrow(a, dense, steps, pull, start=5 if prop == "Sword" else 3)
        if prop == "Sword" and c.name in ARCS:
            arc(dense, c.name, steps)
        if correct is not None:
            correct(a, c, dense, steps, px)
        write_samples(a, d, binary, c, doc, dense, idx, steps)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(dst, d, binary)


def check(src, dst, samples=8):
    a, _ = subset(src, ("",))
    b, _ = subset(dst, ("",))
    px = prop_scale(a, scale_bank(src))
    prop = weapon(a)
    report = []
    for c, orig, idx, tr, w in checked_samples(a, b, px, samples):
        if prop == "Staff" and "Bow" in c.name:
            continue
        if pull_distances(a, c, orig, px) is not None:
            start, stop = (5, 8) if prop == "Sword" else (3, 5)
            span = slice(idx[start] * samples, idx[stop] * samples + 1)
            error, _, _ = arrow_gap(tr, w[:, b.names["LeftGrasp"], :3, 3], span)
            if error.max() * px > 0.3:
                raise ValueError("Arrow slid out of the left hand")
        if c.name == "DrinkingAle" and "Ale bottle" in b.names:
            check_bottle(b, c, idx, tr, w, samples, px, bottle_hand(src))
        if not any((s + "Curl1", "rotation") in orig for s in SIDES):
            continue
        o = w[:, b.names[prop], :3, 3]
        d = Rotation.from_quat(tr[prop, "rotation"]).as_matrix()[:, :, 1]
        for s in SIDES:
            if (s + "Curl1", "rotation") not in orig:
                continue
            held = Rotation.from_quat(orig[s + "Curl1", "rotation"]).magnitude() > 0.5
            if prop == "Sword" and s == "Left" and c.name.startswith("ExtractingArrow"):
                held[5:9] = False
            delta = (w[:, b.names[s + "Grasp"], :3, 3] - o) * px
            gap = np.linalg.norm(np.cross(delta, d), axis=1)
            axial = (delta * d).sum(1)
            for k in np.flatnonzero(held[1:] & held[:-1]):
                span = slice(idx[k] * samples, idx[k + 1] * samples + 1)
                report.append(
                    (
                        float(gap[span].max()),
                        c.name,
                        int(k),
                        s,
                        float(axial[span].min()),
                        float(axial[span].max()),
                    )
                )
    return report


def run(src, dst, steps):
    if (
        src.resolve() == dst.resolve()
        or steps < 2
        or src.stem
        not in (
            "Guard A00",
            "Guard A",
            "Guard B00",
            "Guard B",
            "Soldier B00",
            "Soldier B",
        )
    ):
        raise ValueError(
            "Use a native guard or greatsword rig, separate output file and at least two subdivisions"
        )
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as temp:
        path = Path(temp) / dst.name
        export(src, path, steps)
        report = check(src, path)
        lower, upper = (-24, 23.5) if src.stem.startswith("Guard B") else (-33, 16)
        if src.stem.startswith("Soldier B"):
            lower, upper = -4, 4
        if (
            not report
            or max(report)[0] > 1
            or min(r[-2] for r in report) < lower
            or max(r[-1] for r in report) > upper
        ):
            raise ValueError(
                f"Unstable hand contact: {sorted(report,reverse=True)[:3]}"
            )
        print(f"{len(report)} grips, maximum sampled gap {max(report)[0]:.3f}px")
        path.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--steps", type=int, default=24)
    args = p.parse_args()
    run(args.src, args.out, args.steps)

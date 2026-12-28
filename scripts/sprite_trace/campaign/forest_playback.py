"""Separate Robin's gloves at native keys and maintain the staff grip between keys."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

import forest_archery
import forest_carry
import forest_equip
import forest_load
import forest_pull
from archer_clearance import axes, detour
from armfit import align
from carryfit import subset
from forest_sling import follow
from forest_staff import ACTIONS, hold
from halberd_hands import SIDES, frame, prop_scale
from halberd_playback import check, export
from hand_intersections import HandSurfaces, audit
from pixel_guard import rejected
from repair_cast import refit, save, tracks_for
from stock_playback import sample_tracks, world_matrices, write_samples


def separation(w, h, px, dirs):
    """Signed gap between the projected glove extents on each candidate axis."""
    m = (w[h.nodes] @ h.inv)[:, :3]
    x = h.weights @ m.transpose(0, 2, 1).reshape(-1, 3) * px
    left, right = [x[i] for i in h.vertices]
    return (left @ dirs).min(0) - (right @ dirs).max(0)


def resolve(b, c, a, tr, orig):
    h = HandSurfaces(a)
    px = prop_scale(a, b)
    for _ in range(8):
        w = world_matrices(a, tr)[:-1]
        hits = list(h.intersections(w, px))
        if not hits:
            return
        for k, _ in hits:
            gap = separation(w[k], h, px, axes)
            d = axes[:, gap.argmax()] * (0.42 - gap.max())
            for s, f in (("Left", 0.5), ("Right", -0.5)):
                w[k, a.names[s + "Hand"], :3, 3] += f * d / px
        hold(a, tr, w, px, SIDES[::-1])
    if list(h.intersections(world_matrices(a, tr)[:-1], px)):
        raise ValueError(f"{c.name} still has glove intersections")


def separate(src, dst, reference):
    names = {name for _, name, _ in audit(src)}
    if names & ACTIONS:
        raise ValueError("Check staff grips before separating free hands")
    refit(src, dst, only=names, hook=resolve)
    bad = rejected(src.stem, reference, dst)
    if bad:
        raise ValueError(bad)


def project(a, c, tr, steps, px):
    """Correct residual translation and angular errors after smoothing the arms."""
    follow(tr, c.name, steps, px)
    w = world_matrices(a, tr)[:-1]
    staff = w[:, a.names["Staff"]]
    axis = staff[:, :3, 1].copy()
    axis /= np.linalg.norm(axis, axis=1, keepdims=True)
    origin = staff[:, :3, 3]
    bind = a.transforms()
    for side in SIDES:
        if (side + "Curl1", "rotation") not in tr:
            continue
        closed = (
            Rotation.from_quat(tr[side + "Curl1", "rotation"][::steps]).magnitude()
            > 0.3
        )
        mask = np.repeat(closed[:-1] & closed[1:], steps)
        mask[::steps] = False
        if not mask.any():
            continue
        h = a.names[side + "Hand"]
        grasp = w[:, a.names[side + "Grasp"], :3, 3]
        delta = grasp - origin
        target = axis * (delta * axis).sum(1, keepdims=True) - delta
        v = w[:, h, :3, :3] @ np.linalg.solve(bind[h, :3, :3], frame(side)[:, 2])
        for k in np.flatnonzero(mask):
            q = align(v[k], axis[k])
            w[k, h, :3, :3] = q @ w[k, h, :3, :3]
            w[k, h, :3, 3] = grasp[k] + target[k] - q @ (grasp[k] - w[k, h, :3, 3])
        orig = {key: val.copy() for key, val in tr.items()}
        hold(a, tr, w, px, [side])
        for key in tr:
            tr[key][:-1][~mask] = orig[key][:-1][~mask]

    if c.name == "TransitionJumpingLongSwordWaitingSword":
        # Swing the empty left glove outside the right wrist during landing.
        for k, rot in enumerate([[-3.683, -1.304, -3.176], [13.173, 5.95, 7.165]]):
            s = slice(k * steps + 1, (k + 1) * steps)
            t = np.sin(np.arange(1, steps) * np.pi / steps)
            delta = Rotation.from_rotvec(t[:, None] * np.radians(rot))
            seq = tr["LeftArm", "rotation"][s]
            seq[:] = (delta * Rotation.from_quat(seq)).as_quat()


def redirect(a, h, c, tr, steps, px):
    """Route the hands around each other between two fixed endpoint poses."""
    w = world_matrices(a, tr)
    hits = list(h.intersections(w, px))
    knots = {k // steps for k, n in hits}
    if not hits:
        return knots
    if any(k % steps == 0 for k, _ in hits):
        raise ValueError(f"Native glove collision in {c.name}")
    dirs = axes[:, ::4]
    target = w[:-1].copy()
    for k in sorted(knots):
        start = k * steps
        candidates = []
        for i in range(start + 1, start + steps):
            gap = separation(w[i], h, px, dirs)
            candidates.append(dirs.T * np.maximum(0.48 - gap, 0)[:, None])
        shifts = detour(candidates)
        for side, sign in [("Right", -0.5), ("Left", 0.5)]:
            target[start + 1 : start + steps, a.names[side + "Hand"], :3, 3] += (
                shifts * sign / px
            )
    hold(a, tr, target, px, ["Left", "Right"])
    return knots


def route(src, dst, carry=None):
    a, d = subset(src, ("",))
    h = HandSurfaces(a)
    binary = bytearray(a.data)
    px = prop_scale(a, src.stem)
    steps = 16
    subdivisions = 48
    loads = (
        forest_load.playback(a, subdivisions, px) if "Quiver mount" in a.names else {}
    )
    if loads:
        loads.update(carry[1] if carry else forest_equip.playback(a, subdivisions, px))
    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        if c.name in ACTIONS:
            continue
        if (
            c.name in (forest_archery.ACTIONS | set(loads))
            and len(c.extras["frames"]) > 1
        ):
            tr = tracks_for(a, c)
            if ("LeftCurl1", "rotation") in tr:
                dense = (
                    loads[c.name]
                    if c.name in loads
                    else forest_archery.dense(a, c, tr, subdivisions, px)
                )
                if carry and c.name not in carry[1]:
                    forest_carry.staff_curve(carry[0], c.name, dense)
                keys = np.arange((len(c.extras["frames"]) - 1) * subdivisions + 1)
                keys = np.append(keys, len(c.extras["frames"]) * subdivisions)
                write_samples(a, d, binary, c, doc, dense, keys, subdivisions)
                if c.name == forest_pull.ACTION:
                    forest_pull.visibility(a, doc)
                continue
        dense = sample_tracks(a, c, tracks_for(a, c), steps)
        knots = redirect(a, h, c, dense, steps, px)
        if not knots:
            continue
        keys = np.array(
            [
                i
                for i in range(len(c.extras["frames"]) * steps + 1)
                if i % steps == 0 or i // steps in knots
            ]
        )
        write_samples(a, d, binary, c, doc, dense, keys, steps)
    save(dst, d, binary)


def run(src, native, smooth, reference, clear_staff=False, extract=False):
    if (
        src.name != "RobinHood.glb"
        or len({p.resolve() for p in (src, native, smooth, reference)}) != 4
    ):
        raise ValueError("Provide separate input, native, smooth and reference paths")
    native.parent.mkdir(parents=True, exist_ok=True)
    smooth.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=smooth.parent) as tmp:
        tmp = Path(tmp)
        stage = tmp / "native" / src.name
        dense = tmp / "staff" / src.name
        final = tmp / "smooth" / src.name
        carry = None
        if clear_staff or extract:
            fitted = tmp / "carry" / src.name
            carry = forest_carry.fit(src, fitted, extract)
            src = fitted
        separate(src, stage, reference)
        export(stage, dense, 32, correct=project)
        route(dense, final, carry)
        report = check(stage, final)
        if (
            not report
            or max(report)[0] > 0.1
            or any(lo < -35 or hi > 35 for _, _, _, _, lo, hi in report)
        ):
            raise ValueError(f"Staff grip error: {max(report,default=None)}")
        print(len(report), "sustained grips, worst", max(report))
        stage.replace(native)
        final.replace(smooth)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("src", "native", "smooth", "reference"):
        p.add_argument(key, type=Path)
    p.add_argument("--clear-staff", action="store_true")
    p.add_argument(
        "--extract",
        action="store_true",
        help="Include staff clearance and arrow extraction",
    )
    run(**vars(p.parse_args()))

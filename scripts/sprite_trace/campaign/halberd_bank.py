"""Fit Guard A's shared poses and weapon. Run uniform_review.py with --halberd afterwards."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from arm_swivel import smooth
from armfit import unit
from carryfit import subset
from guard_bank import solve
from guard_parry import rotate_towards, tighten
from guard_turn import grip, lean
from halberd import replace_pole
from halberd_trace import trace
from pixel_guard import HALBERD_SWING, _snapshot, rejected, spear_trace
from precision_feet import world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions
from spatial_splat import Renderer

BANK = "Guard A00"
SIDES = ("Right", "Left")


def body(src, dest):
    a, _ = subset(src, ("",))
    actions = {
        c.name
        for c in a.a.animations
        if c.name not in ("Special", "WaitingUpright", "WaitingHidden")
        and not c.name.startswith(("BeingCarried", "BeingDropped", "BeingLifted"))
    }
    gpu = Renderer()
    try:

        def fit(bank, c, a, tr, orig):
            solve(gpu, bank, c, a, tr, 3)

        refit(src, dest, only=actions, hook=fit)
    finally:
        gpu.close()


def strike(gpu, c, a, tr, dimensions):
    # Both hands follow the shaft through the turn. The left palm slides
    # towards the collar as the guard leans forward at the third key.
    px = dimensions[2]
    offsets = (13, 12, 16, 14, 14, 11, 13)
    if len(c.extras["frames"]) != len(offsets):
        raise ValueError(c.name)
    for k, offset in enumerate(offsets):
        grip(a, tr, k, dimensions, -7, offset)
        tighten(a, tr, k, px)
    solve(gpu, BANK, c, a, tr, 10)
    lean(a, tr, Rotation.from_euler("yx", [45, 21], degrees=True))
    grip(a, tr, 2, dimensions, -4, 15)
    for _ in range(3):
        tighten(a, tr, 2, px)
    solve(gpu, BANK, c, a, tr, 16)
    for k in range(7):
        for _ in range(10):
            tighten(a, tr, k, px)
    # Keys 3 and 4 hold the same pose.
    for key in tr:
        tr[key][3] = tr[key][4]
    smooth(a, tr, c)
    # At full extension the elbow can be straight while the palm is still
    # short of its target. Bring the shoulder around without moving the haft.
    for k in range(7):
        axis = Rotation.from_quat(tr["Pole", "rotation"][k]).as_matrix()[:, 1]
        pos = tr["Pole", "translation"][k]
        for side in SIDES:
            for _ in range(4):
                m = world(a, tr, k)
                wrist = m[a.names[side + "Hand"], :3, 3]
                fore = m[a.names[side + "ForeArm"], :3, 3]
                palm = wrist + unit(wrist - fore) * 1.8 / px
                target = pos + axis * ((palm - pos) @ axis)
                if np.linalg.norm(target - palm) * px < 1.2:
                    break
                rotate_towards(
                    a, tr, k, m, side + "Shoulder", "Spine", palm, target, 0.6
                )
                tighten(a, tr, k, px, (side,))


def attach(src, dest, poses):
    _, spans, _, _, props, *_ = _snapshot(src, BANK)
    gpu = Renderer()

    def fit(bank, c, a, tr, orig):
        dimensions = _dimensions(a, bank)
        px = dimensions[2]
        gaps = props["Pole"][1][spans[c.name]]
        for k, values in poses[c.name].items():
            tr["Pole", "translation"][k] = np.array(values[:3]) / px
            tr["Pole", "rotation"][k] = values[3:]
            if c.name != "Hitting":
                tighten(a, tr, k, px, [s for s, gap in zip(SIDES, gaps[k]) if gap < 5])
        if c.name == "Hitting":
            strike(gpu, c, a, tr, dimensions)

    try:
        refit(src, dest, only=set(poses), hook=fit)
    finally:
        gpu.close()


def failures(inputs, path):
    bad = {}
    for p in inputs:
        bad.update(rejected(p.stem, p, path))
    return bad


def checked_fit(src, out, root, fit, *, bank=BANK):
    """Publish a fitted bank only after every uniform passes the audit."""
    dest = out / src.name
    inputs = [root / "models" / f"{bank[:-1]}{i}.glb" for i in range(6)]
    if src.stem != bank or dest.resolve() in {p.resolve() for p in (src, *inputs)}:
        raise ValueError(f"Use a {bank} GLB and a separate output")
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as folder:
        trial = Path(folder) / src.name
        gpu = Renderer()
        try:
            fit(src, trial, gpu)
        finally:
            gpu.close()
        bad = failures(inputs, trial)
        if bad:
            raise ValueError(bad)
        trial.replace(dest)


def blend(u, v, alpha):
    x = (1 - alpha) * u + alpha * v * np.sign(u @ v)
    return x / np.linalg.norm(x)


def join(src, dest, inputs):
    rows, spans, _, _, props, *_ = _snapshot(src, BANK)
    bad = failures(inputs, src)
    baseline, _ = subset(inputs[0], ("",))
    initial = {c.name: tracks_for(baseline, c) for c in baseline.a.animations}
    _, original_spans, _, _, original_props, *_ = _snapshot(inputs[0], BANK)
    master, _ = subset(src, ("",))
    track = {c.name: tracks_for(master, c) for c in master.a.animations}

    def fit(bank, c, a, tr, orig):
        row = rows[c.name]
        px = _dimensions(a, bank)[2]
        if "drift_px" in bad[c.name]:
            # Keep the original foot plant when a fresh fit slides too far.
            for key in tr:
                if key[0] == "Hips" or key[0].endswith(("Leg", "Foot", "ToeBase")):
                    tr[key] = initial[c.name][key].copy()
            return
        if "Pole grip" in bad[c.name]:
            before = original_props["Pole"][1][original_spans[c.name]]
            after = props["Pole"][1][spans[c.name]]
            for k, side in np.argwhere((before < 6) & (after > before + 0.5)):
                tighten(a, tr, k, px, (SIDES[side],))
            return
        if "max_deg" in bad[c.name]:
            if row["joint"] == "Spine02":
                k = row["frame"]
                path = tr["Spine02", "rotation"]
                path[k] = blend(path[k], path[k + 1], 0.025)
                tighten(a, tr, k, px)
            elif not c.extras["loop"]:
                smooth(a, tr, c)
            return
        if not c.name.startswith("Transition"):
            return
        entry = "entry_" in bad[c.name]
        neighbor = row["previous" if entry else "following"]
        k = 0 if entry else len(c.extras["frames"]) - 1
        j = spans[neighbor].stop - spans[neighbor].start - 1 if entry else 0
        # The ladder fixes both feet. Only interpolate the approaching arm.
        for key in tr:
            if "Ladder" in c.name and key[0] not in ("LeftArm", "LeftForeArm"):
                continue
            if (
                key[0]
                not in (
                    "RightArm",
                    "RightForeArm",
                    "LeftArm",
                    "LeftForeArm",
                    "LeftUpLeg",
                    "LeftLeg",
                    "RightUpLeg",
                    "RightLeg",
                )
                or key[1] != "rotation"
            ):
                continue
            alpha = (
                0.23
                if c.name == "TransitionRaisingSword" and key[0] == "RightForeArm"
                else 0.095
            )
            tr[key][k] = blend(tr[key][k], track[neighbor][key][j], alpha)
        gaps = props["Pole"][1][spans[c.name]][k]
        tighten(a, tr, k, px, [s for s, gap in zip(SIDES, gaps) if gap < 2])

    refit(src, dest, only=set(bad), hook=fit)
    _, ranges, _, _, equipment, *_ = _snapshot(dest, BANK)
    active, gaps, _, ends = (v[ranges["Hitting"]] for v in equipment["Pole"])
    if not spear_trace("Hitting", active, gaps, ends, HALBERD_SWING):
        raise ValueError("Hit no longer follows the measured two-handed swing")
    errors = failures(inputs, dest)
    if errors:
        raise ValueError(errors)


def run(root, out, jobs):
    inputs = [root / "models" / f"Guard A0{i}.glb" for i in range(6)]
    src = inputs[0]
    dest = out / src.name
    if dest.resolve() == src.resolve():
        raise ValueError("Use a separate output")
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as folder:
        mesh, fitted, attached, checked = [
            Path(folder) / d / src.name
            for d in ("mesh", "fitted", "attached", "checked")
        ]
        for p in (mesh, fitted, attached, checked):
            p.parent.mkdir()
        replace_pole(src, mesh)
        body(mesh, fitted)
        poses = trace(fitted, jobs)
        (out / "poses.json").write_text(json.dumps(poses))
        attach(fitted, attached, poses)
        join(attached, checked, inputs)
        checked.replace(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    run(args.root, args.out, args.jobs)

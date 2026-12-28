"""Fit the guard's spear execution, parry and reversed recovery together."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from carryfit import subset
from guard_bank import BANK, solve, steady_feet
from pixel_guard import rejected
from precision_feet import world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions
from spatial_splat import Renderer

STRIKE = "ExecutingSword"
HOLD = "ParryingSword"
ENTER = "TransitionWaitingSwordParryingSword"
EXIT = "TransitionParryingSwordWaitingSword"
LENGTHS = {STRIKE: 7, HOLD: 1, ENTER: 3, EXIT: 2}
# The two transition frames occur in reverse order on the return.
# Their beginning and end also match the strike entry and held guard.
MATCHES = {
    ENTER: ((STRIKE, 0), (ENTER, 1), (HOLD, 0)),
    EXIT: ((ENTER, 1), (STRIKE, 0)),
}


def rotate_towards(a, tr, i, m, joint, parent, start, target, amount):
    origin = m[a.names[joint]]
    pivot = origin[:3, 3]
    rotation = Rotation.from_matrix(align(start - pivot, target - pivot))
    step = Rotation.from_rotvec(amount * rotation.as_rotvec()).as_matrix()
    local = np.linalg.solve(m[a.names[parent], :3, :3], step @ origin[:3, :3])
    tr[joint, "rotation"][i] = Rotation.from_matrix(local).as_quat()


def tighten(a, tr, i, px, sides=("Right", "Left")):
    """Bring each palm onto the line without changing the spear projection."""
    axis = Rotation.from_quat(tr["Pole", "rotation"][i]).as_matrix()[:, 1]
    pos = tr["Pole", "translation"][i]
    for side in sides:
        hand = a.names[side + "Hand"]
        fore = a.names[side + "ForeArm"]
        target = None
        for joint, parent in (("Arm", "Shoulder"), ("ForeArm", "Arm")) * 2:
            m = world(a, tr, i)
            wrist = m[hand, :3, 3]
            palm = wrist + unit(wrist - m[fore, :3, 3]) * 1.8 / px
            if target is None:
                target = pos + axis * ((palm - pos) @ axis)
            rotate_towards(a, tr, i, m, side + joint, side + parent, palm, target, 0.6)


def plant(a, tr, hold, i, middle):
    # The guarding stance stays planted. Compensate for the changed hip
    # orientation at the spine and carry the spear with the upper body.
    before = world(a, tr, i)
    for key in tr:
        if key[0] == "Hips" or key[0].endswith(("UpLeg", "Leg", "Foot", "ToeBase")):
            tr[key][i] = hold[key][0]
    after = world(a, tr, i)
    top = a.names["Spine02"]
    hips = a.names["Hips"]
    rot = np.linalg.solve(after[hips, :3, :3], before[top, :3, :3])
    tr["Spine02", "rotation"][i] = Rotation.from_matrix(rot).as_quat()
    tr["Pole", "translation"][i] += after[top, :3, 3] - before[top, :3, 3]
    if middle:
        current = world(a, tr, i)
        hand = a.names["LeftHand"]
        dest = world(a, hold, 0)[hand, :3, 3]
        rotate_towards(
            a, tr, i, current, "LeftArm", "LeftShoulder", current[hand, :3, 3], dest, 0.06
        )


def combine(src, trial, dest):
    donor, _ = subset(trial, tuple(LENGTHS))
    tracks = {
        c.name: tracks_for(donor, c) for c in donor.a.animations if c.name in LENGTHS
    }

    def apply(bank, c, a, tr, orig):
        n = len(c.extras["frames"])
        if n != LENGTHS[c.name]:
            raise ValueError(f"Unexpected timing for {c.name}")
        for key in tr:
            tr[key][:] = tracks[c.name][key]
            for i, (name, index) in enumerate(MATCHES.get(c.name, ())):
                tr[key][i] = tracks[name][key][index]
            if c.name == STRIKE:
                tr[key][5] = tr[key][4]
        if c.name == STRIKE:
            steady_feet(a, tr, n)
            # Ease into the two-frame impact hold.
            q = tr["RightArm", "rotation"]
            start, end = Rotation.from_quat(q[3:5])
            delta = (start.inv() * end).as_rotvec()
            q[3] = (start * Rotation.from_rotvec(0.02 * delta)).as_quat()
        px = _dimensions(a, bank)[2]
        for i in range(n):
            if c.name in MATCHES:
                plant(a, tr, tracks[HOLD], i, MATCHES[c.name][i] == (ENTER, 1))
            tighten(a, tr, i, px)

    refit(src, dest, only=set(LENGTHS), hook=apply)


def run(src, out, models):
    dest = out / src.name
    if src.stem != BANK or dest.resolve() == src.resolve():
        raise ValueError("Use a Guard B00 GLB and a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        trial = Path(folder) / src.name
        gpu = Renderer()
        try:
            def fit(bank, c, a, tr, orig):
                solve(gpu, bank, c, a, tr, 18)

            refit(src, trial, only=set(LENGTHS), hook=fit)
        finally:
            gpu.close()
        candidate = Path(folder) / "checked" / src.name
        candidate.parent.mkdir()
        combine(src, trial, candidate)
        for i in range(6):
            bank = f"Guard B0{i}"
            errors = rejected(bank, models / (bank + ".glb"), candidate)
            if errors:
                raise ValueError(bank, errors)
        candidate.replace(dest)
        candidate.with_suffix(".json").replace(dest.with_suffix(".json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--models", type=Path, default=Path("../phase2/models"))
    args = p.parse_args()
    run(args.src, args.out, args.models)

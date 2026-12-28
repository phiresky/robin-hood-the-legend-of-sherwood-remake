"""Refit the halberd lookout sequence after halberd_contacts.py.

The entry turns from upright, raising the left hand to shade the eyes.
The return uses the same keys in reverse. Preserve the measured weapon
path and share the boundary poses exactly.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from armfit import align
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd_bank import BANK, failures
from pixel_guard import LEAN_KEYS, _snapshot, halberd_lean
from precision_feet import _place, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_splat import Renderer


def fit(src, dst, gpu):
    b = src.stem
    a, _ = subset(src, ("",))
    enter = "TransitionWaitingAlertedLeaningOut"
    leave = "TransitionLeaningOutWaitingAlerted"
    hold = "LeaningOut"
    clips = {c.name: c for c in a.a.animations}
    idle = tracks_for(a, clips["WaitingUpright"])

    bind, h, px = _dimensions(a, b)

    def seed(name):
        c = clips[name]
        n = len(c.extras["frames"])
        if n != LEAN_KEYS[name]:
            raise ValueError(name)
        tr = {key: v.copy() for key, v in tracks_for(a, c).items()}
        shaft = {key: v.copy() for key, v in tr.items() if key[0] == "Pole"}
        for k in range(n):
            phase = k if name == enter else 3
            for key, track in tr.items():
                if key[0] != "Pole" or phase == 0:
                    track[k] = idle[key][0]
            if phase == 0:
                continue
            yaw = [0, -44, -80, -88][phase]
            q = tr["Hips", "rotation"]
            q[k] = (R.from_euler("y", yaw, degrees=True) * R.from_quat(q[k])).as_quat()
            hips = world(a, tr, k)[a.names["Hips"]]
            tr["Hips", "translation"][k] += (
                np.array([0, 30, 6 if phase == 1 else 9]) / px - hips[:3, 3]
            ) / np.linalg.norm(hips[:3, 1])
            pos = tr["Pole", "translation"][k]
            axis = R.from_quat(tr["Pole", "rotation"][k]).as_matrix()[:, 1]
            _hand(a, bind, world(a, tr, k), h, tr, k, "Right", pos + axis * (12 / px))
            target = [None, [9, 40, 20], [2, 50, 24], [-4, 51, 21]][phase]
            _hand(a, bind, world(a, tr, k), h, tr, k, "Left", np.array(target) / px)
            tighten(a, tr, k, px, ("Right",))

        # Pivot the right boot and set the left foot down after the step.
        def plant(final=False):
            for k in range(n):
                phase = k if name == enter else 3
                if not phase:
                    continue
                for side in ("Right", "Left"):
                    m = world(a, tr, k)
                    goal = (
                        [-6, 1.1, 1.0]
                        if side == "Right"
                        else ([4, 4, 10] if phase == 1 else [0, 1.1, 19])
                    )
                    foot = side + "ToeBase"
                    if phase >= 2 and final:
                        parent, ankle, toe = [
                            m[a.names[side + j]] for j in ("Leg", "Foot", "ToeBase")
                        ]
                        swivel = align(
                            toe[:3, 3] - ankle[:3, 3],
                            [-3, -2, -4] if side == "Right" else [-1, -2, 5],
                        )
                        tr[side + "Foot", "rotation"][k] = R.from_matrix(
                            parent[:3, :3].T @ swivel @ ankle[:3, :3]
                        ).as_quat()
                        m = world(a, tr, k)
                    delta = np.array(goal) / px - m[a.names[foot], :3, 3]
                    for key, rot in _place(a, m, foot, delta).items():
                        tr[key][k] = rot

        plant()
        solve(gpu, b, c, a, tr, 18)
        for iteration in range(2):
            if iteration:
                solve(gpu, b, c, a, tr, 25)
            plant(True)
            for k in range(n):
                if name == enter and k == 0:
                    for key, track in tr.items():
                        track[k] = idle[key][0]
                else:
                    for key, v in shaft.items():
                        tr[key][k] = v[k]
                    for _ in range(5):
                        tighten(a, tr, k, px, ("Right",))
                    # Bring the left palm to the brow before refining the silhouette.
                    if name == hold and not iteration:
                        m = world(a, tr, k)
                        arm, fore, wrist = [
                            m[a.names["Left" + j]] for j in ("Arm", "ForeArm", "Hand")
                        ]
                        t = m[a.names["Head"], :3, 3] + np.array([-1, 4, 8]) / px
                        swing = align(wrist[:3, 3] - fore[:3, 3], t - fore[:3, 3])
                        tr["LeftForeArm", "rotation"][k] = R.from_matrix(
                            arm[:3, :3].T @ swing @ fore[:3, :3]
                        ).as_quat()
        return tr

    start = seed(enter)
    look = seed(hold)

    def apply(bank, c, a, tr, orig):
        for key in tr:
            if c.name == hold:
                tr[key] = look[key]
            else:
                poses = np.vstack([start[key][:3], look[key][0]])
                tr[key][:4] = poses if c.name == enter else poses[::-1]

    names = {enter, hold, leave}
    refit(src, dst, only=names, hook=apply)

    _, spans, _, _, props, *_ = _snapshot(dst, BANK)
    shown, gaps, _, _ = props["Pole"]
    for name in names:
        if not halberd_lean(name, shown[spans[name]], gaps[spans[name]]):
            raise ValueError(f"{name} lost grip or free hand")


def run(src, out, root):
    dest = out / src.name
    inputs = [root / "models" / f"Guard A0{i}.glb" for i in range(6)]
    if src.stem != BANK or dest.resolve() in {p.resolve() for p in (src, *inputs)}:
        raise ValueError("Use a Guard A00 GLB and a separate output")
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


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))

    args = p.parse_args()
    run(args.src, args.out, args.root)

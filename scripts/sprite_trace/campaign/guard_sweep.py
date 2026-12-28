"""Refit the Guard B two-handed attacks after guard_recovery.py."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from arm_swivel import smooth
from carryfit import subset
from guard_bank import BANK, solve
from guard_parry import tighten
from pixel_guard import _snapshot, rejected
from precision_feet import _place, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_splat import Renderer

RIGHT = "StrikingRightSword"
ROUND = "StrikingRoundRightSword"
LENGTHS = {
    **{
        f"{action}{level}{side}Smalltalk": 6
        for action in ("Striking", "Parrying")
        for level in ("", "Low")
        for side in ("Left", "Right")
    },
    **{
        f"Striking{kind}{side}Sword": 9 if kind else 8
        for kind in ("", "Round", "Semiround")
        for side in ("Left", "Right")
    },
    "StrikingDownSword": 7,
    "StrikingStraightSword": 6,
    "StrikingStraightStrongSword": 5,
}


def step(a, tr, keys, px):
    for i in keys:
        m = world(a, tr, i)
        for key, v in _place(a, m, "LeftToeBase", np.array([0, 1.3, 0]) / px).items():
            tr[key][i] = v


def stride(gpu, a, tr, clip, px):
    # Open the stance on the follow-through without rotating the shoulders.
    for i in (6, 7):
        m = world(a, tr, i)
        rot = Rotation.from_euler("y", 28, degrees=True)
        q = tr["Hips", "rotation"]
        q[i] = (rot * Rotation.from_quat(q[i])).as_quat()
        new = world(a, tr, i)
        spine = np.linalg.solve(new[a.names["Hips"], :3, :3], m[a.names["Spine02"], :3, :3])
        tr["Spine02", "rotation"][i] = Rotation.from_matrix(spine).as_quat()
        for foot, target in (("LeftToeBase", (-6, 2.1, -7)), ("RightToeBase", (5, 1.5, 12))):
            delta = np.array(target) / px - new[a.names[foot], :3, 3]
            for key, v in _place(a, new, foot, delta).items():
                tr[key][i] = v
        tighten(a, tr, i, px)
    step(a, tr, (4, 5, 8), px)
    trial = {key: v.copy() for key, v in tr.items()}
    solve(gpu, BANK, clip, a, trial, 12)
    for key in tr:
        if key[0].endswith(("Foot", "Leg", "ToeBase")):
            tr[key][6:8] = trial[key][6:8]
    poses = [world(a, tr, k) for k in range(5, 9)]
    j = a.names["RightToeBase"]
    mid = np.mean([m[j, :3, 3] for m in poses], axis=0)
    for i, m in enumerate(poses, 5):
        delta = 0.48 * (mid - m[j, :3, 3])
        delta[1] = 0
        for key, v in _place(a, m, "RightToeBase", delta).items():
            tr[key][i] = v
    # Lead into the turn to reduce tip speed at the change of stance.
    tr["Pole", "translation"][5] += np.array([0.77, 0.6, -1.05]) / px
    tighten(a, tr, 5, px)


def turn(gpu, a, tr, clip, donor):
    bind, h, px = _dimensions(a, BANK)
    # The silver head crosses to the other side on the sixth interval.
    # Reversing the shaft alone would leave the hands in the wrong order.
    for k in (6, 7):
        q = tr["Pole", "rotation"]
        rot = Rotation.from_quat(q[k]) * Rotation.from_rotvec([np.pi, 0, 0])
        q[k] = rot.as_quat()
        axis = rot.as_matrix()[:, 1]
        pos = tr["Pole", "translation"][k]
        pos -= axis * 4 / px
        for side, amount in (("Right", -10), ("Left", 4)):
            target = pos + amount * axis / px
            _hand(a, bind, world(a, tr, k), h, tr, k, side, target)
        tighten(a, tr, k, px)
    # Last frame matches the regular strike in all sixteen directions.
    for key in tr:
        tr[key][8] = donor[key][7]
    solve(gpu, BANK, clip, a, tr, 6)
    for k in range(9):
        tighten(a, tr, k, px)
    stride(gpu, a, tr, clip, px)


def fit(gpu, src, trial, dst):
    names = {name for name in LENGTHS if "Semiround" not in name}

    def seed(bank, c, a, tr, original):
        if len(c.extras["frames"]) != LENGTHS[c.name]:
            raise ValueError(c.name)
        solve(gpu, bank, c, a, tr, 18)
        px = _dimensions(a, bank)[2]
        for k in range(LENGTHS[c.name]):
            tighten(a, tr, k, px)

    refit(src, trial, only=names, hook=seed)
    actor, _ = subset(trial, tuple(names))
    tracks = {c.name: tracks_for(actor, c) for c in actor.a.animations if c.name in names}
    if set(tracks) != names:
        raise ValueError(names - tracks.keys())
    finished = {}

    def apply(bank, c, a, tr, original):
        name = c.name.replace("Semiround", "Round")
        if len(c.extras["frames"]) != LENGTHS[c.name]:
            raise ValueError(c.name)
        if name in finished:
            tr.update(finished[name])
            return
        tr.update({key: v.copy() for key, v in tracks[name].items()})
        if name == ROUND:
            turn(gpu, a, tr, c, tracks[RIGHT])
        else:
            px = _dimensions(a, bank)[2]
            for k in range(LENGTHS[name]):
                for _ in range(4):
                    tighten(a, tr, k, px)
            if name == RIGHT:
                step(a, tr, (2, 6), px)
            if "Smalltalk" in name:
                for key in tr:
                    tr[key][4] = tr[key][3]
        smooth(a, tr, c)
        finished[name] = tr.copy()

    refit(src, dst, only=set(LENGTHS), hook=apply)


def run(src, out, models):
    dst = out / src.name
    if src.stem != BANK or dst.resolve() in (src.resolve(), (models / src.name).resolve()):
        raise ValueError("Use a Guard B00 GLB and a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        trial = Path(folder) / src.name
        candidate = trial.parent / "checked" / src.name
        candidate.parent.mkdir()
        gpu = Renderer()
        try:
            fit(gpu, src, trial, candidate)
        finally:
            gpu.close()
        _, spans, _, _, props, *_ = _snapshot(candidate, BANK)
        visible, gaps, _, tips = props["Pole"]
        for name in LENGTHS:
            s = spans[name]
            if not visible[s].all() or gaps[s].max() > 2:
                raise ValueError(f"{name} lost contact")
            if name.replace("Semiround", "Round") == ROUND:
                verify_sweep(tips[s])
        for path in [src, *(models / f"Guard B0{i}.glb" for i in range(6))]:
            errors = rejected(path.stem, path, candidate)
            if errors:
                raise ValueError(path, errors)
        candidate.replace(dst)
        candidate.with_suffix(".json").replace(dst.with_suffix(".json"))


def verify_sweep(tips):
    # The metal point travels up and to the right, then descends.
    axes = tips[:, 1] - tips[:, 0]
    if not (np.all(axes[6:, 0] > 20) and axes[6, 1] > 35 and axes[8, 2] > 15):
        raise ValueError("Reversed right sweep")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--models", type=Path, default=Path("../phase2/models"))
    args = p.parse_args()
    run(args.src, args.out, args.models)

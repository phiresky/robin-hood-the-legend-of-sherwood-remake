"""Fit Guard B alert postures and propagate verified spear releases.

After guard_turn.py, run spatial_mesh.py twice with spacing 2.1 and 1.65
and strength 1.3. Use the resulting Guard B00 GLB as input from output/cast.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from carryfit import subset
from fidelity import embedded_frames
from guard_bank import BANK, solve
from guard_parry import tighten
from pixel_guard import SPEAR_RELEASES, _snapshot, rejected, spear_release
from pose_matches import signature
from precision_feet import world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_splat import Renderer

IDLE = "WaitingAlerted"
SWORD = "WaitingSword"
START = "TransitionWaitingAlertedRunningAlerted"
STOP = "TransitionRunningAlertedWaitingAlerted"
ENTER = "TransitionWaitingUprightWaitingAlerted"
ACTIONS = set(SPEAR_RELEASES) | {
    IDLE, SWORD, "Pointing", "GatheringSoldiers", "TakingNet", "Searching",
    "TransitionRunningUprightWaitingUpright", "TransitionWalkingAlertedWaitingAlerted",
    "TransitionClimbingLadderDownWaitingUprightAlerted",
    "TransitionWaitingUprightClimbingLadderUpAlerted",
}
# Preserve both ends adjoining the upright stance for the numbered uniforms.
KEEP = {("TransitionRaisingSword", 0), ("TransitionLoweringSword", 3)}


def fit(src, dst, gpu, assets):
    actor, _ = subset(src, ("",))
    clips = {c.name: c for c in actor.a.animations if c.name in ACTIONS}
    if set(clips) != ACTIONS:
        raise ValueError(ACTIONS - clips.keys())
    directions = {
        n: embedded_frames(assets, BANK, c.extras["actionId"])
        for n, c in clips.items()
    }
    bind, h, px = _dimensions(actor, BANK)
    poses = {}
    fitted = {}

    def record(name, k, tr):
        key = signature(directions[name], k)
        if len(key) != 16:
            raise ValueError(f"{name} requires sixteen facings")
        poses[key] = {channel: v[k].copy() for channel, v in tr.items()}

    for name in (IDLE, SWORD, STOP, START):
        c = clips[name]
        tr = {key: v.copy() for key, v in tracks_for(actor, c).items()}
        solve(gpu, BANK, c, actor, tr, 15)
        for k in range(len(c.extras["frames"])):
            tighten(actor, tr, k, px)
        if name in (IDLE, SWORD):
            for key in tr:
                tr[key][4:6] = tr[key][2:0:-1]
            if name == IDLE:
                for k in range(4):
                    record(name, k, tr)
        else:
            k, point = (4, (-11, 25, 1)) if name == STOP else (1, (-8, 24, 7))
            _hand(actor, bind, world(actor, tr, k), h, tr, k, "Right", np.array(point) / px)
            for i in range(5) if name == STOP else (1,):
                record(name, i, tr)
        fitted[name] = tr

    # This release is also visible during the first and last part of pointing.
    # Start from the best-aligned donor, keeping the right arm independent.
    tr = {key: v.copy() for key, v in tracks_for(actor, clips[ENTER]).items()}
    k = 4
    _hand(actor, bind, world(actor, tr, k), h, tr, k, "Right", np.array([-14, 26, 4]) / px)
    free = {key: v[k].copy() for key, v in tr.items() if key[0].startswith("Right")}
    for _ in range(16):
        tighten(actor, tr, k, px)
    for key, value in free.items():
        tr[key][k] = value
    record(ENTER, k, tr)

    def apply(bank, c, a, tr, original):
        if c.name == SWORD:
            tr.update(fitted[SWORD])
            return
        for k in range(len(c.extras["frames"])):
            if (c.name, k) in KEEP:
                continue
            pose = poses.get(signature(directions[c.name], k))
            if pose is not None:
                for key, value in pose.items():
                    tr[key][k] = value

    refit(src, dst, only=ACTIONS, hook=apply)


def run(src, out, models, assets):
    dst = out / src.name
    if src.stem != BANK or dst.resolve() in (src.resolve(), (models / src.name).resolve()):
        raise ValueError("Use a Guard B00 GLB and a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        candidate = Path(folder) / src.name
        gpu = Renderer()
        try:
            fit(src, candidate, gpu, assets)
        finally:
            gpu.close()
        _, spans, _, _, props, *_ = _snapshot(candidate, BANK)
        visible, gaps, _, _ = props["Pole"]
        for name in SPEAR_RELEASES:
            s = spans[name]
            if not spear_release(name, visible[s], gaps[s]):
                raise ValueError(f"{name} lost the release or grip")
        for path in [src, *(models / f"Guard B0{i}.glb" for i in range(6))]:
            errors = rejected(path.stem, path, candidate)
            if errors:
                raise ValueError(path, errors)
        candidate.replace(dst)
        candidate.with_suffix(".json").replace(dst.with_suffix(".json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--models", type=Path, default=Path("../phase2/models"))
    p.add_argument("--assets", type=Path, default=Path("CastViewer/assets"))
    args = p.parse_args()
    run(args.src, args.out, args.models, args.assets)

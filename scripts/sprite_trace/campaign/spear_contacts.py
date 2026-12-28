"""Refine Guard B deceleration and carry poses with an articulated spear grip.

Run after guard_strafe, in place of halberd_hands for a Guard B00 master.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import Model

from armfit import align
from carryfit import subset
from guard_bank import BANK, solve
from guard_parry import tighten
from guard_turn import SLOW, grip
from halberd import prop_scale
from halberd_contacts import PHASES, PHASES_OTHER
from halberd_contacts import fit as fit_contacts
from halberd_hands import SIDES, articulate, batch, fit_fall
from pixel_guard import rejected
from precision_feet import place_boot
from repair_cast import append_track, refit, save, tracks_for, validate
from repair_mounted import _dimensions
from spatial_splat import Renderer

UPRIGHT = "TransitionRunningUprightWalkingUpright"


def decelerate(src, dest, gpu):
    a, _ = subset(
        src,
        (
            "RunningUpright",
            "TransitionWaitingAlertedRunningAlerted",
            "TransitionRaisingSword",
            SLOW,
        ),
    )
    donors = {c.name: tracks_for(a, c) for c in a.a.animations}

    def fit(bank, c, a, tr, orig):
        dims = _dimensions(a, bank)
        px = dims[2]

        def copy(dst, n, k, prop=True):
            for key in tr:
                if key[0] == "Pole" and not prop:
                    continue
                if key in donors[n]:
                    tr[key][dst] = donors[n][key][k]

        # Both starts show the same stride. The trailing foot is still raised.
        copy(0, "RunningUpright", 4, False)
        for key in tr:
            if key[0] == "Pole":
                tr[key][0] = donors[SLOW][key][0]
        grip(a, tr, 0, dims, -14, 5)

        def plant():
            place_boot(a, tr, 0, "Right", [-4, 1, 6], px, [-0.5, -3, 5])
            place_boot(a, tr, 0, "Left", [4, 5, -19], px, [1, -5, -1])
            if c.name == UPRIGHT:
                place_boot(a, tr, 1, "Right", [-5, 1, 13], px, None)
                place_boot(a, tr, 1, "Left", [4, 4, -15], px, None)

        if c.name == UPRIGHT:
            copy(1, "RunningUpright", 10, False)
            copy(2, "TransitionWaitingAlertedRunningAlerted", 1)
        else:
            copy(1, "TransitionWaitingAlertedRunningAlerted", 0)
            copy(2, "TransitionRaisingSword", 1)
        plant()
        solve(gpu, bank, c, a, tr, 17)
        plant()
        solve(gpu, bank, c, a, tr, 7)
        for k in range(3):
            for _ in range(4):
                tighten(
                    a,
                    tr,
                    k,
                    px,
                    (
                        ["Left", "Right"]
                        if k == 0 or (c.name == SLOW and k == 2)
                        else ["Left"]
                    ),
                )
        if c.name == UPRIGHT:
            # Shorten the first step to join the loop and preserve the exit feet.
            place_boot(a, tr, 0, "Right", [-4, 3, -2], px, None)
            place_boot(a, tr, 0, "Left", [4, 4, -13], px, None)
            for key in tr:
                if key[0].endswith(("Foot", "Leg", "ToeBase")):
                    tr[key][2] = orig[key][2]

    names = {UPRIGHT, SLOW}
    refit(src, dest, only=names, hook=fit)


def shoulders(src, trial, dest):
    """Rotate the clavicles toward residual grip errors without sliding the spear."""
    names = set(PHASES) | set(PHASES_OTHER)
    a, doc = subset(src, ("WaitingUpright",))
    px = prop_scale(a, BANK)
    orig, spans, _ = batch(src, doc)
    shifted = orig.copy()
    poses, _, _ = batch(trial, doc)
    model = Model(trial)
    idx = {n["name"]: i for i, n in enumerate(model.nodes)}
    d = poses[:, idx["Pole"], :3, 1]
    d = d / np.linalg.norm(d, axis=1, keepdims=True).clip(1e-8)
    o = poses[:, idx["Pole"], :3, 3]
    data = bytearray(a.data)
    for side in SIDES:
        h = poses[:, idx[side + "Hand"], :3, :3]
        f = poses[:, idx[side + "Curl1"], :3, :3]
        mask = np.trace(np.linalg.solve(h, f), axis1=1, axis2=2) < 2.8
        p = poses[:, idx[side + "Grasp"], :3, 3] - o
        gap = p - d * (d * p).sum(1, keepdims=True)
        for c in doc["animations"]:
            name = c["name"]
            if name not in names:
                continue
            span = spans[name]
            sh, arm = [a.names[side + x] for x in ("Shoulder", "Arm")]
            parent = next(i for i, node in enumerate(a.nodes) if sh in node.children)
            for k in range(span.start, span.stop):
                if not mask[k] or np.linalg.norm(gap[k]) * px < 0.1:
                    continue
                armvec = shifted[k, arm, :3, 3] - shifted[k, sh, :3, 3]
                step = align(armvec, armvec - gap[k] * 1.3)
                shifted[k, sh, :3, :3] = step @ shifted[k, sh, :3, :3]
                shifted[k, arm, :3, 3] = shifted[k, sh, :3, 3] + step @ armvec
            for i, j in [(sh, parent), (arm, sh)]:
                q = Rotation.from_matrix(
                    np.linalg.solve(shifted[span, j, :3, :3], shifted[span, i, :3, :3])
                ).as_quat()
                arr = validate(
                    np.vstack([q, q[:1]]), "rotation", len(q), c["extras"]["loop"]
                )
                append_track(doc, data, c, (i, "rotation"), arr)

    save(dest, doc, data)


def run(src, out, root, prior):
    if src.stem != BANK or (out / src.name).resolve() == src.resolve():
        raise ValueError("Use a Guard B00 master and a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        fall, lifts, walk, trial, reach, result = [
            Path(folder) / tag / src.name
            for tag in ("fall", "lift", "walk", "trial", "reach", "result")
        ]
        gpu = Renderer()
        try:
            fit_fall(src, fall, gpu)
            fit_contacts(fall, lifts, root, prior, gpu, bank=BANK)
            decelerate(lifts, walk, gpu)
        finally:
            gpu.close()
        articulate(walk, trial)
        shoulders(walk, trial, reach)
        articulate(reach, result)
        bad = rejected(BANK, src, result)
        if bad:
            raise ValueError(bad)
        result.replace(out / src.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = p.parse_args()
    run(args.src, args.out, args.root, args.prior)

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
from guard_bank import BANK
from guard_ladder import fit_ladder, settle_idle
from guard_rest import fit_collapse, fit_rest
from guard_stride import decelerate
from halberd import prop_scale
from halberd_contacts import PHASES, PHASES_OTHER
from halberd_contacts import fit as fit_contacts
from halberd_hands import SIDES, articulate, batch, fit_fall
from pixel_guard import rejected
from repair_cast import append_track, save, validate
from spatial_splat import Renderer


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
        collapse = Path(folder) / "collapse" / src.name
        rest = Path(folder) / "rest" / src.name
        gpu = Renderer()
        try:
            fit_collapse(reach, collapse, gpu)
            fit_rest(collapse, rest, gpu)
            ladder = Path(folder) / "ladder" / src.name
            fit_ladder(rest, ladder, gpu)
        finally:
            gpu.close()
        grip = Path(folder) / "grip" / src.name
        articulate(ladder, grip)
        settle_idle(grip, result)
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

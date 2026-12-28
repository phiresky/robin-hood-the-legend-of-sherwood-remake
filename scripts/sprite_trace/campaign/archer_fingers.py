"""Close the Archer's fingers around curved limbs and guide arrows over the glove."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from archer_contacts import HOLDS, LOAD, SHOT, SOURCES, UNLOAD, arrow_rest, offset
from archer_grip import coords, distances, local
from archer_playback import CLIPS
from armfit import align
from greatsword_hands import fit_grip
from halberd import prop_scale
from halberd_hands import articulate, frame
from hand_intersections import audit
from precision_feet import world
from reconstruct_bow import _axes
from repair_cast import refit, tracks_for


def fit_hands(a, w, spans, edges, bind, px, side, spear):
    # Track the tangent at the closest point on the curved limb.
    i = int(side == "Left")
    bow = w[:, a.names["Bow"]]
    gap, j = distances(local(w, a.names, px), bow)
    vals = coords[j[:, i]]
    held = gap[:, i] < 2.05
    O = bow[:, :3, 3] * px + np.einsum(
        "nij,nj->ni", bow[:, :3, :3], np.array([offset(t) for t in vals])
    )
    D = np.einsum(
        "nij,nj->ni",
        bow[:, :3, :3],
        np.array([offset(t + 0.1) - offset(t - 0.1) for t in vals]),
    )
    for n, z in spans.items():
        if n.startswith(
            (
                "BeingCarried",
                "BeingDropped",
                "BeingLifted",
                "BeingUnconscious",
                "BeingDead",
                "Dying",
                "WakingUp",
            )
        ):
            held[z] = False
        if n in CLIPS and not i:
            held[z] = False
        if n in SOURCES and not i:
            arrow = w[z, a.names["Arrow"]]
            held[z] = np.linalg.norm(arrow[:, :3, 1], axis=1) > 0.05
            O[z] = arrow[:, :3, 3] * px
            D[z] = bow[z, :3, 1]
        if n.startswith("ExtractingArrow") and n != "ExtractingArrowBow" and not i:
            sel = slice(z.start + 5, z.start + 8)
            held[sel] = True
            arrow = w[sel, a.names["ExtractionArrow"]]
            D[sel] = arrow[:, :3, 1]
            O[sel] = arrow[:, :3, 3] * px - 7 * D[sel] / np.linalg.norm(
                D[sel], axis=1, keepdims=True
            )
        if n == "DrinkingAle" and not i:
            held[z] = False
    hand = a.names[side + "Hand"]

    along = w[:, hand, :3, :3] @ np.linalg.solve(bind[hand, :3, :3], frame(side)[:, 2])
    D /= np.linalg.norm(D, axis=1, keepdims=True).clip(1e-8)
    D[(D * along).sum(1) < 0] *= -1

    return fit_grip(a, w, edges, bind, px, side, spear, held, O, D, 0.0)


# Deflect the right glove to avoid the other hand, and bring the
# opening running poses into reach of the two preceding animations.
PINS = {
    "StandingUpSword": (8, "Right", [-3, -1, 0]),
    "StrikingLowRightSmalltalk": (4, "Right", [-3, -1, 0]),
    "TransitionWalkingUprightRunningUpright": (0, "Left", [0.25, -0.6, 0.6]),
    "TransitionWaitingUprightRunningUpright": (0, "Left", [-0.4, -1.3, -0.25]),
}


def adjust(b, c, a, tr, orig):
    if c.name == "ExtractingArrowBow":
        # All sixteen sprite headings repeat through the release. Preserve
        # the distinct return to aiming, including the original timing.
        donor = next(x for x in a.a.animations if x.name == "ExtractingArrowSword")
        for key, values in tracks_for(a, donor).items():
            if key not in tr:
                if not key[0].startswith("RightCurl"):
                    raise ValueError(f"Unexpected extraction track {key}")
                tr[key] = np.tile(
                    [0.0, 0.0, 0.0, 1.0], (len(c.extras["frames"]) + 1, 1)
                )
            tr[key][:9] = values[:9]
        return
    if c.name in SOURCES:
        return rest_shift(b, c, a, tr, orig)
    k, side, delta = PINS[c.name]
    px = prop_scale(a, b)
    w = world(a, tr, k)
    arm, hand, parent = [w[a.names[side + x]] for x in ("Arm", "Grasp", "Shoulder")]
    ray = hand[:3, 3] - arm[:3, 3]
    change = align(ray, ray + np.array(delta) / px)
    tr[side + "Arm", "rotation"][k] = Rotation.from_matrix(
        parent[:3, :3].T @ change @ arm[:3, :3]
    ).as_quat()
    if side == "Left":
        shift = world(a, tr, k)[a.names[side + "Grasp"], :3, 3] - hand[:3, 3]
        for prop in ("Bow", "Upper string", "Lower string"):
            tr[prop, "translation"][k] += shift
    if c.name in HOLDS:
        for i, d in enumerate(HOLDS[c.name]):
            if d is None:
                continue
            w = world(a, tr, i)
            dir = Rotation.from_quat(tr["Bow", "rotation"][i]).apply(offset(d))
            shift = (
                w[a.names["LeftGrasp"], :3, 3] - dir / px - tr["Bow", "translation"][i]
            )
            for prop in ("Bow", "Upper string", "Lower string"):
                tr[prop, "translation"][i] += shift


def rest_shift(b, c, a, tr, orig):
    px = prop_scale(a, b)
    for k in range(len(c.extras["frames"])):
        if c.name == LOAD and k < 3 or c.name == UNLOAD and k > 1:
            continue
        if c.name.startswith(SHOT) and k:
            continue
        B = Rotation.from_quat(tr["Bow", "rotation"][k])
        target = (
            tr["Bow", "translation"][k] + B.apply(arrow_rest(c.name, k, a.names)) / px
        )
        D = target - tr["Arrow", "translation"][k]
        q = _axes(D, B.apply([0, 1, 0]))
        tr["Arrow", "rotation"][k] = q
        if c.name.startswith(SHOT):
            # Keep velocity parallel to the shaft. Travel farther before
            # hiding the projectile where the bow drops during recoil.
            tr["Arrow", "rotation"][1:] = q
            tr["Arrow", "translation"][1:] = (
                target
                + D
                / np.linalg.norm(D)
                * (15 if c.name.endswith("LeaningOut") else 7)
                / px
            )


def fingers(src, dst):
    if src.resolve() == dst.resolve() or src.name != "Archer00.glb":
        raise ValueError("Provide Archer00.glb and a separate output")
    with TemporaryDirectory() as work:
        base = Path(work) / src.name
        articulate(src, base, solver=fit_hands, include_shoulder=True)
        refit(
            base,
            dst,
            only=set(PINS) | set(SOURCES) | {"ExtractingArrowBow"},
            hook=adjust,
        )
    hits = audit(dst)
    if hits:
        raise ValueError(f"Glove intersections: {hits[:5]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    fingers(args.src, args.dst)

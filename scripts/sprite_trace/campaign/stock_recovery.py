"""Recover the shared struggle sequence and synchronize ladder hand poses."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height, reference_height
from crossbow_recovery import _world
from passenger_gear import reach_arm
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from stock_fall import pose

# Frame zero is the same upright stance in both sequences. The remaining
# transforms are center, muzzle direction and oriented limb axis, in order.
PATH = (
    (
        (-2.051736, 29.50359, 4.568),
        (0.655243, -0.011282, 0.755334),
        (0.739168, -0.196706, -0.644157),
    ),
    (
        (-2.517451, 27.317895, -0.949096),
        (0.496217, 0.401599, 0.769732),
        (0.837454, -0.455252, -0.302352),
    ),
    (
        (-3.704291, 29.726138, -2.66501),
        (0.436931, 0.552559, 0.709767),
        (0.807082, -0.589207, -0.038135),
    ),
    (
        (-4.700149, 31.883504, -5.256718),
        (0.459364, 0.608617, 0.64697),
        (0.666086, -0.71789, 0.202395),
    ),
    (
        (-6.087904, 33.508818, -3.974428),
        (0.475083, 0.702047, 0.530496),
        (0.523121, -0.710109, 0.471264),
    ),
    (
        (-7.091563, 35.418944, -2.854486),
        (0.49822, 0.720693, 0.482056),
        (0.319101, -0.66936, 0.670919),
    ),
    (
        (-7.680828, 38.153726, -1.700966),
        (0.467749, 0.698768, 0.541233),
        (0.08733, -0.645892, 0.758417),
    ),
    (
        (-7.77313, 37.351227, 2.035752),
        (0.390281, 0.587511, 0.70888),
        (-0.003294, -0.769044, 0.639188),
    ),
    (
        (-7.161636, 27.613984, 9.324853),
        (0.393493, 0.131884, 0.909819),
        (0.089701, -0.990442, 0.104775),
    ),
    ((5.4, 29, 11), (0.78, 0.5, 0.42), (-0.27, -0.38, 0.88)),
    (
        (0.867437, 28.465231, 9.207348),
        (0.829148, 0.164171, 0.534379),
        (-0.479861, -0.281375, 0.831001),
    ),
)

KEYS = {"Placeholder155", "BeingStrangled"}


def struggle(bank, clip, actor, tr, original):
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    n = len(clip.extras["frames"])
    if n != len(PATH) + 1:
        raise ValueError(clip.name)
    refs = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    for k in range(n):
        if k == 0:
            ref = refs["Placeholder155"]
            for key in ref.keys() & tr.keys():
                tr[key][k] = ref[key][0]
            continue
        world = _world(actor, tr, k)
        center, rot = pose(k - 1, PATH)
        center /= px
        for side, offset, pole in [
            ("Right", -9.5 if k == 10 else -4, [-6.0, -6.0, -4.0]),
            ("Left", -0.7 if k == 10 else 4, [6.0, -8.0, -3.0]),
        ]:
            if side == "Left" and 5 <= k <= 9:
                continue
            goal = center + (offset * rot[:, 2] - 0.7 * rot[:, 1]) / px
            reach_arm(
                actor,
                tr,
                k,
                world,
                actor.transforms(),
                size,
                side,
                goal,
                pole=unit(np.array(pole)),
            )
        tr["Crossbow", "scale"][k] = 0.924
        tr["Crossbow", "translation"][k] = center
        tr["Crossbow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
    _crossbow(clip.name, tr, n)


# The middle ladder frames are identical in both directions. Reuse
# complete pose tracks, including rigid attachments and the bowstring.
UP = "TransitionClimbingLadderUpWaitingCrouched"
UP_ALERT = "TransitionClimbingLadderUpWaitingUprightAlerted"
DOWN = "TransitionWaitingCrouchedClimbingLadderDown"
DOWN_ALERT = "TransitionWaitingUprightClimbingLadderDownAlerted"
STANCE = "WaitingUpright"
ALERTED = "WaitingAlerted"
keys = [
    (DOWN_ALERT, 7),
    (UP, 1),
    (DOWN_ALERT, 5),
    (DOWN_ALERT, 4),
    (UP_ALERT, 4),
    (UP_ALERT, 5),
    (DOWN_ALERT, 1),
]
LADDER = {
    UP: keys + [(STANCE, 0)],
    UP_ALERT: keys + [(ALERTED, 0)],
    DOWN: [(STANCE, 0)] + keys[::-1] + [(DOWN_ALERT, 8)],
    DOWN_ALERT: [(ALERTED, 0)] + keys[::-1] + [(DOWN_ALERT, 8)],
}


def ladder(bank, c, a, tr, orig):
    refs = {clip.name: tracks_for(a, clip) for clip in a.a.animations}
    for k, (action, i) in enumerate(LADDER[c.name]):
        # Keep each climbing entry to preserve the preceding foot placement.
        if k == 0 and c.name in (UP, UP_ALERT):
            continue
        ref = refs[action]
        for key in ref.keys() & tr.keys():
            tr[key][k] = ref[key][i]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--ladder",
        action="store_true",
        help="Synchronize ladder transitions after fitting glove clearance",
    )
    a = p.parse_args()
    if (
        not a.src.stem.startswith("Crossbowman")
        or a.src.resolve() == (a.out / a.src.name).resolve()
    ):
        p.error("Use a crossbowman bank and separate output directory")
    a.out.mkdir(parents=True, exist_ok=True)
    refit(
        a.src,
        a.out / a.src.name,
        only=set(LADDER) if a.ladder else KEYS,
        references=(STANCE, ALERTED) if a.ladder else (),
        isolated=True,
        hook=ladder if a.ladder else struggle,
    )

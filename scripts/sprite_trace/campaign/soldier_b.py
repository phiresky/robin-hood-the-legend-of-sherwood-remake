"""Reconstruct the two-handed Soldier B resting poses and connecting movements.

Run with --models merged/models after the seated contact pass. Merge the
resulting sword patch against those same models and matching sprite banks.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from armfit import arm_pose, fit, unit

# Grip relative to the hips, blade direction, and weight on the grounded tip.
READY = np.array([-0.05, 0.02, 0.15, 0.88, 0.46, -0.08, 0])
REST = np.array([0, 0.10, 0.235, 0, -1, -0.07, 1])
ALERT = np.array([0, 0.05, 0.18, 0, 1, 0.21, 0])
GUARD = np.array([-0.07, 0.095, 0.186, -0.24, 1, -0.08, 0])
RUN = np.array([0, 0.08, 0.23, 0.22, 1, 0.39, 0])
PARRY = np.array([-0.078, 0.28, 0.184, 0.84, -0.36, 0.42, 0])
MENACE = np.array([-0.063, 0.03, 0.20, 0.43, -0.56, 0.74, 0])
SITTING = np.array([-0.05, 0.045, 0.155, 0.88, 0.46, -0.08, 0])

# Intermediate tilts read from the front and lateral sprite sequences.
LIFT = [
    REST,
    [0, 0.10, 0.22, 0.07, -1, -0.07, 0.87],
    [-0.02, 0.08, 0.19, 0.48, -0.85, -0.13, 0.37],
    [-0.04, 0.04, 0.16, 0.85, -0.46, -0.15, 0],
    [-0.05, 0.02, 0.15, 1, -0.07, -0.09, 0],
    READY,
]
RAISE = [READY, [-0.04, 0.04, 0.16, 0.76, 0.62, 0.03, 0], ALERT, ALERT]
PREPARE = [
    ALERT,
    [-0.04, 0.06, 0.18, -0.21, 1, 0.07, 0],
    [-0.08, 0.08, 0.18, -0.22, 1, 0, 0],
    GUARD,
    GUARD,
    GUARD,
]
ACTIONS = {
    "WaitingUprightBored": [REST],
    "WaitingUprightBoredRandom": [REST],
    "TransitionWaitingUprightBoredWaitingUpright": LIFT,
    "TransitionWaitingUprightWaitingUprightBored": LIFT[::-1],
    "TransitionWaitingUprightWaitingAlerted": RAISE,
    "TransitionWaitingAlertedWaitingUpright": RAISE[::-1],
    "TransitionRaisingSword": PREPARE,
    "TransitionLoweringSword": PREPARE[::-1],
    "TransitionWaitingSwordParryingSword": [
        GUARD,
        [-0.08, 0.19, 0.18, 0.84, 0.42, 0.33, 0],
        PARRY,
    ],
    "TransitionParryingSwordWaitingSword": [PARRY, GUARD],
    "ParryingSword": [PARRY],
    "TransitionWaitingSwordMenacing": [
        GUARD,
        [-0.07, 0.05, 0.18, 0.75, 0.32, 0.58, 0],
        MENACE,
    ],
    "TransitionMenacingWaitingSword": [
        MENACE,
        [-0.07, 0.05, 0.18, 0.75, 0.32, 0.58, 0],
        GUARD,
    ],
    "Menacing": [MENACE],
    "Sitting": [SITTING],
    "TransitionWaitingUprightSitting": [READY, SITTING],
    "TransitionSittingWaitingUpright": [SITTING, READY],
    "TransitionWaitingAlertedWaitingUprightOfficer": [ALERT],
}
for action in (
    "WaitingUpright",
    "WalkingUpright",
    "WalkingStairs",
    "Turning",
    "LookingLeft",
    "LookingRight",
):
    ACTIONS[action] = [READY]
    ACTIONS[action.replace("Upright", "") + "Alerted"] = [ALERT]
for action in (
    "WaitingSword",
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
):
    ACTIONS[action] = [GUARD]
ACTIONS["RunningUpright"] = [RUN]
for state, base in (("Upright", READY), ("Alerted", ALERT)):
    for start, end in (
        ("Waiting", "Walking"),
        ("Walking", "Waiting"),
        ("Waiting", "Running"),
        ("Running", "Waiting"),
        ("Running", "Walking"),
        ("Walking", "Running"),
    ):
        path = [RUN if part == "Running" else base for part in (start, end)]
        ACTIONS[f"Transition{start}{state}{end}{state}"] = path


# The two-handed weapon mesh extends from its grip to 0.614 body heights.
TIP = 0.614
REACH = 0.66


def sword_pose(hip, H, name, k, count):
    path = np.array(ACTIONS[name])
    t = k * (len(path) - 1) / max(1, count - 1)
    j = int(t)
    pose = path[j] + (t - j) * (path[min(j + 1, len(path) - 1)] - path[j])
    grip = hip + pose[:3] * H
    blade = unit(pose[3:6])
    # Keep one blade length throughout the draw. Pin the tip while resting.
    grip[1] += pose[6] * (-REACH * H * blade[1] - grip[1])
    cross = unit(np.cross(blade, [0, 0, 1]))
    basis = np.column_stack([cross, blade, np.cross(cross, blade)])
    return grip, basis, pose[6]


def pose_at(m, M, bind, H, name, k, count):
    grip, basis, rest = sword_pose(M[m.names["Hips"], :3, 3], H, name, k, count)
    blade = basis[:, 1]
    node = m.names["Sword"]
    result = {
        (node, "translation"): grip,
        (node, "rotation"): basis,
        (node, "scale"): [1, REACH / TIP, 1],
    }
    for sign, side in ((1, "Left"), (-1, "Right")):
        palm = grip + H * sign * (0.041 * blade + [0.019, 0, 0])
        pole = np.array([sign * (0.54 + 0.7 * rest), -0.94 + 0.94 * rest, -0.44])
        result.update(arm_pose(m, M, bind, H, side, palm, pole))
    return result


def anchor_seat(out, who):
    """Refit the seated sprite anchor after replacing the contact pass images."""
    from carryfit import iou, native
    from roster import source

    bank = source(who)
    profile = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    root = out / "banks" / f"Cast {who}.rhs.d"
    path = root / "patch.json"
    patch = json.loads(path.read_bytes())
    rows = patch["Sitting"]
    source_rows = sorted(
        [r for r in profile["rows"] if r["action"] == "Sitting"],
        key=lambda r: r["direction"],
    )
    pairs = [
        (native(bank, profile, a, 0), native(root, profile, b, 0))
        for a, b in zip(source_rows, rows, strict=True)
    ]

    def score(y):
        return np.mean([iou(a, b, (0, y)) for a, b in pairs])

    offset = max(range(-10, 11), key=score)
    for row in rows:
        for frame in row["frames"]:
            frame["offset_y"] += offset
    path.write_text(json.dumps(patch))
    print(who, "Seated anchor", offset, score(offset), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--models", type=Path, default=Path("models"))
    p.add_argument("--out", type=Path, default=Path("sword"))
    p.add_argument("--grades", nargs="+", type=int, choices=range(6), default=range(6))
    args = p.parse_args()
    if args.models.resolve() == (args.out / "models").resolve():
        p.error("Use a separate output directory")
    for grade in args.grades:
        who = f"Soldier B{grade:02d}"
        fit(
            args.models,
            args.out,
            who,
            tuple(ACTIONS),
            "sword",
            pose_at,
        )
        anchor_seat(args.out, who)

"""Fit palm contacts to staff and polearm sweeps across the sixteen views."""

import numpy as np
from batches import height
from motion_robin import _cloud, _register
from refine_guards import setup
from refine_robin import _world
from repair_guards import VIEWER, embedded_frames, fit
from repair_robin import _pose, _reach, _unit
from repair_staff import images, silver
from scipy.spatial.transform import Rotation

DRAW = {"TransitionRaisingSword", "TransitionLoweringSword"}
FALL = {"FallingBackSword", "FallingBackUpright", "DyingSword", "DyingUpright"}
PARRY = "ParryingLeftSmalltalk"


def select(bank, actions):
    guard = bank.startswith(("Guard A", "Guard B"))
    if not guard and bank not in ("MerryManStaff", "LittleJohn", "Friar Tuck"):
        return set(), repair, ()
    wanted = DRAW | {"StandingUpSword"}
    if guard:
        wanted |= FALL | {"StandingUp"}
    if bank == "Friar Tuck":
        wanted.add(PARRY)
    if bank == "MerryManStaff":
        wanted |= {
            "StandingUp",
            "StrikingRoundLeftSword",
            "StrikingSemiroundLeftSword",
            "StrikingRoundRightSword",
            "StrikingSemiroundRightSword",
        }
    return wanted & set(actions), repair, ()


def offset(world, side, center, axis, px):
    """Slide the grip along the shaft into the shoulder's reach sphere."""
    shoulder, elbow, wrist = [
        world[side + s][:3, 3] * px for s in ("Arm", "ForeArm", "Hand")
    ]
    reach = (
        np.linalg.norm(elbow - shoulder) + np.linalg.norm(wrist - elbow) + 0.048 * px
    )
    proj = (shoulder - center) @ axis
    radius = np.sqrt(
        max(0, reach**2 - np.linalg.norm(shoulder - center - proj * axis) ** 2)
    )
    return np.clip((wrist - center) @ axis, proj - radius, proj + radius)


def repair(bank, clip, actor, tracks, original):
    name = clip.name
    n = len(clip.extras["frames"])
    key = clip.extras["actionId"]
    px = height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])
    data = setup(actor)
    frames = embedded_frames(VIEWER, bank, key)
    weapon = {"Friar Tuck": "Mace", "LittleJohn": "Staff"}.get(bank, "Pole")
    if (weapon, "scale") not in tracks:
        return
    for k in range(n):
        if not tracks[weapon, "scale"][k].any():
            continue
        step = n - 1 - k if name == "TransitionLoweringSword" else k
        # His free arm is still low on the penultimate draw key. Retain
        # that reach on the corresponding reverse key as well.
        if bank == "LittleJohn" and name in DRAW and step in (0, n - 2):
            continue
        body, _ = _cloud(bank, key, k)
        if len(body) > 100:
            _register(actor, tracks, k, body, data, px, True)
        world = _world(actor, tracks, k)
        center = tracks[weapon, "translation"][k] * px
        axis = Rotation.from_quat(tracks[weapon, "rotation"][k]).as_matrix()[:, 1]
        if weapon == "Mace":
            tip = silver(list(images(bank, name, k)))
            if name == PARRY and k in (3, 4):
                center = np.array([-4, 31, 16])
                axis = _unit(np.array([1.0, -0.15, -0.3]))
            elif tip is not None:
                axis = _unit(tip - center)
                center = tip - 9 * axis
            palm = _reach("Right", center / px, world, tracks, k)
            _pose(tracks, weapon, k, palm, axis)
            continue
        if bank.startswith("Guard B") or bank == "MerryManStaff":
            line = fit([row[k] for row in frames[:16]], False)
            if line and 58 < line[2] < 71:
                c, d, *_ = line
                if d @ axis < 0:
                    d = -d
                if d @ axis > 0.75:
                    axis = d
                    center = c - (5 if bank.startswith("Guard") else 0) * d
        if name in FALL and k >= 5:
            _pose(tracks, weapon, k, center / px, axis)
            continue
        both = (
            name.startswith("Striking")
            or (name in DRAW and (bank != "LittleJohn" or step >= n - 2))
            or (
                name == "StandingUpSword"
                and k >= (3 if bank == "LittleJohn" else n - 2)
            )
        )
        sides = (
            ("Left", "Right")
            if both
            else ("Left" if bank.startswith("Guard B") else "Right",)
        )
        grips = [np.clip(offset(world, s, center, axis, px), -21, 25) for s in sides]
        if both and abs(grips[0] - grips[1]) < 7:
            order = 1 if grips[0] >= grips[1] else -1
            grips = np.mean(grips) + np.array([3.5, -3.5]) * order
        # Translate only when sliding cannot satisfy both grips.
        for _ in range(4):
            errors = []
            for side, g in zip(sides, grips):
                target = center + g * axis
                errors.append(_reach(side, target / px, world, tracks, k) * px - target)
            delta = max(errors, key=np.linalg.norm)
            if np.linalg.norm(delta) < 0.05:
                break
            center = center + delta
        _pose(tracks, weapon, k, center / px, axis)

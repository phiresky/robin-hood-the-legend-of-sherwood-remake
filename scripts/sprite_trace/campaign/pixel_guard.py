"""Reject clips that acquire a broken grip, abrupt motion or a bad seam.

Run from a campaign workspace with this directory and the repository on
PYTHONPATH. Works directly on two GLBs, independently of the bake or ledger.
All distances below are measured in native sprite pixels.
"""

import sys
from pathlib import Path

import numpy as np

# weapon_audit is also a standalone campaign script.
if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.sprite_trace.campaign import temporal_audit
from scripts.third_person.actors import Model, animation

import archer_contacts
import forest_bow_path
import town_contacts
import weapon_audit


def forest_limb(pose):
    """Bow-local support point in sprite pixels, indexed by equip pose."""
    u = np.interp(pose, np.arange(10), [0, 0, .77, .68, .38, .16, 0, 0, 0, 0])
    return np.stack([0 * u, 21.42 * u, -8.19 * u**2], axis=-1)


def forest_bow_grip(action, bow, hand, closed, px):
    """Follow the left hand along the curved limb during the overhand catch."""
    if action not in forest_bow_path.ORDER:
        raise ValueError(action)
    poses = np.asarray(forest_bow_path.ORDER[action])
    if len(bow) != len(poses):
        raise ValueError("Unexpected bow equip timing")
    offset = forest_limb(poses)
    center = bow[:, :3, 3] * px + np.einsum("nij,nj->ni", bow[:, :3, :3], offset)
    gap = np.linalg.norm(center - hand, axis=1)
    return closed & bow[:, :3, :3].any(axis=(1, 2)), gap


def _links(model, world, names, px):
    """Positions relative to assembly axes, independent of world motion."""
    links = {}
    for i in model.props:
        child = model.nodes[i]["name"]
        if child in ("Chain", "FlailHead") or child.startswith("FlailLink"):
            parent = "Flail"
        elif "string" in child.lower() or child in ("Arrow", "Crossbow bolt"):
            parent = "Bow" if "Bow" in names else "Crossbow"
        else:
            continue
        if parent not in names:
            continue
        base = world[:, names[parent]]
        axis = base[:, :3, :3]
        visible = axis.any(axis=(1, 2)) & world[:, i, :3, :3].any(axis=(1, 2))
        unit = axis / np.maximum(np.linalg.norm(axis, axis=1, keepdims=True), 1e-8)
        delta = (world[:, i, :3, 3] - base[:, :3, 3]) * px
        links[child] = (visible, np.einsum("ni,nij->nj", delta, unit))
    return links


def town_seated(sword, scabbard):
    """RobinTown's holstered blade points back down the sheath from the hilt."""
    axis = scabbard[:, :3, 1]
    belt = scabbard[:, :3, 3]
    hilt = sword[:, :3, 3]
    # The seated hilt is 0.1181 model units beyond the belt attachment.
    # Require the sheath to be at the hip as well as aligned with the blade.
    return (
        (np.linalg.norm(axis, axis=1) > 0.99)
        & (np.linalg.norm(sword[:, :3, 1] + axis, axis=1) < 0.002)
        & (np.linalg.norm(hilt - belt - 0.1181 * axis, axis=1) < 0.002)
    )


def town_sheathed(sword, scabbard, hips):
    return town_seated(sword, scabbard) & (
        np.linalg.norm(scabbard[:, :3, 3] - hips[:, :3, 3], axis=1) < 0.27
    )


def town_reference(weapon, reference, trial, before, after):
    """Distinguish a belt correction from sheathing a drawn blade."""
    shown, gap, stored, ends = reference
    if weapon == "Sword":
        # A previously displaced sheath may return to the belt only with
        # the same blade seated in it at both ends of the correction.
        return shown, gap, stored | (before["seated"] & trial[2]), ends
    if weapon == "Bow":
        # The right hand passes the bow while swinging a sword. Only
        # discount that proximity if the bow stayed put and the right
        # hand is now closed on the drawn sword.
        passing = (
            after["sword_grip"]
            & ~before["seated"]
            & np.all(before["bow"] == after["bow"], axis=(1, 2))
        )
        gap = gap.copy()
        gap[passing, 0] = trial[1][passing, 0]
    return shown, gap, stored, ends


def _snapshot(path, bank, bow_checks=None, town=None):
    rows = {r["action"]: r for r in temporal_audit.audit(path)}
    model = Model(path)
    actions = {
        c["name"]: {"id": c["extras"]["actionId"], "poses": len(c["extras"]["frames"])}
        for c in model.doc["animations"]
    }
    ranges, _, world = animation(model, actions)
    spans = {a: ranges[v["id"]] for a, v in actions.items()}
    names = {n["name"]: i for i, n in enumerate(model.nodes)}
    px = weapon_audit.scale(model, bank)
    xyz = world[:, :, :3, 3] * px
    wrists = xyz[:, [names[s + "Hand"] for s in ("Right", "Left")]]
    axis = wrists - xyz[:, [names[s + "ForeArm"] for s in ("Right", "Left")]]
    palms = wrists + 1.8 * axis / np.maximum(
        np.linalg.norm(axis, axis=2, keepdims=True), 1e-6
    )
    torso = xyz[
        :, [names[s] for s in ("Hips", "Spine02", "LeftShoulder", "RightShoulder")]
    ]
    props = {}
    for i in model.props:
        name = model.nodes[i]["name"]
        if name not in weapon_audit.WEAPONS and "arrow" not in name.lower():
            continue
        matrix = world[:, i, :3, :3]
        visible = matrix.any(axis=(1, 2))
        points = (
            weapon_audit.geometry(model, i) @ matrix.transpose(0, 2, 1) * px
            + xyz[:, i, None]
        )
        # Distances to both hands, not just the closest one. A loose
        # supporting hand otherwise goes unnoticed on a long haft.
        contact = palms
        if name == "Crossbow" and "RightGrasp" in names and "LeftGrasp" in names:
            contact = xyz[:, [names["RightGrasp"], names["LeftGrasp"]]]
        heater = name == "Shield" and bank.startswith("Soldier A")
        finger_grip = (
            heater
            or (bank == "RobinHood" and name == "Staff")
            or (bank.startswith("Archer") and name in ("Bow", "ExtractionArrow"))
            or name in ("Pole", "Sword")
            or (name == "ExtractionArrow" and bank.startswith("Soldier B"))
        )
        if finger_grip and "RightCurl1" in names and "LeftCurl1" in names:
            # The grip center only describes a closed hand. On release the
            # wrist-to-palm estimate still tracks the extended hand.
            contact = palms.copy()
            for column, side in enumerate(("Right", "Left")):
                joint = world[:, names[side + "Curl1"], :3, :3]
                hand = world[:, names[side + "Hand"], :3, :3]
                closed = np.trace(np.linalg.solve(hand, joint), axis1=1, axis2=2) < 2.8
                contact[closed, column] = xyz[closed, names[side + "Grasp"]]
                if heater and side == "Left":
                    from shield_fit import GRIP

                    # Measure the closed palm against the handle behind the board.
                    # Open hands retain the original broad contact segment.
                    handle = xyz[closed, i] + matrix[closed] @ GRIP
                    points[closed, 3:5] = handle[:, None]
        lo, hi = points[:, 3:4], points[:, 4:5]
        shaft = hi - lo
        along = np.sum((contact - lo) * shaft, axis=2, keepdims=True) / np.maximum(
            np.sum(shaft**2, axis=2, keepdims=True), 1e-8
        )
        gaps = np.linalg.norm(lo + np.clip(along, 0, 1) * shaft - contact, axis=2)
        if bank == "RobinHood" and name == "Bow" and "Quiver mount" in names:
            for action, order in forest_bow_path.ORDER.items():
                if action not in spans:
                    continue
                span = spans[action]
                clip = next(c for c in model.doc["animations"] if c["name"] == action)
                channels = {
                    (model.nodes[c["target"]["node"]]["name"], c["target"]["path"])
                    for c in clip["channels"]
                }
                if forest_bow_path.articulated(channels):
                    held, gap = forest_bow_path.contacts(world[span], names, order, px)
                    gaps[span] = np.where(held, gap, gaps[span])
                    continue
                joint = world[span, names["LeftCurl1"], :3, :3]
                hand = world[span, names["LeftHand"], :3, :3]
                closed = np.trace(np.linalg.solve(hand, joint), axis1=1, axis2=2) < 2.8
                held, gap = forest_bow_grip(
                    action, world[span, i], xyz[span, names["LeftGrasp"]], closed, px
                )
                gaps[span, 1][held] = gap[held]
        stowed = np.min(np.linalg.norm(torso - points[:, 2:3], axis=2), axis=1) < 10
        if bank == "RobinTown" and name == "Sword":
            stowed = town_sheathed(
                world[:, i], world[:, names["Scabbard"]], world[:, names["Hips"]]
            )
        props[name] = (visible, gaps, stowed, points[:, :2])
    if bank == "RobinTown" and town is not None:
        sword = world[:, names["Sword"]]
        town["seated"] = town_seated(sword, world[:, names["Scabbard"]])
        town["bow"] = world[:, names["Bow"]]
        town["sword_grip"] = np.zeros(len(world), bool)
        if "RightCurl1" in names:
            curl = np.linalg.solve(
                world[:, names["RightHand"], :3, :3],
                world[:, names["RightCurl1"], :3, :3],
            )
            town["sword_grip"] = (
                props["Sword"][0]
                & ~town["seated"]
                & (np.trace(curl, axis1=1, axis2=2) < 2.8)
                & (np.linalg.norm(xyz[:, names["RightGrasp"]] - xyz[:, names["Sword"]], axis=1) < 0.5)
            )
    if "Handle" in names:
        # The mounted weapon and reins are skinned bones.
        for name, hand in (("Handle", 0), ("Rein1_5", 1)):
            base = xyz[:, names[name]]
            end = xyz[:, names["Chain" if hand == 0 else "Rein-1_5"]]
            gaps = np.linalg.norm(base - wrists[:, hand], axis=1, keepdims=True)
            visible = np.ones(len(base), bool)
            props[name] = (visible, gaps, ~visible, np.stack((base, end), axis=1))
    inputs = {c["name"]: c["extras"] for c in model.doc["animations"]}
    if bow_checks is not None and bank == "RobinTown" and all(
        node in names for node in ("Bow", "Arrow", "Upper string", "Lower string")
    ):
        for name in inputs.keys() & (town_contacts.ACTIONS | town_contacts.PLAIN):
            bow_checks[name] = town_contacts.contacts(
                name, inputs[name].get("actionDone"), world[spans[name]], names, px
            )
    if bow_checks is not None and bank.startswith("Archer") and all(
        node in names for node in ("Bow", "Arrow", "Upper string", "Lower string")
    ):
        for name in inputs.keys() & archer_contacts.SOURCES.keys():
            bow_checks[name] = archer_contacts.contacts(
                name, inputs[name].get("actionDone"), world[spans[name]], names, px
            )
        for name in inputs.keys() & archer_contacts.LOOK_KEYS.keys():
            bow_checks[name] = archer_contacts.lookout_contacts(
                name, world[spans[name]], names, px
            )
        for name in inputs.keys() & archer_contacts.HOLDS.keys():
            bow_checks[name] = archer_contacts.running_contacts(
                name, world[spans[name]], names, px
            )
    # Keep rotations too. A wrist can flip without moving the wrist joint.
    markers = world[:, model.skin["joints"], :3].copy()
    markers[:, :, :, 3] *= px
    return (
        rows,
        spans,
        inputs,
        markers,
        props,
        _links(model, world, names, px),
        xyz[:, names["Hips"]],
    )


def _temporal(old, new):
    for key, limit, tolerance in (
        ("drift_px", 10, 0.1),
        ("mean_drift_px", 2, 0.5),
        ("max_deg", 150, 0.1),
        ("max_deg_per_tick", 90, 5),
        ("loop_relative_px", 10, 0.1),
        ("loop_px", 12, 1),
        ("loop_deg", 100, 5),
    ):
        a, b = old.get(key) or 0, new.get(key) or 0
        if b > max(limit, a + tolerance):
            return f"{key} {a:.2f} -> {b:.2f}"


# Verify the stirrup path when a fast swing exceeds the generic speed bound.
GESTURE_TIPS = {
    "Pointing": np.array(
        [
            [-7, 27, 27],
            [15, 27, 18],
            [16, 26, 18],
            [16, 26, 18],
            [15, 27, 18],
            [-7, 27, 27],
        ]
    ),
    "Special": np.tile([-7, 0, 9], (12, 1)),
    "TransitionWaitingUprightSpecial": np.array(
        [[14, 26, 20], [-4, 14, 18]] + [[-7, 0, 9]] * 7
    ),
}
GESTURE_TIPS["TransitionSpecialWaitingUpright"] = GESTURE_TIPS[
    "TransitionWaitingUprightSpecial"
][::-1]
GESTURE_BUTTS = {
    "Pointing": np.array(
        [
            [-11, 30, -2],
            [-11, 30, 1],
            [-10, 31, 2],
            [-10, 31, 2],
            [-11, 30, 1],
            [-11, 30, -2],
        ]
    ),
    "Special": np.tile([-4, 31, 9], (12, 1)),
    "TransitionWaitingUprightSpecial": np.array(
        [[-10, 32, 1], [-8, 35, -6]] + [[-4, 31, 9]] * 7
    ),
}
GESTURE_BUTTS["TransitionSpecialWaitingUpright"] = GESTURE_BUTTS[
    "TransitionWaitingUprightSpecial"
][::-1]
ALERT_RELEASES = {
    "LookingRightAlerted": (0,) * 5,
    "Pointing": (0, 4, 8, 8, 4, 0),
    "Special": (11,) * 12,
    "TransitionWaitingUprightSpecial": (0, 0, 0, 5, 5, 5, 8, 10, 11),
    "TransitionSpecialWaitingUpright": (11, 10, 8, 5, 5, 5, 0, 0, 0),
    "TransitionWaitingUprightWaitingAlerted": (0, 4, 9, 4, 0, 0),
    "TransitionWaitingAlertedWaitingUpright": (0, 0, 0, 0, 7, 16, 0, 0, 0),
}


# A fast first key moves the butt from shoulder height to below the knee.
# Require both measured endpoints and the right-hand release throughout.
# Rows give butt, stirrup and minimum separation of the free hand.
_PICKUP = [
    ((-12, 30, -5), (-7, 27, 26), 0),
    ((-1, 5, 1), (12, 25, 27), 7),
    ((3, 24, -14), (22, 11, 12), 23),
    ((3, 24, -14), (22, 11, 12), 23),
    ((2, 25, -18), (20, 14, 9), 17),
    ((10, 18, -19), (17, 21, 14), 13),
    ((15, 15, -19), (13, 24, 14), 14),
    ((15, 13, -16), (14, 27, 16), 16),
    ((14, 11, -12), (14, 30, 16), 19),
    ((13, 10, -8), (14, 33, 17), 13),
    ((6, 18, -13), (19, 17, 19), 11),
]
for _action, _keys in (
    ("DrinkingAle", range(10)),
    ("Searching", (0, 1, 2, 3, 2, 10, 0)),
    ("WakingUp", (0, 1, 3, 2, 3, 2, 10, 0)),
):
    GESTURE_BUTTS[_action] = np.array([_PICKUP[k][0] for k in _keys])
    GESTURE_TIPS[_action] = np.array([_PICKUP[k][1] for k in _keys])
    ALERT_RELEASES[_action] = tuple(_PICKUP[k][2] for k in _keys)


def alert_contacts(action, shown, gaps):
    minimum = np.array(ALERT_RELEASES[action])
    if len(minimum) != len(shown) or not shown.all():
        return False
    maximum = np.where(minimum == 0, 2, minimum + 10)
    right, left = gaps.T
    support = left <= 2
    # The left hand changes position when the stirrup touches the ground.
    # The right hand holds through that key, then releases to gesture.
    if action in ("TransitionWaitingUprightSpecial", "TransitionSpecialWaitingUpright"):
        handoff = 2 if action.startswith("TransitionWaiting") else -3
        support[handoff] = 4 <= left[handoff] <= 8
    return np.all(support) and np.all((minimum <= right) & (right <= maximum))


# The alerted ladder entry pivots from a level two-handed hold to the
# same upright spear seen in the crouched descent. Track the material
# ends separately so swapping them cannot masquerade as a slower turn.
LADDER_ENTRY = np.array([
    [[-8, 28, -21], [-5, 30, 45]],
    [[17, -2, 27], [0, 58, 4]],
    [[44, 8, 21], [-19, 28, 23]],
])


HIT_SWING = np.array([
    [[-6, 19, -29], [-17, 38, 34]],
    [[-3, 25, -35], [-22, 32, 28]],
    [[-8, 37, 41], [34, 31, -10]],
    [[-8, 31, 33], [36, 42, -16]],
    [[-8, 31, 33], [36, 42, -16]],
    [[-23, 29, 8], [38, 46, 23]],
    [[-19, 26, -3], [22, 42, 46]],
])


# Guard A has a longer shaft and a different two-handed swing. Endpoints
# come from fitting the asymmetric blade and collar across all 16 views.
HALBERD_SWING = np.array([
    [[-17, 23, -38], [-8, 37, 45]],
    [[-29, 22, -31], [6, 41, 43]],
    [[-17, 38, 55], [33, 30, -12]],
    [[-19, 40, 46], [37, 32, -17]],
    [[-19, 41, 46], [37, 32, -17]],
    [[-41, 33, 0], [37, 34, 31]],
    [[-31, 22, -20], [18, 37, 47]],
])


LADDER_EXIT = "TransitionClimbingLadderUpWaitingUprightAlerted"


def climbs_with_spear(action, active, gaps):
    """The right arm reaches for rungs while the left holds the spear."""
    if action not in (
        "ClimbingLadderUp",
        "ClimbingLadderUpAlerted",
        "ClimbingLadderDown",
        "ClimbingLadderDownAlerted",
    ):
        return False
    # The right palm passes below the shaft, reaching its greatest
    # separation halfway through the cycle. Descent reverses the poses.
    right = gaps[:, 0] if "Up" in action else gaps[::-1, 0]
    return (
        len(active) == 12
        and active.all()
        and np.all(gaps[:, 1] <= 1)
        and np.all((right >= 3) & (right <= 17))
        and np.all(right[4:8] >= 9)
        and np.all(right[:4] <= 9)
        and np.all(right[8:] <= 9)
    )


def spear_trace(action, active, gaps, ends, swing=HIT_SWING):
    if not active.all() or not np.all(gaps[:, 1] <= 2):
        return False
    if action == LADDER_EXIT and len(active) == 8:
        return (
            gaps[-1, 0] <= 2
            and np.all(gaps[:-1, 0] >= 6)
            and np.all(np.linalg.norm(ends[-3:] - LADDER_ENTRY[::-1], axis=2) <= 3)
        )
    if (
        action == "TransitionWaitingUprightClimbingLadderDownAlerted"
        and len(active) == 9
    ):
        return (
            gaps[0, 0] <= 2
            and np.all(gaps[1:, 0] >= 6)
            and np.all(np.linalg.norm(ends[:3] - LADDER_ENTRY, axis=2) <= 3)
        )
    if action == "Hitting" and len(active) == 7:
        return np.all(gaps[:, 0] <= 2) and np.all(
            np.linalg.norm(ends - swing, axis=2) <= 3
        )
    return False


# The same three released-hand poses recur in multiple transitions.
# Each tuple gives the exact key count and the half-open release window.
SPEAR_RELEASES = {
    "TransitionRaisingSword": (4, 2, 3),
    "TransitionLoweringSword": (4, 1, 2),
    "TransitionWaitingUprightWaitingAlerted": (6, 0, 5),
    "TransitionWaitingAlertedWaitingUpright": (10, 2, 10),
    "TransitionWaitingAlertedWaitingUprightOfficer": (4, 2, 4),
    "TransitionWalkingAlertedRunningAlerted": (2, 0, 2),
    "TransitionWaitingAlertedRunningAlerted": (2, 0, 2),
    "TransitionRunningAlertedWalkingAlerted": (3, 1, 2),
    "TransitionRunningAlertedWaitingAlerted": (7, 4, 6),
}


def spear_release(action, active, gaps):
    count, start, end = SPEAR_RELEASES[action]
    return (
        len(active) == count
        and active.all()
        and np.all(gaps[:, 1] <= 2)
        and np.all(gaps[:start, 0] <= 2)
        and np.all(gaps[start:end, 0] >= 6)
        and np.all(gaps[end:, 0] <= 2)
    )


HALBERD_RELEASE = {
    "TransitionRunningAlertedWalkingAlerted": (False, True, False),
    "BeingLiftedLittleJohn": (False, False, True, False, True),
    "BeingCarriedLittleJohn": (True,),
    "BeingDroppedLittleJohn": (True, False, True, False, False),
}


def halberd_release(action, active, gaps):
    free = np.asarray(HALBERD_RELEASE[action])
    reach = 19 if action == "TransitionRunningAlertedWalkingAlerted" else 14
    return (
        len(active) == len(free)
        and active.all()
        and np.all(gaps[:, 0] <= 2)
        and np.all(gaps[~free, 1] <= 2)
        and np.all((gaps[free, 1] >= 6) & (gaps[free, 1] <= reach))
    )


LEAN_KEYS = {
    "TransitionWaitingAlertedLeaningOut": 4,
    "LeaningOut": 6,
    "TransitionLeaningOutWaitingAlerted": 4,
}


def halberd_lean(action, active, gaps):
    # The free hand moves from the hip to the brow, clear of the pole.
    return (
        len(active) == LEAN_KEYS.get(action)
        and active.all()
        and np.all(gaps[:, 0] <= 2)
        and np.all((gaps[:, 1] >= 15) & (gaps[:, 1] <= 26))
    )


def charge_release(active, gaps, family="Guard A"):
    # The spear's right hand swings clear for two keys. The halberd's
    # left hand crosses the other hand on the third key only.
    if family == "Guard B":
        return (
            len(active) == 10
            and active.all()
            and np.all(gaps[:, 1] <= 2)
            and np.all(np.delete(gaps[:, 0], [2, 3]) <= 2)
            and np.all((gaps[2:4, 0] >= 6) & (gaps[2:4, 0] <= 15))
        )
    return (
        family == "Guard A"
        and len(active) == 10
        and active.all()
        and np.all(gaps[:, 0] <= 2)
        and np.all(np.delete(gaps[:, 1], 2) <= 2)
        and 6 <= gaps[2, 1] <= 14
    )


# Butt and stirrup triangulated from the floor and first two rising sprites.
# The large opening sweep crosses the body while the left palm stays planted.
RISE_ENDS = np.array([
    [[-19.1, 1.3, -2.8], [8.7, 14.7, -8.6]],
    [[-9.9, 7.5, -4.2], [-8.5, 28.5, 19.2]],
    [[-8.2, 11.8, 0.3], [-2.5, 19.4, 30.3]],
])


# Little John lifts the passenger with both of the passenger's hands on
# the stock. The support hand then opens and hangs beside the carrier.
CARRY_ENDS = np.array(
    [
        [[-36, 17, -3], [-8, 31, 1]],
        [[-20, 35, 8], [4, 55, 3]],
        [[-21, 39, 25], [9, 30, 22]],
        [[-22, 41, 18], [5, 24, 18]],
        [[-23, 47, 3], [-2, 26, 13]],
    ]
)
CARRY_POSES = {
    "BeingLiftedLittleJohn": (0, 1, 2, 3, 4),
    "BeingCarriedLittleJohn": (4,),
    "BeingDroppedLittleJohn": (4, 3, 2, 1, 0),
}


def stock_release(action, active, gaps, ends):
    keys = list(CARRY_POSES[action])
    low = np.array([0, 0, 0, 5, 11])[keys]
    high = np.array([2, 2, 2, 10, 17])[keys]
    return (
        len(active) == len(keys)
        and active.all()
        and np.all(gaps[:, 0] <= 2)
        and np.all((low <= gaps[:, 1]) & (gaps[:, 1] <= high))
        and np.all(np.linalg.norm(ends - CARRY_ENDS[keys], axis=2) <= 2.5)
    )


def struggle_grips(active, gaps, ends):
    # Both hands, then the right hand alone. The left catches the stock
    # on the same poses used in the transition into the alerted stance.
    if len(active) != 12 or not active.all():
        return False
    lo = np.array(
        [[0, 0]] * 3 + [[0, d] for d in (7, 9, 12, 12, 15, 16, 16)] + [[8, 0], [4, 0]]
    )
    hi = np.where(lo == 0, 2, lo + 7)
    tips = [
        [5, 38, 10],
        [4, 42, 6],
        [3, 44, 6],
        [2, 47, 6],
        [1, 49, 9],
        [-1, 45, 16],
        [0, 28, 25],
        [18, 34, 19],
        [15, 30, 19],
    ]
    return np.all((lo <= gaps) & (gaps <= hi)) and np.all(
        np.linalg.norm(ends[3:, 1] - tips, axis=1) < 3
    )


# Distances in native pixels from the open palm to the spear. The three
# interactions share the initial reach, but differ in their return timing.
GROUND_REACH = {
    "Searching": (0, 1, 2, 3, 3, 2, 1),
    "WakingUp": (0, 1, 2, 3, 2, 3, 4, 0),
    "TakingNet": (0, 1, 2, 2, 3, 4, 4),
}


def spear_reach(action, visible, gaps):
    path = GROUND_REACH[action]
    if len(visible) != len(path) or not np.all(visible):
        return False
    expected = np.array([0, 18, 27, 23, 17])[list(path)]
    # The right grip stays on the shaft throughout. The left releases
    # after the first key and closes again only at the end of waking.
    tolerance = np.where(expected == 0, 1, 3)
    return np.all(gaps[:, 0] <= 1) and np.all(abs(gaps[:, 1] - expected) <= tolerance)


def sword_extraction(action, visible, gaps):
    """The right hand holds the sword while the left plucks out the arrow."""
    length = {"ExtractingArrowUpright": 10, "ExtractingArrowSword": 12}.get(action)
    if len(visible) != length or not visible.all() or gaps.shape != (length, 2):
        return False
    return (
        np.all(gaps[:, 0] <= 1)
        and np.all(gaps[:5, 1] >= 16)
        and np.all(gaps[5:9, 1] >= 6)
        and np.all(gaps[9:, 1] <= 1)
    )


def left_sword_hold(action, visible, gaps):
    """The right arm punches or swats while the left keeps the sword."""
    length = {"Hitting": 8, "GettingFreeFromWasp": 6}.get(action)
    if len(visible) != length or not visible.all() or gaps.shape != (length, 2):
        return False
    return (
        np.all(gaps[:, 1] <= 1)
        and np.all(gaps[:6, 0] > 6)
        and np.all(gaps[6:, 0] <= 1)
    )


def arrow_pull(action, visible, gaps):
    """The shaft stays lodged during the recoil, then moves with the left palm."""
    length = {"ExtractingArrowUpright": 10, "ExtractingArrowSword": 12}.get(action)
    if len(visible) != length or gaps.shape != (length, 2):
        return False
    return (
        visible[:9].all()
        and not visible[9:].any()
        and np.all(gaps[5:9, 1] < 1)
        and np.all(gaps[:5, 1] > 4)
    )


def _contact(bank, name, old, new, start, end, ticks, *, action=None, lookout=False):
    visible, gap, stow, tips = old
    if new is None:
        return f"missing {name}" if visible.any() else None
    shown, after, stored, ends = new
    lost = visible & ~shown
    if lost.any():
        return f"{name} vanished at {lost.argmax()}"
    live = visible & shown
    if not live.any():
        return None
    if name == "ExtractionArrow" and bank.startswith("Soldier B"):
        if arrow_pull(action, shown, after):
            return None
        if arrow_pull(action, visible, gap):
            return "Arrow missed the left hand during extraction"
    both = (
        name in ("Staff", "Pole", "Axe", "Crossbow")
        or name == "Sword"
        and bank.startswith("Soldier B")
    )
    if bank.startswith("Soldier A") and name in ("Shield", "Sword"):
        # The shield hand passes close to the sheathed sword during a stride.
        # Only the hand assigned to each prop can establish or lose its grip.
        column = int(name == "Shield")
        gap = gap[:, column : column + 1]
        after = after[:, column : column + 1]
    elif not both:
        gap = gap.min(axis=1, keepdims=True)
        after = after.min(axis=1, keepdims=True)
    # A packed bow and a released arrow need not stay near the wrist.
    # Preserve the old hold when it existed, including the second hand.
    held = gap <= 4
    failed = live[:, None] & held & (after > 4) & (after - gap > 0.5)
    worsening = (
        live[:, None]
        & ~(stow | stored)[:, None]
        & (gap > 4)
        & (gap < 7)
        & (after - gap > 2)
    )
    if "arrow" not in name.lower():
        failed |= worsening
    if (
        bank == "RobinHood"
        and name == "Staff"
        and action == "ExtractingArrowBow"
        and len(stored) == 10
        and shown.all()
        and stored.all()
    ):
        # The free hand brushes the back-mounted staff during recoil.
        # Require it to stay at the torso as the hand moves to the arrow.
        failed[:] = False
    if bank == "RobinTown" and name == "Sword":
        # A passing hand can be nearer than the grip threshold even when
        # the sword stays in its scabbard for the entire walk.
        changed = live & (stow != stored)
        if changed.any():
            return f"Sword changed sheath contact at {changed.argmax()}"
        failed[stow & stored] = False
    if name == "Sword" and bank.startswith("Soldier B"):
        if left_sword_hold(action, shown, after):
            failed[:6, 0] = False
        elif left_sword_hold(action, visible, gap):
            return "Greatsword left grip or right arm gesture lost"
        if sword_extraction(action, shown, after):
            failed[:9, 1] = False
        elif sword_extraction(action, visible, gap):
            return "Greatsword grip, release or return lost during arrow extraction"
    if lookout and name == "Bow" and bank.startswith("Archer") and action in archer_contacts.LOOK_KEYS:
        # The lookout has a verified back carry and separate palm targets.
        # Keep checking visibility and tip velocity through both transitions.
        failed[:] = False
    if name == "Pole" and bank.startswith("Guard B") and action in GROUND_REACH:
        if spear_reach(action, shown, after):
            failed[:, 1] = False
        elif spear_reach(action, visible, gap):
            return "Spear lost its right grip or the left hand missed the reach"
    if name == "Pole" and bank.startswith(("Guard A", "Guard B")) and action == "TransitionCharging":
        family = bank.rstrip("0123456789")
        if charge_release(shown, after, family):
            if family == "Guard B":
                failed[2:4, 0] = False
            else:
                failed[2, 1] = False
        elif charge_release(visible, gap, family):
            return "Guard lost the charging grip or mistimed the hand exchange"
    if name == "Pole" and bank.startswith("Guard A") and action in LEAN_KEYS:
        if halberd_lean(action, shown, after):
            failed[:, 1] = False
        elif halberd_lean(action, visible, gap):
            return "Guard lost the right grip or free left hand during the lean"
    if name == "Pole" and bank.startswith("Guard A") and action in HALBERD_RELEASE:
        if halberd_release(action, shown, after):
            failed[np.asarray(HALBERD_RELEASE[action]), 1] = False
        elif halberd_release(action, visible, gap):
            return "Guard lost the halberd or mistimed the free hand"
    # The halberd stays in the right hand through both seven-key falls.
    # The free hand passes the shaft in projection on its way to the ground.
    if (
        name == "Pole"
        and bank.startswith("Guard A")
        and action in ("FallingBackUpright", "FallingBackSword")
        and len(shown) == 7
    ):
        def one_handed(active, gaps):
            return active.all() and np.all(gaps[:, 0] <= 2) and np.all(gaps[:, 1] >= 6)

        if one_handed(shown, after):
            failed[:, 1] = False
        elif one_handed(visible, gap):
            return "Guard lost the right halberd grip or the free left hand"
    if (
        name == "Pole"
        and bank.startswith("Guard B")
        and action
        and action.startswith("ClimbingLadder")
    ):
        if climbs_with_spear(action, shown, after):
            failed[:, 0] = False
        elif climbs_with_spear(action, visible, gap):
            return "Guard lost left spear grip or mistimed the reach for a rung"
    if name == "Pole" and bank.startswith("Guard B") and action in SPEAR_RELEASES:
        if spear_release(action, shown, after):
            _, first, last = SPEAR_RELEASES[action]
            failed[first:last, 0] = False
        elif spear_release(action, visible, gap):
            return "Guard lost left grip or mistimed right-hand release"
    # The right arm swings free in the fall and pushes off the ground
    # during recovery. Only the combat rise ends in a two-handed hold.
    if (
        name == "Pole"
        and bank.startswith("Guard B")
        and action in ("StandingUp", "StandingUpSword", "FallingBackUpright", "FallingBackSword")
        and len(shown) == 7
    ):
        release = 5 if action == "StandingUpSword" else 7
        clearance = 8 if action.startswith("FallingBack") else 12

        def spear(active, distances):
            return (
                active.all()
                and np.all(distances[:, 1] <= 2)
                and np.all(distances[:release, 0] >= clearance)
                and np.all(distances[release:, 0] <= 2)
            )

        if spear(shown, after):
            failed[:release, 0] = False
        elif spear(visible, gap):
            return "Guard lost the left spear grip or the free right hand"
    # All three extraction sequences show the trigger hand carrying
    # the stock alone until the other hand returns after the discard.
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and len(shown)
        == {
            "ExtractingArrowUpright": 10,
            "ExtractingArrowBow": 12,
            "ExtractingArrowSword": 12,
        }.get(action)
    ):
        def extracting(active, distances):
            return (
                active.all()
                and np.all(distances[:, 0] <= 2)
                and np.all(distances[:9, 1] >= 7)
                and np.all(distances[9:, 1] <= 2)
            )

        if extracting(shown, after):
            failed[:9, 1] = False
        elif extracting(visible, gap):
            return "Crossbow lost the trigger grip or mistimed the extraction regrip"
    if name == "Crossbow" and bank.startswith("Crossbowman") and action in CARRY_POSES:
        if stock_release(action, shown, after, ends):
            failed[np.asarray(CARRY_POSES[action]) >= 3, 1] = False
        elif stock_release(action, visible, gap, tips):
            return "Crossbow lost its trigger grip, support release or lift path"
    # During the rise the left hand pushes against the ground, then
    # travels towards the stock and catches it on the sixth pose.
    rise_matched = False
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and len(shown) == {"StandingUp": 7, "StandingUpBow": 9, "StandingUpSword": 9}.get(action)
    ):
        def rising(active, distances):
            return (
                active.all()
                and np.all(distances[:, 0] <= 2)
                and np.all(distances[:4, 1] >= 12)
                and 5 <= distances[4, 1] <= 14
                and np.all(distances[5:, 1] <= 2)
            )

        if rising(shown, after):
            failed[:5, 1] = False
            rise_matched = np.all(np.linalg.norm(ends[:3] - RISE_ENDS, axis=2) <= 2)
            if not rise_matched and np.all(np.linalg.norm(tips[:3] - RISE_ENDS, axis=2) <= 2):
                return "Crossbow drifted from the traced stand-up sweep"
        elif rising(visible, gap):
            return "Crossbow support hand lost the stand-up release or regrip"
    # Forward falls keep the trigger hand on the stock, while the
    # supporting hand comes free for the last three keys. Preserve the
    # repaired contact pattern even if both hands approach the weapon.
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and action in ("DyingUpright", "DyingBow", "DyingSword")
        and len(shown) == 8
        and live.all()
        and np.all(gap[:, 0] <= 2)
        and np.all(gap[:5, 1] <= 2)
        and np.all(gap[5:, 1] >= 5)
        and (
            np.any(after[:, 0] > 2)
            or np.any(after[:5, 1] > 2)
            or np.any(after[5:, 1] < 5)
        )
    ):
        return "Crossbow grip or release lost during forward fall"
    # The seven-key backward falls share a release on the second key.
    # A complete restoration has a right-hand grip through the landing,
    # including keys where the earlier export hid the entire weapon.
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and action in ("FallingBackUpright", "FallingBackBow", "FallingBackSword")
        and len(shown) == 7
        and shown.all()
    ):
        if after[0, 1] > 2 or np.any(after[:, 0] > 2):
            return "Crossbow missing initial support or sustained right grip"
        if after[1, 1] < 5:
            return "Crossbow support hand did not release"
        failed[1, 1] = False
    # The free hand reaches over the wall. Only the key adjacent to the
    # alerted stance has two hands on the stock. Recognize this correction
    # only if the entire sequence meets the measured contact pattern.
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and action
        in ("TransitionWaitingAlertedLeaningOut", "TransitionLeaningOutWaitingAlerted")
        and len(shown) == 4
        and shown.all()
    ):

        def supported(gaps):
            left = (
                gaps[:, 1] if action.startswith("TransitionWaiting") else gaps[::-1, 1]
            )
            return (
                np.all(gaps[:, 0] <= 2)
                and left[0] <= 2
                and np.all(left[1:] >= [5, 12, 16])
            )

        if supported(after):
            failed[:, 1] = False
        elif supported(gap):
            return "Crossbow support hand or sustained right grip lost during lean"
    traced = False
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and action in ("BeingStrangled", "Placeholder155")
    ):
        if struggle_grips(shown, after, ends):
            failed[3:10, 1] = False
            failed[10:, 0] = False
        elif struggle_grips(visible, gap, tips):
            return "Crossbow struggle lost the one-handed sweep or catch"
    # The right hand gestures while the left supports the crossbow.
    # Require the release, peak excursion and regrip at the measured keys.
    if (
        name == "Crossbow"
        and bank.startswith("Crossbowman")
        and action in ALERT_RELEASES
    ):
        if alert_contacts(action, shown, after):
            if action in GESTURE_TIPS:
                expected = np.stack(
                    [GESTURE_BUTTS[action], GESTURE_TIPS[action]], axis=1
                )
                error = np.linalg.norm(ends - expected, axis=2)
                if np.any(error > 3):
                    return "Crossbow missed gesture path"
                traced = True
                if action in (
                    "TransitionWaitingUprightSpecial",
                    "TransitionSpecialWaitingUpright",
                ):
                    failed[2 if action.startswith("TransitionWaiting") else -3, 1] = (
                        False
                    )
            failed[:, 0] = False
        elif alert_contacts(action, visible, gap):
            return "Crossbow alert gesture lost contact or missed release"
    if failed.any():
        i, j = np.unravel_index(np.where(failed, after - gap, -1).argmax(), gap.shape)
        return f"{name} grip at {i} {gap[i, j]:.2f} -> {after[i, j]:.2f}px"
    # Include the cyclic edge, but never project velocity across hiding
    # or releasing an implement. The material endpoints detect flips
    # around a perfectly stationary grip.
    if len(start) and not traced and "arrow" not in name.lower():

        def speed(x):
            return np.linalg.norm(x[end] - x[start], axis=2).max(axis=1) / ticks

        a, b = speed(tips), speed(ends)
        halberd = bank.startswith("Guard A") and action == "Hitting"
        if name == "Pole" and (bank.startswith("Guard B") or halberd):
            swing = HALBERD_SWING if halberd else HIT_SWING
            if spear_trace(action, shown, after, ends, swing):
                # The earlier shaft is backwards during these turns. Compare
                # the speed of the same physical end on both sides of the arc.
                expected = swing if action == "Hitting" else LADDER_ENTRY
                count = len(expected)
                indices=np.arange(count)
                if action == LADDER_EXIT:
                    indices = len(tips) - 1 - indices
                prior_axis = tips[indices, 1] - tips[indices, 0]
                axis = expected[:, 1] - expected[:, 0]
                reverse = np.flatnonzero(np.sum(prior_axis * axis, axis=1) < 0)
                aligned = tips.copy()
                aligned[indices[reverse]] = tips[indices[reverse], ::-1]
                a = speed(aligned)
            elif spear_trace(action, visible, gap, tips, swing):
                return "Guard reversed the spear or lost the traced grip"
        jump = live[start] & live[end] & (b > 17) & (b - a > 5)
        if rise_matched:
            jump &= ~((start == 0) & (end == 1))
        if jump.any():
            i = jump.argmax()
            return f"{name} tip at {i} {a[i]:.2f} -> {b[i]:.2f}px/tick"


def vault_takeoff(hips, pole, family="Guard A"):
    """Verify the seven-key low parry where both boots leave the ground."""
    paths = {
        "Guard A": ([24, 22, 42, 32, 32, 21, 27], [[-40, 41, 19], [36, 76, 15]]),
        "Guard B": ([24, 20, 42, 32, 32, 19, 25], [[-30, 38, -3], [16, 69, 33]]),
    }
    if len(hips) != 7 or pole is None or family not in paths:
        return False
    heights, apex = paths[family]
    active, gaps, _, ends = pole
    # Native pixel heights at crouch, takeoff, apex, descent and recovery.
    # The weapon rises overhead on the same key as the body.
    return (
        active.all()
        and np.all(gaps <= 2)
        and np.all(np.abs(hips[:, 1] - heights) <= 3)
        and np.linalg.norm(hips[2, ::2] - hips[1, ::2]) <= 3
        and np.linalg.norm(hips[3] - hips[4]) <= 0.5
        and np.all(np.linalg.norm(ends[2] - apex, axis=1) <= 3)
    )


def rejected(bank, src, dest):
    """Return a rejection reason for each unsafe candidate action."""
    prior_bow, bow = {}, {}
    town_old, town_new = {}, {}
    old, spans, metadata, xyz, props, links, hips = _snapshot(Path(src), bank, prior_bow, town_old)
    new, ranges, details, points, equipment, attachments, pelvis = _snapshot(
        Path(dest), bank, bow, town_new
    )
    if old.keys() != new.keys():
        raise ValueError(f"{bank}: changed action set")
    result = {}
    for name, row in old.items():
        span = spans[name]
        other = ranges[name]
        meta = metadata[name]
        if any(
            meta[key] != details[name][key] for key in ("actionId", "loop", "frames")
        ):
            result[name] = "changed timing or action metadata"
            continue
        fitted = name in bow and bow[name] is None
        if name in prior_bow and prior_bow[name] is None and not fitted:
            result[name] = bow.get(name, "missing bow assembly")
            continue
        reason = _temporal(row, new[name])
        if reason:
            result[name] = reason
        else:
            count = len(meta["frames"])
            start = np.arange(count if meta["loop"] else count - 1)
            end = (start + 1) % count
            ticks = 1 + np.asarray(meta["frames"])[start, 0]
            # A root jump in midair can leave all joint angles intact and
            # both feet outside the audit's ground-contact window.
            a = np.linalg.norm(hips[span][end] - hips[span][start], axis=1) / ticks
            b = (
                np.linalg.norm(pelvis[other][end] - pelvis[other][start], axis=1)
                / ticks
            )
            pop = (b > 8) & (b - a > 3)
            if (
                bank.startswith(("Guard A", "Guard B"))
                and name == "ParryingLowSword"
                and count == 7
                and pop[1]
                and b[1] <= 11.5
                and "Pole" in equipment
                and vault_takeoff(
                    pelvis[other],
                    tuple(x[other] for x in equipment["Pole"]),
                    bank.rstrip("0123456789"),
                )
            ):
                pop[1] = False
            if pop.any():
                i = pop.argmax()
                result[name] = f"hips at {i} {a[i]:.2f} -> {b[i]:.2f}px/tick"
            for child, (visible, offsets) in links.items():
                # A draw changes the arrow offset relative to the bow. Use
                # the checked string, grip and shaft constraints in that case.
                if fitted and child in ("Arrow", "Upper string", "Lower string"):
                    continue
                held = visible[span]
                if not held.any():
                    continue
                if child not in attachments:
                    result[name] = f"missing {child}"
                    break
                shown, relative = attachments[child]
                gap = np.linalg.norm(offsets[span] - relative[other], axis=1)
                lost = held & (~shown[other] | (gap > 1.5))
                if lost.any():
                    result[name] = f"{child} disconnected at {lost.argmax()}"
                    break
            for weapon, data in props.items():
                if fitted and weapon == "Arrow":
                    continue
                reference = tuple(v[span] for v in data)
                if not reference[0].any():
                    continue
                trial = (
                    tuple(v[other] for v in equipment[weapon])
                    if weapon in equipment
                    else None
                )
                if bank == "RobinTown" and weapon in ("Sword", "Bow") and trial is not None:
                    reference = town_reference(
                        weapon, reference, trial,
                        {k:v[span] for k,v in town_old.items()},
                        {k:v[other] for k,v in town_new.items()},
                    )
                reason = _contact(
                    bank, weapon, reference, trial, start, end, ticks, action=name, lookout=fitted and name in archer_contacts.LOOK_KEYS
                )
                if reason:
                    result[name] = reason
                    break
        for label, neighbor in (
            ("entry", row.get("previous")),
            ("exit", row.get("following")),
        ):
            if not neighbor:
                continue
            for suffix, limit, tolerance in (
                ("relative_px", 10, 0.1),
                ("px", 14, 1),
                ("deg", 120, 5),
            ):
                key = label + "_" + suffix
                a, b = row[key], new[name][key]
                if b <= max(limit, a + tolerance):
                    continue
                # A changed idle can invalidate an untouched transition.
                # Attribute only to endpoints that actually moved.
                left, right = (neighbor, name) if label == "entry" else (name, neighbor)
                for owner, edge in ((left, -1), (right, 0)):
                    before = xyz[spans[owner]][edge]
                    after = points[ranges[owner]][edge]
                    moved = before.shape != after.shape or not np.allclose(
                        before, after, atol=1e-4
                    )
                    if moved:
                        result.setdefault(owner, f"{name} {key} {a:.2f} -> {b:.2f}")
    return result

"""Fit contacts in one map coordinate frame, then bake ordinary local GLB tracks.

The carrier and attacker are reusable with many different partners. Solve
against representative partners from an immutable model directory, then fit
each passenger against the shared solution. No simultaneous GLB load is
required by the renderer.
"""

from functools import lru_cache
from pathlib import Path

import numpy as np
from batches import height
from carryfit import subset
from precision_feet import _place
from refine_robin import _world
from repair_cast import refit, tracks_for
from repair_robin import _reach, _swing, _unit
from roster import config
from scipy.spatial.transform import Rotation
from sequence_pair import HOLD, LOWER, RAISE, WALK

JOHN = "LittleJohn"
PEASANT = "MerryManC"
WILL = "WillScarlet"
CARRIERS = {"LittleJohn": JOHN, "PeasantC": PEASANT}
RIDE = "WaitingOnShoulders"
CLIMB = "ClimbingUpOnShoulders"
DESCEND = "ClimbingDownFromShoulders"
BOOST = "TransitionHelpingClimbingUp"
LET_GO = "TransitionHelpingClimbingDown"
BALANCE = "WaitingCarryingOnShoulders"
WALK_BALANCE = "WalkingCarryingOnShoulders"
STRANGLE = "Strangling"
VICTIM = "BeingStrangled"
SIDES = ("Left", "Right")
# The passenger faces four directions counterclockwise from the carrier.
QUARTER = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
ABOUT = np.diag([-1, 1, -1])
RIDERS = ("RobinHood", "RobinTown", "MerryManA", WILL)
SAMPLES = ("RobinHood", "Soldier A00", "Guard A00", "Soldier B00")
DUEL = ("RobinTown", "LadyMarian", "Soldier A00", "Soldier B00", "Officier B00")
SMALLTALK = {
    verb + side + "Smalltalk" for verb in ("Striking", "Parrying") for side in SIDES
}
PASSENGER = {
    verb + who
    for who in CARRIERS
    for verb in ("BeingLifted", "BeingCarried", "BeingDropped")
}
PREFIXES = tuple(
    sorted(
        PASSENGER
        | SMALLTALK
        | {
            RAISE,
            HOLD,
            LOWER,
            WALK,
            STRANGLE,
            VICTIM,
            CLIMB,
            DESCEND,
            RIDE,
            BOOST,
            LET_GO,
            BALANCE,
            WALK_BALANCE,
        }
    )
)
LANDMARKS = ("Hips", "Spine02", "neck", "Head") + tuple(
    s + j for j in ("Hand", "ForeArm", "Foot", "Leg", "Arm", "UpLeg") for s in SIDES
)


def _px(bank, actor):
    return height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])


def _pose(actor, tracks, k, px):
    w = _world(actor, tracks, k)
    p = {name: w[name][:3, 3] * px for name in LANDMARKS}
    for side in SIDES:
        wrist = p[side + "Hand"]
        p[side + "Palm"] = wrist + 0.05 * px * _unit(wrist - p[side + "ForeArm"])
    if ("Sword", "scale") in tracks and tracks["Sword", "scale"][k].any():
        node = actor.nodes[actor.names["Sword"]]
        tip = max(
            actor.get(pr.attributes.POSITION)[:, 1].max()
            for pr in actor.a.meshes[node.mesh].primitives
        )
        p["Sword"] = tracks["Sword", "translation"][k] * px
        p["Tip"] = (
            p["Sword"]
            + Rotation.from_quat(tracks["Sword", "rotation"][k]).as_matrix()[:, 1]
            * tip
            * tracks["Sword", "scale"][k, 1]
            * px
        )
    return p


@lru_cache(maxsize=24)
def _landmarks(path, mtime):
    # Cache only joints, never full textures or meshes.
    a, _ = subset(path, PREFIXES)
    px = _px(path.stem, a)
    result = {}
    for c in a.a.animations:
        if c.name in PREFIXES:
            tr = tracks_for(a, c)
            result[c.name] = [
                _pose(a, tr, k, px) for k in range(len(c.extras["frames"]))
            ]
    return result


def peer(root, bank, name):
    path = root / (bank + ".glb")
    return _landmarks(path, path.stat().st_mtime_ns)[name]


def _mean(frames):
    return {key: np.median([p[key] for p in frames], axis=0) for key in LANDMARKS}


def _limit(x, r):
    return x * min(1, r / max(np.linalg.norm(x), 1e-8))


def _translate(w, tr, k, delta, px):
    # Equipment is independently animated in scene space.
    for name, key in tr:
        if key == "translation":
            offset = delta / px
            if name == "Hips":
                offset = np.linalg.solve(w["Armature"][:3, :3], offset)
            tr[name, key][k] += offset


def _carrier_target(who, k, p):
    """Passenger landmarks for the two different lifting techniques."""
    if who == JOHN:
        # First scoop at the shoulders, then across the thighs and forearm.
        links = [
            ("LeftHand", "LeftArm"),
            ("LeftForeArm", "RightArm"),
            ("LeftUpLeg", "RightUpLeg"),
            ("RightForeArm", "RightLeg"),
            ("RightForeArm", "RightLeg"),
        ]
        return [QUARTER @ p[j] for j in links[k]]
    # The club stays in the right hand.
    part = ("RightUpLeg", "RightLeg", "RightLeg")[k]
    return [QUARTER @ p[part]]


def _support(who, carrier):
    if who == JOHN:
        return (carrier["LeftArm"] + carrier["RightArm"]) / 2 + [0, 5, 0]
    return carrier["LeftArm"] + [0, 7, -1]


def _move_passenger(who, k, n, p, carrier):
    if k == 0:
        return np.zeros(3)
    if k == n - 1:
        # The pelvis sits above the support, with the torso draped over it.
        correction = _support(who, carrier) - QUARTER @ p["Hips"]
        return QUARTER.T @ _limit(0.68 * correction, 3.0)
    targets = _carrier_target(who, k, p)
    error = np.mean(
        [carrier[s + "Palm"] - goal for s, goal in zip(SIDES, targets)], axis=0
    )
    return QUARTER.T @ _limit(0.18 * error, 1.8)


def _carrier(root, bank, name, actor, tr, k, px):
    who = "LittleJohn" if bank == JOHN else "PeasantC"
    stage = k if name == RAISE else (4 if bank == JOHN else 2)
    carrier = peer(root, bank, RAISE)[stage]
    riders = [peer(root, b, "BeingLifted" + who)[stage] for b in SAMPLES]
    passengers = [
        {
            key: v + _move_passenger(bank, stage, 5 if bank == JOHN else 3, p, carrier)
            for key, v in p.items()
        }
        for p in riders
    ]
    w = _world(actor, tr, k)
    for side, goal in zip(SIDES, _carrier_target(bank, stage, _mean(passengers))):
        palm = carrier[side + "Palm"]
        # Follow the same grip while walking. The held passenger has a
        # single static frame, independent of the carrier's walking phase.
        goal = goal + _limit(palm - goal, 2.4)
        goal = palm + _limit(goal - palm, 16 if stage <= 1 else 12)
        _reach(side, goal / px, w, tr, k)


def _pickup(root):
    carrier = peer(root, JOHN, RAISE)[0]
    guests = _mean([peer(root, b, "BeingLiftedLittleJohn")[0] for b in SAMPLES])
    target = _carrier_target(JOHN, 0, guests)[0]
    arm = carrier["LeftArm"]
    elbow = carrier["LeftForeArm"]
    reach = np.linalg.norm(elbow - arm) + np.linalg.norm(carrier["LeftPalm"] - elbow)
    return arm + _limit(target - arm, reach)


def _feet(actor, tr, k, px, targets):
    m = actor.transforms({key: t[k] for key, t in tr.items()})
    for side, goal in targets.items():
        name = side + "Foot"
        delta = goal / px - m[actor.names[name], :3, 3]
        for key, value in _place(actor, m, side + "ToeBase", delta).items():
            tr[key][k] = value


def _climber(root, actor, tr, k, px, stage):
    helper = peer(root, JOHN, BOOST)[stage]
    w = _world(actor, tr, k)
    if 1 <= stage <= 3:
        for side, opposite in zip(SIDES, reversed(SIDES)):
            target = helper[opposite + "Arm"] + [0, 2, 2]
            _reach(side, ABOUT @ target / px, w, tr, k)
        if stage >= 2:
            step = (helper["LeftPalm"] + helper["RightPalm"]) / 2
            _feet(actor, tr, k, px, {"Right": ABOUT @ (step + [0, 4, 0])})
    if stage >= 4:
        targets = {
            side: ABOUT @ (helper[opp + "Arm"] + [0, 4, 2])
            for side, opp in zip(SIDES, reversed(SIDES))
        }
        # Preserve leg lengths and the old knee poles. Move the root only
        # enough to let both feet reach their seats.
        delta = np.mean(
            [target - w[s + "Foot"][:3, 3] * px for s, target in targets.items()],
            axis=0,
        )
        _translate(w, tr, k, _limit(delta, 2.0), px)
        _feet(actor, tr, k, px, targets)


def _helper(root, actor, tr, k, px, stage):
    if stage < 5:
        return
    support = peer(root, JOHN, BOOST)[stage]
    w = _world(actor, tr, k)
    rider = _mean([peer(root, b, CLIMB)[stage] for b in RIDERS])
    for side, opp in zip(SIDES, reversed(SIDES)):
        ankle = support[side + "Arm"] + [0, 4, 2]
        shin = ABOUT @ (rider[opp + "Leg"] - rider[opp + "Foot"])
        grip = ankle + 0.29 * shin + np.array([2 if side == "Left" else -2, 0, 1])
        _reach(side, grip / px, w, tr, k)


def _neck_target(root, k):
    # At Will's action event the other sprite is placed at the action
    # hotspot and starts its own delay clock. Both face the same direction.
    j = k - 2
    return np.median(
        [peer(root, b, VICTIM)[j]["neck"] for b in SAMPLES[1:]], axis=0
    ) + [0, 0, 27]


def _strangle(root, bank, actor, tr, k, px):
    w = _world(actor, tr, k)
    if bank == WILL:
        if not 3 <= k <= 10:
            return
        neck = _neck_target(root, k)
        for side, dx in zip(SIDES, (3, -3)):
            start = peer(root, WILL, STRANGLE)[k][side + "Palm"]
            goal = neck + [dx, 0, 2]
            _reach(side, (start + _limit(goal - start, 7)) / px, w, tr, k)
    elif 1 <= k <= 8:
        # Reconcile the victim's upper body with the shared grip while
        # keeping the contact stagger within the observed silhouette.
        target = _neck_target(root, k + 2) - [0, 0, 27]
        delta = target - w["neck"][:3, 3] * px
        delta[1] *= 0.55
        _translate(w, tr, k, _limit(delta * 0.5, 1.7), px)


def _range(bank):
    row = next(
        row
        for group in ("characters", "soldiers")
        for row in config[group].values()
        if row["filename"] == bank
    )
    return config["hth_weapons"][row["hth_weapon_id"]]["distance"][1]


def _closest(a, b):
    # Closest points on the usable portions of two finite blades.
    p, q = a["Sword"], b["Sword"]
    u, v = a["Tip"] - p, b["Tip"] - q
    mat = np.column_stack([u, -v])
    s, t = np.linalg.lstsq(mat, q - p, rcond=None)[0].clip(0.22, 1.0)
    for _ in range(4):
        t = np.clip((p - q + s * u) @ v / (v @ v), 0.22, 1.0)
        s = np.clip((q - p + t * v) @ u / (u @ u), 0.22, 1.0)
    return p + s * u, q + t * v


def _duel(root, bank, name, actor, tr, k, px):
    if k not in (3, 4) or ("Sword", "scale") not in tr:
        return
    opponent = (
        "RobinTown" if bank.startswith(("Soldier", "Officier")) else "Soldier A00"
    )
    response = (
        name.replace("Striking", "Parrying")
        if name.startswith("Striking")
        else name.replace("Parrying", "Striking")
    )
    other = peer(root, opponent, response)[k]
    pose = _pose(actor, tr, k, px)
    if "Tip" not in other or "Tip" not in pose:
        return
    distance = (_range(bank) + _range(opponent)) / 2
    facing = {key: ABOUT @ v + [0, 0, distance] for key, v in other.items()}
    a, b = _closest(pose, facing)
    correction = _limit((b - a) * 0.45, 3.0)
    if np.linalg.norm(correction) < 0.35:
        return
    grip = pose["Sword"]
    if bank.startswith("Soldier B"):
        # Keep the second hand in place relative to the grip.
        w = _world(actor, tr, k)
        d = _limit(correction, 1.6)
        for side in SIDES:
            _reach(side, (pose[side + "Palm"] + d) / px, w, tr, k)
        tr["Sword", "translation"][k] += d / px
    else:
        rot = Rotation.from_matrix(_swing(a - grip, a + correction - grip)).as_rotvec()
        turn = Rotation.from_rotvec(_limit(rot, 0.12))
        tr["Sword", "rotation"][k] = (
            turn * Rotation.from_quat(tr["Sword", "rotation"][k])
        ).as_quat()


def prepare(bank, src, dest, baseline=None):
    """Write a GLB and a sibling JSON map of changed frames. Peers are read-only."""
    src, dest = Path(src), Path(dest)
    root = Path(baseline) if baseline is not None else src.parent
    targets = PASSENGER | {VICTIM}
    if bank in CARRIERS.values():
        targets |= {RAISE, HOLD, LOWER, WALK}
    if bank == JOHN:
        targets |= {BOOST, LET_GO, BALANCE, WALK_BALANCE}
    if bank in RIDERS:
        targets |= {RIDE, CLIMB, DESCEND}
    if bank == WILL:
        targets.add(STRANGLE)
    if bank in DUEL or bank.startswith(("Soldier A", "Soldier B", "Officier B")):
        targets |= SMALLTALK
    cache = {}

    def hook(_, clip, actor, tr, original):
        name = clip.name
        ref = name.replace("BeingCarried", "BeingLifted").replace(
            "BeingDropped", "BeingLifted"
        )
        if name in (HOLD, LOWER):
            ref = RAISE
        if ref not in cache:
            c = next(c for c in actor.a.animations if c.name == ref)
            v = {key: t.copy() for key, t in tracks_for(actor, c).items()}
            px = _px(bank, actor)
            n = len(c.extras["frames"])
            for k in range(n):
                if ref.startswith("BeingLifted"):
                    who = CARRIERS[ref.removeprefix("BeingLifted")]
                    carrier = peer(root, who, RAISE)[k]
                    delta = _move_passenger(who, k, n, _pose(actor, v, k, px), carrier)
                    _translate(_world(actor, v, k), v, k, delta, px)
                    if (
                        who == JOHN
                        and k == 0
                        and not any(
                            path == "scale" and values[k].any()
                            for (_, path), values in v.items()
                        )
                    ):
                        # With no equipment in the way the carrier catches
                        # the passenger by the wrist before lifting the torso.
                        wrist = QUARTER @ _pose(actor, v, k, px)["LeftHand"]
                        target = _pickup(root)
                        w = _world(actor, v, k)
                        _reach(
                            "Left",
                            QUARTER.T @ (wrist + _limit(target - wrist, 8)) / px,
                            w,
                            v,
                            k,
                        )
                elif ref in (RAISE, WALK):
                    _carrier(root, bank, ref, actor, v, k, px)
                elif ref in (BOOST, LET_GO, BALANCE, WALK_BALANCE):
                    _helper(
                        root,
                        actor,
                        v,
                        k,
                        px,
                        k if ref == BOOST else max(0, 5 - k) if ref == LET_GO else 5,
                    )
                elif ref in (CLIMB, DESCEND, RIDE):
                    _climber(
                        root,
                        actor,
                        v,
                        k,
                        px,
                        k if ref == CLIMB else max(0, 5 - k) if ref == DESCEND else 5,
                    )
                elif ref in (STRANGLE, VICTIM):
                    _strangle(root, bank, actor, v, k, px)
                elif ref in SMALLTALK:
                    _duel(root, bank, ref, actor, v, k, px)
            cache[ref] = v
        for key, t in cache[ref].items():
            values = t[:-1]
            if name == LOWER or name.startswith("BeingDropped"):
                values = values[::-1]
            if name == HOLD or name.startswith("BeingCarried"):
                values = values[-1:]
            tr[key] = np.vstack([values, values[-1]])

    refit(src, dest, targets, hook, isolated=True)

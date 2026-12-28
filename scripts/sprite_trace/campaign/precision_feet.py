"""Refit support changes against all source views without stretching limbs."""

import re
from functools import lru_cache

import numpy as np
from armfit import align, unit
from fastbake import Fast, height
from fidelity import embedded_frames, load, overlap
from refine_soldiers import world
from repair_cast import tracks_for
from repair_guards import VIEWER
from scipy.spatial.transform import Rotation

CHARGE = "TransitionCharging"
STRIKE = "StrikingStraightStrongSword"
EXEC = "ExecutingSword"
RISE = "StandingUpSword"
STOW = "TransitionUnequipBow"
IN = "TransitionWaitingAlertedLeaningOut"
OUT = "TransitionLeaningOutWaitingAlerted"
NOBLES = {RISE, CHARGE, IN, OUT}
MERRY = {EXEC, "TransitionMenacingWaitingSword"}
RUN = {"RunningUpright"}
ACTIONS = {
    "Archer": {
        CHARGE,
        STRIKE,
        "TransitionWaitingUprightSitting",
        "TransitionSittingWaitingUpright",
    },
    "Crossbowman": {CHARGE},
    "Guard B": {EXEC, IN, OUT},
    "Knight": {
        "WalkingStairs",
        "WalkingStairsAlerted",
        "Turning",
        "StrafingRightSword",
    },
    "LadyMarian": {STRIKE},
    "LittleJohn": {
        "TransitionCrouchingDown",
        STRIKE,
        EXEC,
        "StrikingRoundRightSword",
        "StrikingSemiroundRightSword",
    },
    "Longchamp": {RISE, CHARGE},
    "Guisbourne": NOBLES,
    "Sherif": NOBLES,
    "sherif": NOBLES,
    "MerryManA": {STOW},
    "MerryManBow": MERRY | {STRIKE},
    "MerryManC": {
        "TransitionWaitingUprightCarryingCorpse",
        "TransitionCarryingCorpseWaitingUpright",
    },
    "MerryManStaff": MERRY,
    "Officier B": {EXEC, CHARGE},
    "RobinHood": {EXEC, STOW},
    "RobinTown": {STOW},
    "Scatlock": {
        EXEC,
        "StrikingLeftSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "Soldier A": {CHARGE, RISE},
    "Soldier B": {CHARGE, OUT},
    "Stuteley": {"ThrowingNet"},
    "Trainer": {CHARGE},
    "WillScarlet": {EXEC},
    "ManCivilianFriend": RUN,
    "ManCivilianRich": RUN,
    "TaxeCollector": RUN,
    "WomanCivilianFriend": RUN,
    "WomanCivilianPoor": RUN,
    "WomanCivilianRich": RUN,
}


def select(bank, actions):
    key = re.sub("0[0-5]$", "", bank)
    return actions & ACTIONS.get(key, set()), repair, ("WaitingUpright",)


def place_boot(actor, tracks, k, side, goal, px, direction=None):
    """Aim the boot before solving the leg to a toe target in sprite pixels."""
    m = world(actor, tracks, k)
    if direction is not None:
        parent, ankle, toe = [m[actor.names[side + j]] for j in ("Leg", "Foot", "ToeBase")]
        swivel = align(toe[:3, 3] - ankle[:3, 3], direction)
        tracks[side + "Foot", "rotation"][k] = Rotation.from_matrix(
            parent[:3, :3].T @ swivel @ ankle[:3, :3]
        ).as_quat()
        m = world(actor, tracks, k)
    foot = side + "ToeBase"
    delta = np.asarray(goal) / px - m[actor.names[foot], :3, 3]
    for key, rot in _place(actor, m, foot, delta).items():
        tracks[key][k] = rot


def _place(actor, m, foot, delta):
    if foot.endswith("Hoof"):
        leg = foot[:-4]
        names = ["Barrel", leg, leg + "Cannon", leg + "Pastern"]
    else:
        side = foot[:-7]
        names = ["Hips", side + "UpLeg", side + "Leg", side + "Foot"]
    parent, high, low, ankle = [m[actor.names[j]] for j in names]
    u = low[:3, 3] - high[:3, 3]
    v = ankle[:3, 3] - low[:3, 3]
    a, b = np.linalg.norm(u), np.linalg.norm(v)
    old = unit(u + v)
    bend = u - old * (u @ old)
    if np.linalg.norm(bend) < 1e-5:
        bend = np.array([0.0, 0.0, 1.0])
    d = u + v + delta
    axis = unit(d)
    reach = np.clip(np.linalg.norm(d), abs(a - b) + 1e-5, a + b - 1e-5)
    x = (a * a - b * b + reach * reach) / (2 * reach)
    thigh = axis * x + unit(bend - axis * (axis @ bend)) * np.sqrt(
        max(0, a * a - x * x)
    )
    shin = axis * reach - thigh
    matrices = [
        parent[:3, :3],
        align(u, thigh) @ high[:3, :3],
        align(v, shin) @ low[:3, :3],
        ankle[:3, :3],
    ]
    return {
        (name, "rotation"): Rotation.from_matrix(np.linalg.solve(p, q)).as_quat()
        for name, p, q in zip(names[1:], matrices, matrices[1:])
    }


def _score(raster, m, source):
    a = raster.m
    matrix = np.concatenate([m[a.ids] @ a.inv, m]).astype("f")
    total = 0.0
    for (rgb, w, h, x, y), (dx, dy, mask) in zip(
        raster.render(matrix), source, strict=True
    ):
        arr = np.frombuffer(rgb, np.uint8).reshape(h, w, 3)
        visible = ~(
            (arr[:, :, 0] == 0) & ((arr[:, :, 1] == 251) | (arr[:, :, 2] == 255))
        )
        common = overlap(mask, visible, round(x - dx), round(y - dy))
        total += common / (mask.sum() + visible.sum() - common)
    return total / 16


@lru_cache(maxsize=1)
def _raster(bank, actor):
    return Fast(bank, height(bank), 1, model=actor)


def repair(bank, clip, actor, tracks, original):
    raster = _raster(bank, actor)
    mounted = bank.startswith("Knight")
    # Use the assembled horse and rider for scale, since the base mesh
    # excludes the second body. A turning horse can move all four feet.
    px = raster.zoom / 2 if mounted else height(bank) / np.ptp(actor.v[:, 1])
    options = (
        [(1.8, 0), (3.8, 0), (2, 2.4), (0, 2.5), (-1.5, 2.5), (4, 3.8)]
        if mounted
        else [(1.6, 0), (3.6, 0.6), (0, 1.9), (2.6, 2.6)]
    )
    idle = raster.clips["WaitingUpright"]
    base = tracks_for(actor, idle)
    feet = [name for name in actor.names if name.endswith("Hoof")] or [
        "LeftToeBase",
        "RightToeBase",
    ]
    ids = [actor.names[n] for n in feet]
    floor = np.median(
        [
            world(actor, base, i)[ids, 1, 3] * px
            for i in range(len(idle.extras["frames"]))
        ],
        axis=0,
    )
    frames = clip.extras["frames"]
    n = len(frames)
    points = np.array([world(actor, tracks, k)[ids, :3, 3] * px for k in range(n)])
    data = embedded_frames(VIEWER, bank, clip.extras["actionId"])

    def changes():
        limit, contact = (9.5, 1.5) if mounted else (10, 1.25)
        for k in range(n if clip.extras["loop"] else n - 1):
            j = (k + 1) % n
            step = frames[j][1]
            advance = np.array(
                [-step, 0, 0] if clip.name.startswith("Strafing") else [0, 0, step]
            )
            for leg, foot in enumerate(feet):
                gap = points[j, leg] - points[k, leg] + advance
                gap[1] = 0
                dist = np.linalg.norm(gap)
                if (
                    dist < limit
                    or max(abs(points[[k, j], leg, 1] - floor[leg])) > contact
                ):
                    continue
                yield dist, k, j, leg, foot, gap

    # A rapid swing is not a planted interval. Test shortening the stride
    # and adding toe clearance independently, then keep the closer fit.
    requests = changes() if mounted else sorted(changes(), reverse=True)[:2]
    for dist, k, j, leg, foot, gap in requests:
        for index, sign in ((k, 1), (j, -1)):
            if not clip.extras["loop"] and index in (0, n - 1):
                continue
            m = world(actor, tracks, index)
            src = [
                (x, y, load((VIEWER, bank, clip.extras["actionId"], d, index, x, y))[1])
                for d, row in enumerate(data)
                for x, y, _ in [row[index]]
            ]
            best = _score(raster, m, src) - (0 if mounted else 0.012)
            drift = gap * sign / dist
            chosen = {}
            initial = {key: v[index].copy() for key, v in tracks.items()}
            for length, lift in options:
                pose = _place(actor, m, foot, (drift * length + [0, lift, 0]) / px)
                for key, v in pose.items():
                    tracks[key][index] = v
                q = world(actor, tracks, index)
                score = _score(raster, q, src)
                actual = q[ids[leg], :3, 3] * px - points[index, leg]
                if not mounted:
                    score += 0.0015 * (actual @ drift) + 0.001 * actual[1]
                if score > best:
                    chosen = pose
                    best = score
            for key in pose:
                tracks[key][index] = chosen.get(key, initial[key])
            points[index, leg] = world(actor, tracks, index)[ids[leg], :3, 3] * px

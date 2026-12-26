"""Refine hand-carried weapons against thin contours in all sixteen facings."""

import numpy as np
from batches import height
from motion_robin import _cloud
from refine_robin import _world
from repair_heroes import _evidence, _head, _proj
from repair_robin import _pose, _reach, _staff, _swing, _unit
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial.transform import Rotation

BOW = {
    "TransitionEquipBow",
    "TransitionUnequipBow",
    "StandingUpBow",
    "FallingBackBow",
    "DyingBow",
}
BLADES = {
    "StrikingStraightSword",
    "ParryingLeftSmalltalk",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "StrikingLeftSmalltalk",
    "HittingTarget",
    "Provoking",
    "StandingUpSword",
    "TransitionWaitingSwordJumpingLongSword",
}
WILL = {
    "FallingBackUpright",
    "FallingBackCrouched",
    "JumpingDown",
    "TransitionWaitingCrouchedJumpingDown",
    "TransitionJumpingDownWaitingCrouched",
    "WriggleUnderNet",
}
STAFF = {
    "TransitionRaisingSword",
    "TransitionLoweringSword",
    "WalkingUpright",
    "RunningUpright",
    "ClimbingWallUp",
    "ClimbingWallDown",
    "WalkingStairs",
    "Turning",
    "Paying",
    "ThrowingPurse",
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingUprightWaitingUpright",
}


def select(bank, actions):
    wanted = set()
    if bank == "WillScarlet":
        wanted = WILL | {
            a
            for a in actions
            if ("ClimbingWall" in a or "ClimbingLadder" in a) and "Crenel" not in a
        }
    # Occlusion during the roll can cause a half turn in the fitted bow
    # despite only a small improvement in silhouette. Keep those takes.
    if bank == "LadyMarian":
        wanted = (BLADES | BOW) - {
            "StandingUpBow",
            "TransitionEquipBow",
            "TransitionUnequipBow",
            "ParryingLeftSmalltalk",
        }
    if bank == "RobinTown":
        wanted = BLADES | BOW
    if bank == "RobinHood":
        wanted = (BOW | STAFF) - {"StandingUpBow"}
    return actions & wanted, repair, ()


def repair(bank, clip, actor, tracks, original):
    px = height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])
    for k in range(len(clip.extras["frames"])):
        world = _world(actor, tracks, k)
        if bank == "RobinHood" and clip.name in STAFF:
            _, line = _cloud(bank, clip.extras["actionId"], k)
            if line is None:
                continue
            center, axis = line
            old = Rotation.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
            if old @ axis < 0:
                axis = -axis
            if "Sword" in clip.name:
                ends = np.stack([center - 34 * axis, center + 34 * axis]) * (32 / px)
                _staff(
                    clip.name, k, len(clip.extras["frames"]), world, tracks, (ends, 200)
                )
            elif old @ axis > 0.75:
                _pose(tracks, "Staff", k, center / px, axis)
            continue
        if bank == "WillScarlet":
            _flail(clip.name, k, world, tracks, px)
            continue
        bow = clip.name in BOW
        weapon = "Bow" if bow else "Sword"
        if (weapon, "scale") not in tracks or not tracks[weapon, "scale"][k].any():
            continue
        grip = tracks[weapon, "translation"][k] * px
        old = Rotation.from_quat(tracks[weapon, "rotation"][k]).as_matrix()
        if bank == "LadyMarian" and clip.name == "StrikingStraightSword":
            if k == 3:
                for values in tracks.values():
                    values[3] = values[2]
                continue
            row = _THRUST[k]
            pos, axis = np.array(row, float).reshape(2, 3)
            orient = _swing(old[:, 1], _unit(axis)) @ old
        elif clip.name == "TransitionWaitingSwordJumpingLongSword" and k == 0:
            pos = np.array([-9, 29, -1])
            orient = _swing(old[:, 1], _unit(np.array([4, -23, 10.0]))) @ old
        else:
            mask = _evidence(bank, clip.name, k)
            bounds = (
                actor.get(
                    actor.a.meshes[actor.nodes[actor.names[weapon]].mesh]
                    .primitives[0]
                    .attributes.POSITION
                )
                * px
                * tracks[weapon, "scale"][k]
            )
            length = bounds[:, 1].max()
            depth = -bounds[:, 2].min() if bow else 0
            result = _align(mask, grip, old, length, depth, bow)
            if result is None:
                continue
            pos, orient = result
            if not bow:
                orient = _swing(old[:, 1], orient[:, 1]) @ old
        if (
            bow
            and clip.name.startswith("Transition")
            and np.dot(orient[:, 2], old[:, 2]) < 0
        ):
            continue
        hand = _reach("Left" if bow else "Right", pos / px, world, tracks, k)
        tracks[weapon, "translation"][k] = hand
        tracks[weapon, "rotation"][k] = Rotation.from_matrix(orient).as_quat()
        if bow:
            delta = orient @ old.T
            for prop in ("Top string", "Bottom string", "Upper string", "Lower string"):
                if (prop, "translation") not in tracks:
                    continue
                origin = tracks[prop, "translation"][k]
                tracks[prop, "translation"][k] = hand + delta @ (origin - grip / px)
                q = Rotation.from_quat(tracks[prop, "rotation"][k])
                tracks[prop, "rotation"][k] = (
                    Rotation.from_matrix(delta) * q
                ).as_quat()


# Marian thrusts horizontally with the right arm extended on two held frames.
_THRUST = [
    (-3, 34, 19, 0, 13, 16),
    (-3, 28, 12, 0, 12, 15),
    (-4, 39, 33, 0, 2, 21),
    (-4, 39, 33, 0, 2, 21),
    (-3, 34, 23, 0, 13, 16),
]


def _align(mask, grip, old, length, depth, bow):
    # A thin, exposed edge is positive evidence. An occluded segment should
    # pass through the body without being scored as a blade.
    inside = mask[:, :, :, 0] > 0
    thin = np.stack([distance_transform_edt(m) <= 1.45 for m in inside])
    score = np.where(
        inside, 0.03 + thin * (0.7 + mask[:, :, :, 3 if bow else 1] * 1.3), -1.0
    )
    if not bow:
        score = np.where(inside, thin * (0.12 + mask[:, :, :, 1] * 3.6), -0.55)
    score = gaussian_filter(score.astype("f"), (0, 0.66, 0.66))
    t = np.linspace(-1 if bow else 0.18, 1, 16 if bow else 10)
    path = np.stack((np.zeros_like(t), t * length, -depth * t * t), 1)
    rng = np.random.default_rng(42)

    def evaluate(p, q):
        xyz = p[:, None] + path @ q.transpose(0, 2, 1)
        uv = (
            (xyz.reshape(-1, 3) @ _proj.transpose(0, 2, 1) + 80)
            .astype("i")
            .clip(0, 159)
        )
        vote = score[np.arange(16)[:, None], uv[:, :, 1], uv[:, :, 0]].reshape(
            16, len(p), len(path)
        )
        prior = 0.012 * np.linalg.norm(p - grip, axis=1) + 0.035 * (
            1 - q[:, :, 1] @ old[:, 1]
        )
        return vote.mean((0, 2)) - prior

    n = 1350
    p = grip + rng.normal(0, 3, (n, 3))
    q = Rotation.random(n, random_state=rng).as_matrix()
    q[:250] = Rotation.from_rotvec(rng.normal(0, 0.31, (250, 3))).as_matrix() @ old
    p[0], q[0] = grip, old
    vote = evaluate(p, q)
    baseline = vote[0]
    for scale in (2.0, 1.0, 0.5, 0.25):
        ids = np.argpartition(vote, -24)[-24:]
        keep = rng.choice(ids, 320)
        pos = p[keep] + rng.normal(0, scale, (320, 3))
        rot = (
            Rotation.from_rotvec(rng.normal(0, scale / 13, (320, 3))).as_matrix()
            @ q[keep]
        )
        p = np.concatenate([p[ids], pos])
        q = np.concatenate([q[ids], rot])
        vote = np.concatenate([vote[ids], evaluate(pos, rot)])
    best = np.argmax(vote)
    if vote[best] < max(0.06, baseline + 0.085):
        return None
    if bow and q[best, :, 1] @ old[:, 1] < 0:
        q[best, :, :2] *= -1
    return p[best], q[best]


def _flail(action, k, world, tracks, px):
    if ("Flail", "scale") not in tracks or not tracks["Flail", "scale"][k].any():
        return
    mask = _evidence("WillScarlet", action, k)
    ball = _head(mask, np.array([6, 34, 0]), True)
    if ball is None:
        return
    shaft = height("WillScarlet") * 0.226
    chain = height("WillScarlet") * 0.154
    # The flail hangs from Will's left belt on the wall, freeing both hands.
    climbing = action.startswith("Climbing")
    if climbing:
        eye = ball + [0, chain, 0]
        belt = world["Hips"][:3, 3] * px + np.array([6, 2, 0])
        base = eye + shaft * _unit(belt - eye)
    else:
        grip = world["LeftHand"][:3, 3] * px
        goal = ball + [0, chain, 0]
        base = (
            _reach("Left", (goal + shaft * _unit(grip - goal)) / px, world, tracks, k)
            * px
        )
        eye = base + shaft * _unit(goal - base)
    _pose(tracks, "Flail", k, base / px, _unit(eye - base))
    _pose(tracks, "Chain", k, eye / px, _unit(ball - eye))

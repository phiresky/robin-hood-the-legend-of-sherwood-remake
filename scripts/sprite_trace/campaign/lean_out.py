"""Reconstruct the lookout's pivot, step and hand shading the eyes."""

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height
from refine_soldiers import distances, fit, world
from refine_staff import apply_pose, palm
from repair_cast import tracks_for
from repair_guards import set_arm
from repair_soldiers import catalog

IN = "TransitionWaitingAlertedLeaningOut"
OUT = "TransitionLeaningOutWaitingAlerted"
LOOK = "LeaningOut"


def select(bank, actions):
    enabled = bank.startswith(("Guard B", "Soldier A")) or bank in (
        "Scatlock",
        "Sherif",
        "sherif",
        "Longchamp",
        "Guisbourne",
    )
    return (
        actions.intersection((IN, OUT, LOOK)) if enabled else set(),
        repair,
        ("WaitingUpright",),
    )


def repair(bank, clip, actor, tracks, original):
    idle = tracks_for(
        actor, next(c for c in actor.a.animations if c.name == "WaitingUpright")
    )
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    scale = height(bank) / h
    neutral = world(actor, idle, 0)
    key = catalog()[bank]["actions"][clip.name]["id"]
    reverse = bank == "Scatlock"
    sign = -1 if reverse else 1
    for i in range(len(clip.extras["frames"])):
        step = 3 if clip.name == LOOK else i if clip.name == IN else 3 - i
        t = (0, 0.26, 0.68, 1)[step]
        for k in tracks:
            if k in idle:
                tracks[k][i] = idle[k][0]
        yaw = Rotation.from_euler("y", sign * t * 74, degrees=True)
        for bone, r in (
            ("Hips", yaw),
            ("neck", Rotation.from_euler("y", -sign * t * 60, degrees=True)),
            ("Spine", Rotation.from_euler("z", -sign * t * 18, degrees=True)),
        ):
            q = tracks[bone, "rotation"][i]
            q[:] = (Rotation.from_quat(q) * r).as_quat()
        stance = world(actor, tracks, i)
        side = "Left" if reverse else "Right"
        target = stance[actor.names["Head"], :3, 3] + h * np.array(
            [-0.05 * sign, 0.055, 0.12]
        )
        rest = neutral[actor.names[side + "Hand"], :3, 3]
        set_arm(actor, tracks, i, stance, bind, h, side, (1 - t) * rest + t * target)
        if "Shield" in actor.names and not reverse:
            tracks["Shield", "translation"][i] += (
                world(actor, tracks, i)[actor.names["LeftHand"], :3, 3]
                - neutral[actor.names["LeftHand"], :3, 3]
            )
        fields = distances(bank, key, i)
        correction = fit(actor, tracks, i, fields, scale, np.zeros((2, 3)), True)
        apply_pose(actor, tracks, i, correction, scale)
        pose = world(actor, tracks, i)
        for name, path in tracks:
            if path != "scale" or not tracks[name, path][i].any():
                continue
            p = tracks[name, "translation"][i]
            q = tracks[name, "rotation"][i]
            if name in ("Shield", "Pole", "Axe"):
                hand = "Right" if reverse else "Left"
                p[:] = (
                    idle[name, "translation"][0]
                    + palm(actor, pose, hand, h)
                    - palm(actor, neutral, hand, h)
                )
            else:
                j = actor.names["Hips"]
                shift = pose[j] @ np.linalg.inv(neutral[j])
                p[:] = shift[:3, :3] @ p + shift[:3, 3]
                q[:] = (
                    Rotation.from_matrix(shift[:3, :3]) * Rotation.from_quat(q)
                ).as_quat()
        if bank.startswith("Soldier A"):
            _brace(actor, tracks, i, step, bind, h, scale)


def _brace(actor, tracks, i, step, bind, h, scale):
    """Keep the shield against the chest as the lookout raises his free hand."""
    from armfit import arm_pose

    x, y, z, yaw, roll = (
        (6, 31, 7, 42, 24),
        (8, 29, 8, 50, 25),
        (9, 28, 10, 59, 31),
        (10, 28, 11, 68, 34),
    )[step]
    q = Rotation.from_euler("YXZ", [yaw, -5, roll], degrees=True)
    target = np.array([x, y, z]) / scale + q.apply([0, 0.076, -0.073])
    m = world(actor, tracks, i)
    for (j, key), rot in arm_pose(
        actor, m, bind, h, "Left", target, np.array([1.0, -1.0, -0.2])
    ).items():
        name = actor.nodes[j].name
        if (name, key) in tracks:
            tracks[name, key][i] = Rotation.from_matrix(rot).as_quat()
    wrist = world(actor, tracks, i)[actor.names["LeftHand"], :3, 3]
    tracks["Shield", "rotation"][i] = q.as_quat()
    tracks["Shield", "translation"][i] = wrist - q.apply([0, 0.045, 0])

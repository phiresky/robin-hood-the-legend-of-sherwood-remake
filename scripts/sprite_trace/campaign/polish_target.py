"""Use matching melee frames for training strikes, then fit their silhouettes."""

import numpy as np

from batches import height
from contact_fit import fit
from refine_merry import Rotation, incline, reach, world_at
from repair_merry import palm

RIGHT = "StrikingLowRightSmalltalk"
LEFT = "StrikingLowLeftSmalltalk"
SWORD = "StrikingRightSword"

# The training clips reuse these poses, with different holds and windups.
SOURCES = {
    "MerryManA": [(RIGHT, k) for k in range(6)],
    "MerryManB": [(LEFT, k) for k in (0, 2, 3, 4, 5)],
    "LittleJohn": [(RIGHT, 0), (LEFT, 3)] + [(RIGHT, k) for k in range(2, 6)],
    "Stuteley": [(SWORD, k) for k in range(3)] + [(RIGHT, k) for k in range(1, 6)],
    "RobinTown": [(SWORD, k) for k in range(5)] + [(RIGHT, 3), None, None, (RIGHT, 5)],
}


def repair(bank, action, actor, tracks):
    if action not in ("Hitting", "HittingTarget") or bank not in (
        *SOURCES,
        "RobinHood",
    ):
        return
    if action == "Hitting" and bank == "LittleJohn":
        return
    if action == "HittingTarget" and bank == "RobinHood":
        staff_swing(actor, tracks)
    clips = {c.name: c for c in actor.a.animations}
    if action == "HittingTarget":
        for i, source in enumerate(SOURCES.get(bank, ())):
            if source is None or source[0] not in clips:
                continue
            name, k = source
            clip = clips[name]
            for ch in clip.channels:
                key = actor.nodes[ch.target.node].name, ch.target.path
                if key in tracks:
                    tracks[key][i] = actor.get(clip.samplers[ch.sampler].output)[k]
        if bank == "RobinTown":
            # The two impact frames sustain the preceding lunge while
            # driving the sword tip down. Keep the traced blade angle.
            for k in (6, 7):
                for key, values in tracks.items():
                    if key != ("Sword", "rotation"):
                        values[k] = values[5]
                incline(actor, tracks, k, 10)
                world = world_at(actor, tracks, k)
                h = np.ptp(actor.skin(actor.transforms())[:, 1])
                tracks["Sword", "translation"][k] = palm(actor, world, "Right", h)
    fit(bank, clips[action], actor, tracks)


def staff_swing(actor, tracks):
    """Match the two-handed downward swing, keeping the rear hand on the shaft."""
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    scale = height("RobinHood") / h
    for k, pitch in enumerate((0, 3, 7, 14, 14, 3, 0)):
        incline(actor, tracks, k, pitch)
        world = world_at(actor, tracks, k)
        direction = Rotation.from_quat(tracks["Staff", "rotation"][k]).apply([0, 1, 0])
        center = tracks["Staff", "translation"][k]
        center[1] -= 2.8 / scale
        for side, offset in (("Right", -15), ("Left", 4)):
            reach(
                actor,
                world,
                bind,
                tracks,
                k,
                side,
                center + offset * direction / scale,
                h,
            )

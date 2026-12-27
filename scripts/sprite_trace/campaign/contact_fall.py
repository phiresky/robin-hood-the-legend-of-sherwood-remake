"""Keep the foot soldier's shield on the forearm during the backward fall."""

import numpy as np
from motion_archer_melee import _steady
from refine_soldiers import world
from repair_mounted import _dimensions, _hand
from scipy.spatial.transform import Rotation

# Face centers in sprite pixels and YXZ degrees from projecting the shield
# into all sixteen silhouettes. The point swings forward as he lands.
_FALL = (
    (10.39, 43.67, 1.48, 102.28, -15.27, -115.32),
    (10.54, 37.73, 1.48, 106.06, -17.10, -106.80),
    (10.93, 22.60, -1.13, 112.17, -19.14, -96.07),
    (12.34, 14.38, -4.01, 117.94, -17.34, -89.46),
    (13.21, 10.31, -0.86, 111.10, -20.97, -73.35),
)


def select(bank, actions):
    targets = {"FallingBackSword"} & actions if bank.startswith("Soldier A") else set()
    return targets, repair, ()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    if len(clip.extras["frames"]) != 2 + len(_FALL):
        raise ValueError(f"{bank}: unexpected backward fall timing")
    for k, row in enumerate(_FALL, 2):
        rotation = Rotation.from_euler("YXZ", row[3:], degrees=True)
        grip = rotation.apply([0, 0.045, -0.104])
        target = np.array(row[:3]) / px + grip
        palm = _hand(actor, bind, world(actor, tracks, k), h, tracks, k, "Left", target)
        tracks["Shield", "scale"][k] = 1
        tracks["Shield", "rotation"][k] = rotation.as_quat()
        tracks["Shield", "translation"][k] = palm - grip - rotation.apply([0, 0, 0.063])
    _steady(actor, {key: values[1:] for key, values in tracks.items()}, "Left", _FALL)

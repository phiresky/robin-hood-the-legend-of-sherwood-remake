"""Fit Archer00's drawing, aiming, shooting and unloading as one pose family."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from archer_contacts import LEAN, LOAD, SHOT, SOURCES, UP, contacts
from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import world
from reconstruct_bow import _bow, _loose
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import world_matrices
from stock_swing import grip

# Grip in native pixels, forward and up axes. Fit by projecting the curved
# bow into all headings and minimizing distance to the exposed wood pixels.
# Retain a rigid bow and let each arm's reach constrain the final position.
TARGETS = {
    "ShootingWithBow": [
        [[-2.922, 42.475, 28.929], [-0.001, -0.078, 0.997], [-0.003, 0.997, 0.078]],
        [[-2.741, 42.24, 28.771], [-0.026, -0.074, 0.997], [-0.043, 0.996, 0.073]],
        [[-3.026, 41.011, 28.883], [-0.075, -0.125, 0.989], [-0.115, 0.987, 0.116]],
        [[-4.162, 34.441, 24.989], [-0.123, -0.26, 0.958], [-0.574, 0.806, 0.145]],
    ],
    "ShootingWithBowUp": [
        [[-4.731, 53.273, 27.094], [-0.079, 0.446, 0.891], [0.12, 0.892, -0.436]],
        [[-4.614, 50.898, 26.306], [-0.159, 0.302, 0.94], [0.026, 0.953, -0.301]],
        [[-5.483, 50.12, 26.125], [-0.273, 0.489, 0.828], [0.072, 0.869, -0.49]],
        [[-2.884, 39.964, 24.003], [-0.262, 0.23, 0.937], [-0.638, 0.687, -0.347]],
    ],
    "ShootingWithBowLeaningOut": [
        [[-7.755, 27.737, 28.813], [0.102, -0.675, 0.731], [-0.012, 0.734, 0.679]],
        [[-8.098, 31.141, 31.327], [0.016, -0.646, 0.764], [0.187, 0.752, 0.632]],
        [[-7.207, 31.408, 28.676], [-0.141, -0.398, 0.906], [-0.429, 0.85, 0.307]],
        [[-3.883, 33.83, 24.689], [-0.165, -0.315, 0.935], [-0.578, 0.799, 0.167]],
    ],
    "TransitionLoadingBow": [
        [[-3.753, 28.825, 19.094], [-0.204, -0.381, 0.902], [-0.861, 0.508, 0.02]],
        [[-2.192, 27.95, 18.946], [-0.17, -0.428, 0.888], [-0.872, 0.485, 0.067]],
        [[-2.272, 28.127, 19.038], [-0.171, -0.415, 0.894], [-0.871, 0.487, 0.059]],
        [[-1.738, 29.736, 21.102], [-0.171, -0.366, 0.915], [-0.805, 0.587, 0.084]],
        [[-2.713, 33.443, 22.879], [-0.216, -0.212, 0.953], [-0.707, 0.707, -0.003]],
        [[-1.546, 36.223, 26.365], [-0.026, -0.206, 0.978], [-0.531, 0.832, 0.162]],
        [[-2.873, 42.86, 28.978], [-0.001, -0.065, 0.998], [0, 0.998, 0.065]],
    ],
    "TransitionRaisingBow": [
        [[-2.873, 42.86, 28.978], [-0.001, -0.065, 0.998], [0, 0.998, 0.065]],
        [[-4.916, 51.819, 26.541], [-0.104, 0.417, 0.903], [0.114, 0.907, -0.405]],
        [[-4.862, 52.367, 27.554], [-0.083, 0.418, 0.905], [0.117, 0.906, -0.408]],
    ],
    "TransitionLoweringBowLeaningOut": [
        [[-2.814, 43.373, 29.156], [0.017, -0.044, 0.999], [-0.003, 0.999, 0.044]],
        [[-6.28, 35.854, 30.318], [-0.011, -0.391, 0.92], [-0.018, 0.92, 0.391]],
        [[-7.757, 27.808, 28.905], [0.1, -0.672, 0.734], [-0.016, 0.736, 0.677]],
    ],
}
DRAW = [
    (-6, 44, -6),
    (-2, 52, -5),
    (-2, 57, -4),
    (-6, 50, 5),
    (-6, 40, 9),
    (-6, 39, 7),
    (-3.5, 42, 4),
]
AIM = {SHOT: DRAW[-1], SHOT + "Up": (-4, 44, 4), SHOT + "LeaningOut": (-5, 41, 7)}


def palm(a, tr, k, side):
    w = world(a, tr, k)
    wr, fore = w[[a.names[side + "Hand"], a.names[side + "ForeArm"]], :3, 3]
    return wr + 0.05 * (wr - fore) / np.linalg.norm(wr - fore)


def fit(gpu, bank, c, a, tr, px):
    name = c.name
    n = len(c.extras["frames"])
    if n != len(TARGETS[name]):
        raise ValueError(name)
    for k, target in enumerate(TARGETS[name]):
        pos, z, y = np.asarray(target)
        rot = Rotation.from_matrix(np.column_stack([np.cross(y, z), y, z]))
        tr["Bow", "rotation"][k] = rot.as_quat()
        tr["Bow", "translation"][k] = pos / px
        tr["Bow", "scale"][k] = 1
    paths = {key: v.copy() for key, v in tr.items() if key[0] == "Bow"}
    for rep in range(3):
        if rep:
            solve(gpu, bank, c, a, tr, 9)
        for k in range(n):
            for key in paths:
                tr[key][k] = paths[key][k]
            if name == LOAD:
                right = DRAW[k]
            elif name == UP:
                right = (-3.75, 43, 4)
            elif name == LEAN:
                right = (-4.25, 41.5, 5.5)
            elif k == 0:
                right = AIM[name]
            else:
                right = palm(a, tr, k, "Right") * px
            targets = np.array([right, tr["Bow", "translation"][k] * px])
            grip(a, tr, k, px, palms=targets, weapon="Bow", wrist_extension=0.05)
    for k in range(n):
        tr["Bow", "translation"][k] = palm(a, tr, k, "Left")
    if name.startswith(SHOT):
        tr["Arrow", "scale"][c.extras["actionDone"] :] = 0
    _bow(a, bank, name, tr, n, released=True)
    if name == LOAD:
        tr["Arrow", "scale"][1] = tr["Arrow", "scale"][2]
        # Unloading ends on this hidden pose. Keep the arrow in the hand until then.
        tr["Arrow", "translation"][0] = palm(a, tr, 0, "Right")
        tr["Arrow", "translation"][1] = palm(a, tr, 1, "Right")
    if name.startswith(SHOT):
        _loose(tr, "Arrow", n)


def run(src, dst):
    if src.stem != "Archer00":
        raise ValueError("Expected the Archer00 sprite bank")
    a, _ = subset(src, tuple(SOURCES))
    px = prop_scale(a, src.stem)
    fitted = {}
    gpu = Renderer()
    try:
        for c in a.a.animations:
            if c.name in TARGETS:
                tr = {key: v.copy() for key, v in tracks_for(a, c).items()}
                fit(gpu, src.stem, c, a, tr, px)
                fitted[c.name] = tr
    finally:
        gpu.close()

    def apply(bank, c, actor, tr, orig):
        poses = SOURCES[c.name]
        if len(poses) != len(c.extras["frames"]):
            raise ValueError(c.name)
        for i, (name, k) in enumerate(poses):
            for key, v in tr.items():
                v[i] = fitted[name][key][k]
        matrices = world_matrices(actor, tr)[: len(poses)]
        error = contacts(c.name, c.extras["actionDone"], matrices, actor.names, px)
        if error:
            raise ValueError((c.name, error))

    refit(src, dst, only=set(SOURCES), hook=apply, isolated=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    run(args.src, args.dst)

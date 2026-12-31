"""Airborne forest poses with the staff strapped to the back.

Forward travel and the height difference between jump lines depend on the
map. Use an in-place arc for inspection, with separate sprite registration
so the game can still position each native frame along its own path.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from forest_stage import translated
from guard_restore_ik import transpose
from leg_posture import orientation
from shoulder_reach import curve
from stock_playback import world_matrices

UP = "JumpingUp"
LONG = "JumpingLong"
STEPS = 10


def center_of_mass(a, w, *, bow=True, quiver=True, hand="Grasp"):
    """Approximate the moving mass with the body segments and equipment."""
    center = np.zeros((len(w), 3))
    total = 0

    def add(part, weight, other=None):
        nonlocal center, total
        p = w[:, a.names[part], :3, 3]
        if other is not None:
            p = (p + w[:, a.names[other], :3, 3]) / 2
        center += weight * p
        total += weight

    add("Hips", 14)
    add("Hips", 24, "Spine")
    add("Spine", 9, "neck")
    add("Head", 8)
    for side in ("Right", "Left"):
        for start, end, weight in (
            ("UpLeg", "Leg", 10),
            ("Leg", "Foot", 4.4),
            ("Foot", "ToeBase", 1.45),
            ("Arm", "ForeArm", 2.8),
            ("ForeArm", "Hand", 1.65),
            ("Hand", hand, 0.64),
        ):
            add(side + start, weight, side + end)
    add("Staff", 1.8)
    if bow:
        add("Bow", 1.1)
    if quiver:
        add("Quiver mount", 1)
    return center / total


def stow(actor, tracks, keys, u):
    """Carry the staff in chest space so it follows the shoulder through a twist."""
    spine = world_matrices(actor, tracks)[:, actor.names["Spine"]]
    position = spine[:, :3, 3]
    basis = orientation(spine)
    inverse = transpose(basis[keys])
    xyz = tracks["Staff", "translation"]
    quat = tracks["Staff", "rotation"]
    offset = np.einsum("nij,nj->ni", inverse, xyz[keys] - position[keys])
    local = Rotation.from_matrix(inverse @ Rotation.from_quat(quat[keys]).as_matrix())
    turn = Rotation.from_quat(curve(local.as_quat(), u, rotation=True))
    tracks["Staff", "translation"] = position + np.einsum(
        "nij,nj->ni", basis, curve(offset, u)
    )
    tracks["Staff", "rotation"] = Rotation.from_matrix(
        basis @ turn.as_matrix()
    ).as_quat()
    # Avoid a rounding difference when a second clip starts at the same pose.
    tracks["Staff", "translation"][keys] = xyz[keys]
    tracks["Staff", "rotation"][keys] = quat[keys]


def registered(actor, tracks, times):
    """Keep arm and leg swings from steering the airborne center of mass."""
    world = world_matrices(actor, tracks)
    center = center_of_mass(actor, world, bow=False)
    # A small air gap before landing. The extended front boot and trailing
    # toe are at different distances below the pelvis.
    start, end = [
        center[k, 1] + 0.015 - actor.skin(world[k])[:, 1].min() for k in (0, -1)
    ]
    target = np.tile(center[0], (len(times), 1))
    duration = times[-1]
    target[:, 1] = start + (end - start) * times / duration
    target[:, 1] += 0.5 * 9.81 * times * (duration - times)
    return {
        key: translated(key, values, target - center) for key, values in tracks.items()
    }


def airborne(actor, controls, name, native):
    """One reach up or five running poses, followed by a held airborne frame."""
    count = len(native) - 1
    if name not in (LONG, UP) or count != (5 if name == LONG else 1):
        raise ValueError(f"Unexpected airborne clock for {name}")
    if not np.allclose(native, np.arange(count + 1) * 0.08):
        raise ValueError(f"Unexpected airborne waits for {name}")
    if name == UP:
        # The game can hold the reaching pose for any distance.
        tracks = {key: values[[0, 0]] for key, values in controls.items()}
        w = world_matrices(actor, tracks)
        delta = [0.0, 0.015 - actor.skin(w[0])[:, 1].min(), 0.0]
        return native, {
            key: translated(key, values, np.asarray(delta))
            for key, values in tracks.items()
        }
    keys = np.arange(count) * STEPS
    u = np.minimum(np.arange(count * STEPS + 1) / STEPS, count - 1)
    times = np.interp(np.arange(len(u)) / STEPS, np.arange(count + 1), native)
    tracks = {
        key: curve(values[1:], u, key[1] == "rotation")
        for key, values in controls.items()
    }
    stow(actor, tracks, keys, u)
    return times, registered(actor, tracks, times)

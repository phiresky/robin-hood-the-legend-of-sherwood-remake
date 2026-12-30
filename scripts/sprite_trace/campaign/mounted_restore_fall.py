"""Fit the dismount onto the horse's right side, with a boot caught at the stirrup."""

import numpy as np

from guard_restore_ik import apply, exp, log, norm, transpose, unit
from mounted_restore_mount import bind, rear_targets
from mounted_restore_pose import descendants, local_changes, segment_frame

# The sprite sequence pitches forward across the neck, rolls to the right,
# then comes to rest under the stirrup. Coordinates are in game pixels.
HIPS = np.array(
    [
        [-6.0, 54.0, 0.5],
        [-9.0, 54.0, 1.0],
        [-12.0, 54.0, 1.0],
        [-15.0, 53.0, 0.0],
        [-17.0, 52.0, 0.0],
        [-18.0, 49.0, 1.0],
        [-16.0, 43.0, 0.0],
        [-16.0, 26.0, -2.0],
        [-15.7, 13.7, -2.0],
    ]
)
HELMET = np.array(
    [
        [-1.0, 69.0, 15.0],
        [-4.0, 65.0, 16.0],
        [-12.0, 62.0, 18.0],
        [-19.0, 61.0, 17.0],
        [-26.0, 58.0, 14.0],
        [-35.0, 49.0, 5.0],
        [-35.0, 41.0, -5.0],
        [-33.0, 18.0, -13.0],
        [-21.0, 4.5, -19.0],
    ]
)
CHEST = np.array(
    [
        [0.06, -0.66, 0.72],
        [0.05, -0.8, 0.61],
        [0.0, -0.91, 0.41],
        [0.20, -0.88, 0.41],
        [0.20, -0.89, 0.38],
        [0.18, -0.70, 0.69],
        [-0.3, -0.05, 0.95],
        [-0.54, 0.72, 0.44],
        [-0.37, 0.87, -0.33],
    ]
)
BOOT = np.array(
    [
        [11.0, 34.0, 2.0],
        [11.0, 36.0, 2.0],
        [10.0, 44.0, -3.0],
        [9.0, 54.0, -5.0],
        [6.0, 59.0, -6.0],
        [3.0, 59.0, -7.0],
        [-5.0, 57.0, -8.0],
        [-14.0, 47.0, -7.0],
        [-17.0, 31.5, -1.0],
    ]
)


def face(up, facing):
    y = unit(up)
    x = unit(np.cross(y, facing))
    z = np.cross(x, y)
    return np.stack((x, y, z), axis=-1)


def reach(a, m, nodes, target, pole):
    j, k, h = [a.names[n] for n in nodes]
    a0, b0, c0 = [bind(a, n) for n in nodes]
    start = m[:, j, :3, 3]
    vector = target - start
    ray = unit(vector)
    left = norm(b0 - a0)
    right = norm(c0 - b0)
    distance = np.clip(norm(vector), abs(left - right) + 0.003, (left + right) * 0.996)
    lateral = unit(pole - ray * (ray * pole).sum(1, keepdims=True))
    t = (distance**2 + left**2 - right**2) / (2.0 * distance)
    mid = start + t * ray + np.sqrt(np.maximum(0.0, left**2 - t * t)) * lateral
    end = start + ray * distance
    frame = m[:, j, :3, :3]
    plane = unit(np.cross(mid - start, end - mid))
    if nodes[0].endswith("Arm"):
        plane *= -1.0
    for node, delta, goal in ((j, b0 - a0, mid - start), (k, c0 - b0, end - mid)):
        frame = segment_frame(goal, plane) @ transpose(
            segment_frame(delta, [1.0, 0.0, 0.0])
        )
        m[:, node, :3, :3] = frame
    m[:, k, :3, 3] = mid
    m[:, h, :3, 3] = end
    m[:, h, :3, :3] = frame


def seat(a, w, rows):
    """Keep both boots on the treads when the saddle rotates into a rear."""
    index, _ = rear_targets(rows)
    if not len(index):
        return w, {}
    n = a.names
    m = w[index].copy()
    base = m[:, n["Barrel"]]
    names = []
    for side, sign in (("Left", 1.0), ("Right", -1.0)):
        chain = [side + k for k in ("UpLeg", "Leg", "Foot", "ToeBase")]
        target = base[:, :3] @ [sign * 0.248, -0.30, 0.05, 1.0]
        pole = base[:, :3, :3] @ [sign * 0.45, 0.0, 1.0]
        reach(a, m, chain[:3], target, pole)
        foot = m[:, n[chain[2]]]
        foot[:, :3, :3] = base[:, :3, :3]
        m[:, n[chain[3]], :3, :3] = base[:, :3, :3]
        m[:, n[chain[3]], :3, 3] = foot[:, :3, 3] + base[:, :3, :3] @ (
            bind(a, chain[3]) - bind(a, chain[2])
        )
        names.extend(chain)
    corrected = w.copy()
    corrected[index] = m
    return corrected, local_changes(a, corrected, names)


def dismount(a, world, rows, px):
    keys = np.array(
        [
            (
                8
                if "Dead" in name
                else (
                    k - 8
                    if name.startswith("Dying") and (k != 8 or name == "DyingSword")
                    else -1
                )
            )
            for name, k in rows
        ]
    )
    index = np.flatnonzero(keys >= 0)
    if not len(index):
        return world, {}
    j = keys[index]
    m = world[index].copy()
    n = a.names
    u = face(HELMET[j] - HIPS[j], CHEST[j])
    p = HIPS[j] / px
    nodes = descendants(a, n["Hips"])
    body = [
        a.nodes[i].name for i in nodes if a.nodes[i].name not in ("Handle", "Chain")
    ]
    for name in body:
        m[:, n[name], :3, 3] = p + u @ bind(a, name)
        m[:, n[name], :3, :3] = u
    for side, sign in (("Left", 1.0), ("Right", -1.0)):
        chain = [side + k for k in ("UpLeg", "Leg", "Foot", "ToeBase")]
        if side == "Right":
            base = m[:, n["Barrel"]]
            pitch = np.clip((j - 1) / 6.0, 0.0, 1.0) * (-1.44)
            boot_axis = base[:, :3, :3] @ exp(pitch[:, None] * [1.0, 0.0, 0.0])
            toe = base[:, :3] @ [-0.262, -0.364, 0.107, 1.0]
            target = toe - boot_axis @ (bind(a, chain[3]) - bind(a, chain[2]))
        else:
            target = BOOT[j] / px
        pole = u[:, :, 2] + 0.42 * sign * u[:, :, 0]
        pole[:, 0] -= 0.44
        if side == "Left":
            pole[j >= 6] = [-0.16, 0.14, -1.0]
        else:
            pole[j >= 5] = [-0.98, 0.12, 0.43]
        pole[:, 1] += (
            0.64 * (1.0 - np.minimum(1.0, np.abs(4.0 - j) / 3.0))
            if side == "Left"
            else 0.0
        )
        if side == "Right":
            # The toe stays in the iron while the heel swings free. Let the
            # boot rotate with the lower leg rather than breaking the ankle.
            span = bind(a, chain[3]) - bind(a, chain[2])
            for _ in range(12):
                reach(a, m, chain[:3], target, pole)
                shank = m[:, n[chain[1]], :3, :3]
                flex = log(transpose(shank) @ boot_axis)
                boot = shank @ exp(
                    flex * np.minimum(1.0, 0.61 / np.maximum(norm(flex), 1.0e-8))
                )
                target += 0.63 * (toe - boot @ span - target)
            foot = m[:, n[chain[2]]]
            foot[:, :3, :3] = boot
        else:
            reach(a, m, chain[:3], target, pole)
            foot = m[:, n[chain[2]]]
        m[:, n[chain[3]], :3, :3] = foot[:, :3, :3]
        m[:, n[chain[3]], :3, 3] = foot[:, :3, 3] + foot[:, :3, :3] @ (
            bind(a, chain[3]) - bind(a, chain[2])
        )
        arm = [side + k for k in ("Arm", "ForeArm", "Hand")]
        shoulder = m[:, n[arm[0]], :3, 3]
        aim = shoulder + np.array([0.02 * sign, -0.273, 0.071])
        if side == "Left":
            aim[4 == j] = [-15.0 / px, 53.0 / px, -5.0 / px]
            aim[5 == j] = [-21.0 / px, 50.0 / px, -5.0 / px]
            aim[6 == j] = [-26.0 / px, 43.0 / px, -7.0 / px]
            aim[7 == j] = [-17.0 / px, 12.0 / px, -17.0 / px]
            aim[8 == j] = [-10.0 / px, 3.54 / px, -3.0 / px]
        else:
            aim[7 == j] = [-28.0 / px, 8.0 / px, 4.0 / px]
            aim[8 == j] = [-24.0 / px, 3.12 / px, 3.0 / px]
        pole = np.broadcast_to([sign, -0.6, 0.02], shoulder.shape).copy()
        reach(a, m, arm, aim, pole)
    corrected = world.copy()
    corrected[index] = m
    tracks = local_changes(a, corrected, body)
    base = corrected[:, n["Barrel"]]
    hips = corrected[:, n["Hips"]]
    tracks["Hips", "translation"] = apply(
        transpose(base[:, :3, :3]), hips[:, :3, 3] - base[:, :3, 3]
    )
    return corrected, tracks

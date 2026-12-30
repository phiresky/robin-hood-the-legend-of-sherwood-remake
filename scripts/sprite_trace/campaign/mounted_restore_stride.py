"""Plant the horse's hooves on measured points in the yawed sagittal plane."""

import numpy as np

from guard_restore_ik import apply, exp, norm, transpose, unit
from mounted_restore_mount import bend, bind, rear_targets
from mounted_restore_pose import local_changes, segment_frame


def sole(a, hoof):
    """Gather the lower hoof vertices once, in coordinates local to the hoof."""
    slot = a.ids.index(a.names[hoof])
    vertices = a.v[(a.j[:, 0] == slot) & (a.v[:, 1] < 0.058)]
    if not len(vertices):
        raise ValueError(f"No sole vertices for {hoof}")
    return vertices - bind(a, hoof)


def grazing(rotation, vertices):
    return (rotation[:, 1, :] @ vertices.T).min(1)


def stride_leg(a, m, yaw, side, front, px, markers):
    base = m[:, a.names["Barrel"]]
    name = side + ("Fore" if front else "Hind")
    chain = [name + k for k in ("", "Cannon", "Pastern", "Hoof")]
    j, k, h, t = [a.names[n] for n in chain]
    p, q, r, s = np.array([bind(a, n) for n in chain])
    upper = float(norm(q - p)[0]) * px
    lower = float(norm(r - q)[0]) * px
    shoulder = base[:, :3, 3] + base[:, :3, :3] @ (p - bind(a, "Barrel"))
    start = apply(transpose(yaw), shoulder) * px
    x, y, z, knee = markers.T
    sign = 1.0 if side == "Left" else -1.0
    lateral = 0.67 * x + 0.33 * sign * (5.2 if front else 6.0)
    # Fold the fetlock on the swing and put the sole flat on contact.
    lift = np.minimum(1.0, y / 4.0)
    pitch = np.clip(0.14 + 0.046 * (knee - z), -0.47, 0.65) * lift
    hoof = yaw @ exp(pitch[:, None] * [1.0, 0.0, 0.0])
    toe = np.column_stack([lateral, y - grazing(hoof, sole(a, chain[-1])) * px, z])
    ankle = toe + apply(transpose(yaw), hoof @ (r - s)) * px
    # Search for a knee or hock that follows the measured cannon line while
    # keeping a rigid shoulder and shin. The saddlecloth can conceal a small
    # shift in the shoulder, but large shifts stretch the embroidery.
    angle = np.linspace(-1.16, 1.19, 128)
    direction = np.column_stack([np.zeros_like(angle), np.cos(angle), np.sin(angle)])
    hinge = ankle[:, None] + lower * direction
    hinge[:, :, 0] += 0.4 * (start[:, 0] - ankle[:, 0])[:, None]
    hinge = ankle[:, None] + unit(hinge - ankle[:, None]) * lower
    step = hinge - start[:, None]
    reach = norm(step)[..., 0]
    offset = reach - upper
    # Front knees advance through the swing while hocks fold back.
    proximal = np.arctan2(-step[:, :, 2], -step[:, :, 1])
    distal = angle[None]
    flex = (distal - proximal) * (1 if front else -1)
    loss = offset**2 * 0.8 + 3.0 * np.maximum(np.abs(offset) - 3.0, 0.0) ** 2
    loss += 0.92 * (hinge[:, :, 2] - knee[:, None]) ** 2
    loss += (
        8.0 * np.maximum(-0.18 - flex, 0.0) ** 2
        + 12.0 * np.maximum(flex - 1.42, 0.0) ** 2
    )
    loss += 0.92 * (pitch[:, None] - distal) ** 2
    best = loss.argmin(1)
    mid = hinge[np.arange(len(hinge)), best]
    root = mid + upper * unit(start - mid)
    for node, anchor, tip, neutral in ((j, root, mid, q - p), (k, mid, ankle, r - q)):
        m[:, node, :3, :3] = (
            yaw
            @ segment_frame(tip - anchor, [1.0, 0.0, 0.0])
            @ transpose(segment_frame(neutral, [1.0, 0.0, 0.0]))
        )
        m[:, node, :3, 3] = apply(yaw, anchor) / px
    for node, point in ((h, ankle), (t, toe)):
        m[:, node, :3, :3] = hoof
        m[:, node, :3, 3] = apply(yaw, point) / px
    return chain


def stride(a, w, rows, px, feet):
    rear, _ = rear_targets(rows)
    base = w[:, a.names["Barrel"]]
    yaw = exp(np.arctan2(base[:, 0, 2], base[:, 2, 2])[:, None] * [0.0, 1.0, 0.0])
    m = w.copy()
    changes = {}
    for i, side in enumerate(("Left", "Right")):
        for j, front in enumerate((True, False)):
            target = feet[:, i + 2 * j].copy()
            selection = np.arange(len(m))
            if front:
                selection = np.setdiff1d(selection, rear)
            part = m[selection].copy()
            chain = stride_leg(
                a, part, yaw[selection], side, front, px, target[selection]
            )
            m[selection] = part
            if not front and len(rear):
                raised = m[rear].copy()
                bend(a, raised, chain[0], yaw[rear], None)
                m[rear] = raised
            changes.update(local_changes(a, m, chain))
            root = m[:, a.names[chain[0]]]
            changes[chain[0], "translation"] = apply(
                transpose(base[:, :3, :3]), root[:, :3, 3] - base[:, :3, 3]
            )
    return m, changes

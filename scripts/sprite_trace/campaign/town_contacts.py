"""Verify the town disguise's moving bow, arrow and string at native keys."""

import numpy as np

from archer_contacts import LOAD, SHOT, UNLOAD, palm_positions

# The anonymous archer draws the arrow one key later and recovers for
# an extra key after shooting. The GLB uses a 1.79-unit string segment.
LENGTHS = {
    LOAD: 7,
    UNLOAD: 5,
    "TransitionRaisingBow": 3,
    "TransitionLoweringBow": 3,
    "AimingWithBow": 1,
    "AimingWithBowUp": 1,
    SHOT: 5,
    SHOT + "Up": 5,
}
ACTIONS = {n + "Anonymous" for n in LENGTHS}
PLAIN = set(LENGTHS)
REST = np.array([-1.32, 2.45, 0.0])
OPEN_REST = np.array([-1.49, 2.53, 0.0])


def limb_offset(bow, name, key):
    """Slide the hand along the same curved limb used by the bow mesh."""
    if name == "TransitionEquipBow":
        t = np.clip(4 - key, 0, 1)
    elif name == "TransitionUnequipBow":
        t = np.clip(key - 5, 0, 1)
    else:
        return np.zeros_like(bow[..., :3, 3])
    y = np.asarray(t)[..., None] * 0.54
    z = -0.129 * 1.78 * (y / (0.356 * 1.78)) ** 2
    return y * bow[..., :3, 1] + z * bow[..., :3, 2]


def contacts(action, event, w, names, px):
    name = action.removesuffix("Anonymous")
    # The unhooded shots return to the ready stance a key earlier.
    length = 4 if action in PLAIN and name.startswith(SHOT) else LENGTHS[name]
    if len(w) != length:
        return "unexpected town archery frame count"
    k = np.arange(len(w))
    visible = nocked = np.ones(len(w), dtype=bool)
    if name.startswith(SHOT):
        if event != 1:
            return "unexpected release event"
        visible = nocked = k < event
    elif name == LOAD:
        visible, nocked = k >= 2, k >= 4
    elif name == UNLOAD:
        visible, nocked = k <= 2, k == 0

    def delta(node):
        return w[:, names[node], :3, 3] * px

    def axes(node):
        return w[:, names[node], :3, :3]

    def distance(x):
        return np.linalg.norm(x, axis=-1)

    v = axes("Bow")
    if np.any(np.abs(distance(v.swapaxes(1, 2)) - [1, 1, 1.12]) > [0.002, 0.08, 0.2]):
        return "bow dimensions outside draw range"
    grip = delta("Bow")
    arrow = delta("Arrow")
    shaft = axes("Arrow")
    if np.any(shaft[~visible]) or not np.allclose(
        distance(shaft[visible].swapaxes(1, 2)), [1, 0.44, 1], atol=0.002
    ):
        return "arrow length or visibility"
    for side, target, use in [
        ("Left", grip, np.ones(len(w), bool)),
        ("Right", arrow, visible),
    ]:
        gap = distance(palm_positions(w, names, side) * px - target)
        if not np.all(gap[use] < 0.5):
            return f"{side} grip detached"
    axis = shaft[:, :, 1] * 1.85086 * px
    target = grip + v @ REST - arrow
    u = np.clip((axis * target).sum(1) / np.maximum(distance(axis) ** 2, 1e-8), 0, 1)
    if not np.all(distance(target - u[:, None] * axis)[nocked] < 0.4):
        return "shaft missed raised rest"
    rest = grip - 0.129 * 1.78 * px * v[:, :, 2]
    nock = np.where(nocked[:, None], arrow, rest)
    for node, sign in (("Upper string", 1), ("Lower string", -1)):
        tip = delta(node)
        if not np.all(
            distance(tip - rest - sign * 0.356 * 1.78 * px * v[:, :, 1]) < 0.15
        ):
            return node + " detached at tip"
        if not np.all(distance(tip + 1.79 * px * axes(node)[:, :, 1] - nock) < 0.15):
            return node + " detached at nock"
    return None

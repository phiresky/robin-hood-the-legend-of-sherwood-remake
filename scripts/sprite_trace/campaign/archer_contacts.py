"""Native key constraints for the archer's bow assembly, in sprite pixels."""

import numpy as np

LOAD = "TransitionLoadingBow"
UNLOAD = "TransitionUnloadBow"
SHOT = "ShootingWithBow"
UP = "TransitionRaisingBow"
LEAN = "TransitionLoweringBowLeaningOut"
UNLOAD_KEYS = (6, 3, 2, 1, 0)
# Pose identity was checked across all 16 sprite headings. Timing and events
# still belong to each individual clip.
SOURCES = {LOAD: [(LOAD, i) for i in range(6)] + [(SHOT, 0)]}
SOURCES[UNLOAD] = [SOURCES[LOAD][i] for i in UNLOAD_KEYS]
for suffix in ("", "Up", "LeaningOut"):
    SOURCES["AimingWithBow" + suffix] = [(SHOT + suffix, 0)]
    SOURCES[SHOT + suffix] = [(SHOT + suffix, i) for i in range(4)]
SOURCES[SHOT + "LeaningOut"][3] = (SHOT, 3)
for name, rev, suffix in [
    (UP, "TransitionLoweringBow", "Up"),
    (LEAN, "TransitionRaisingBowLeaningOut", "LeaningOut"),
]:
    SOURCES[name] = [(SHOT, 0), (name, 1), (SHOT + suffix, 0)]
    SOURCES[rev] = SOURCES[name][::-1]


def contacts(name, event, world, names, px):
    """Check moving string tips, release timing and both hands in world space."""
    if len(world) != len(SOURCES[name]):
        return "unexpected bow frame count"
    if name.startswith(SHOT) and event != 1:
        return "unexpected release event"

    def distance(v):
        return np.linalg.norm(v, axis=-1)

    def position(node):
        return world[:, names[node], :3, 3] * px

    def palm(side):
        wrist = position(side + "Hand")
        v = wrist - position(side + "ForeArm")
        return wrist + (0.05 * px) * v / np.maximum(distance(v)[:, None], 1e-8)

    def axes(node):
        return world[:, names[node], :3, :3] * px

    v = axes("Bow")
    grip = position("Bow")
    if not np.allclose(distance(v.transpose(0, 2, 1)), px, atol=0.01):
        return "bow size changed"
    if not np.all(distance(palm("Left") - grip) < 0.5):
        return "bow left the palm"
    arrow = position("Arrow")
    shaft = axes("Arrow")
    # The standing rig has a 1.78-unit string mesh and a 1.841-unit arrow.
    rest = grip - 0.129 * 1.78 * v[:, :, 2]
    keys = np.array([i if src == LOAD else 6 for src, i in SOURCES[name]])
    visible = keys > 0
    if name.startswith(SHOT):
        visible = np.arange(len(keys)) < event
    nocked = visible & (keys >= 4)
    if np.any(shaft[~visible]) or not np.allclose(
        distance(shaft[visible].transpose(0, 2, 1)),
        px * np.array([1, 0.815 / 1.841, 1]),
        atol=0.03,
    ):
        return "arrow visibility or length"
    if not np.all(distance(palm("Right") - arrow)[visible] < 0.5):
        return "arrow left the draw hand"
    delta = grip - arrow
    axis = shaft[:, :, 1] * 1.841
    t = np.clip((axis * delta).sum(1) / np.maximum(distance(axis) ** 2, 1e-8), 0, 1)
    if not np.all(distance(delta - t[:, None] * axis)[nocked] < 0.4):
        return "shaft missed bow rest"
    nock = np.where(nocked[:, None], arrow, rest)
    for node, sign in (("Upper string", 1), ("Lower string", -1)):
        tip = position(node)
        if not np.all(distance(tip - rest - sign * 0.356 * 1.78 * v[:, :, 1]) < 0.15):
            return node + " detached at tip"
        if not np.all(distance(tip + 1.78 * axes(node)[:, :, 1] - nock) < 0.15):
            return node + " detached at nock"
    return None

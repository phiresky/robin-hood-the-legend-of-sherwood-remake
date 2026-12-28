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


def arrow_rest(name, t, names):
    """Rest offset in bow coordinates, in sprite pixels.

    Clear the knuckles on the way in, then lower the arrow alongside the
    riser. Earlier open-palm exports used the bow origin as the rest.
    """
    if "LeftCurl1" not in names:
        return np.zeros(3)
    lift = 0.0
    if name == LOAD:
        lift = np.clip(4 - t, 0, 1)
    elif name == UNLOAD:
        lift = np.clip(t, 0, 1)
    return np.array([1.32 + 1.03 * lift, 2.2 + lift, 0.0])


def palm_positions(world, names, side, *, opening=False):
    """Use the actual handle center only while the fingers are closed."""
    wrist = world[..., names[side + "Hand"], :3, 3]
    arm = wrist - world[..., names[side + "ForeArm"], :3, 3]
    estimate = wrist + 0.05 * arm / np.linalg.norm(arm, axis=-1, keepdims=True).clip(
        1e-8
    )
    if side + "Curl1" not in names:
        return estimate
    hand = world[..., names[side + "Hand"], :3, :3]
    finger = world[..., names[side + "Curl1"], :3, :3]
    trace = np.trace(np.linalg.solve(hand, finger), axis1=-2, axis2=-1)
    if opening:
        # The nock stays with the fingertips as they uncurl on unloading.
        # Blend toward the extended palm across the full 67 degree bend.
        curl = np.clip((3 - trace) / (2 - 2 * np.cos(np.deg2rad(67))), 0, 1)
        return estimate + curl[..., None] * (
            world[..., names[side + "Grasp"], :3, 3] - estimate
        )
    closed = trace < 1 + 2 * np.cos(0.45)
    return np.where(
        closed[..., None], world[..., names[side + "Grasp"], :3, 3], estimate
    )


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
        return palm_positions(world, names, side) * px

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
    delta = grip + v @ arrow_rest(name, 0 if name == UNLOAD else 4, names) / px - arrow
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


# Left hand distance along the curved limb, in native pixels. The palm
# slides from the upper limb to the handle as the bow comes off the back.
RUN = "RunningUpright"
START = "TransitionWaitingUprightRunningUpright"
STOP = "TransitionRunningUprightWaitingUpright"
ENTER = "TransitionWalkingUprightRunningUpright"
EXIT = "TransitionRunningUprightWalkingUpright"
HOLDS = {
    RUN: (0,) * 32,
    START: (11, -6, 0),
    ENTER: (13, -6, 0),
    STOP: (0,) * 6 + (-6, 14, 12, None, None),
    EXIT: (0, 0, 14, 12, None, None),
}


def offset(d):
    # Approximate the centerline sampled from the mesh.
    return (
        np.array([0, d, -0.33 * min(abs(d) / 2, 1) - 0.0168 * d * d])
        if d
        else np.zeros(3)
    )


def running_contacts(name, world, names, px):
    holds = HOLDS[name]
    if len(holds) != len(world):
        return "unexpected running frame count"
    if np.any(world[:, names["Arrow"], :3, :3]):
        return "unexpected arrow when running"
    bow = world[:, names["Bow"]]
    if not np.allclose(np.linalg.norm(bow[:, :3, :3], axis=1), 1, atol=0.001):
        return "bow size changed"
    for i, d in enumerate(holds):
        if d is None:
            continue
        palm = palm_positions(world[i], names, "Left")
        gap = (palm - bow[i, :3, 3]) * px - bow[i, :3, :3] @ offset(d)
        if not np.linalg.norm(gap) < 0.5:
            return f"bow slipped from hand at {i}"
    return string_contacts(world, names, px, bow)


def string_contacts(world, names, px, bow):
    rest = bow[:, :3, 3] - 0.129 * 1.78 * bow[:, :3, 2]
    for node, sign in (("Upper string", 1), ("Lower string", -1)):
        line = world[:, names[node]]
        tip = rest + sign * 0.356 * 1.78 * bow[:, :3, 1]
        if not np.all(np.linalg.norm(line[:, :3, 3] - tip, axis=1) * px < 0.15):
            return node + " detached at tip"
        if not np.all(
            np.linalg.norm(line[:, :3, 3] + 1.78 * line[:, :3, 1] - rest, axis=1) * px
            < 0.15
        ):
            return node + " detached at center"
    return None


# The lookout keeps the bow on the back. The near hand moves to the brow
# while the other stays at the waist. Positions are in native sprite pixels.
LOOK_IN = "TransitionWaitingAlertedLeaningOut"
LOOK_OUT = "TransitionLeaningOutWaitingAlerted"
LOOK = "LeaningOut"
LOOK_KEYS = {LOOK_IN: (0, 1, 2, 3), LOOK_OUT: (3, 2, 1, 0), LOOK: (3, 4, 5, 6, 5, 4)}
LOOK_HANDS = np.array(
    [
        [[-7.5, 33.18, 1.14], [3.49, 30.96, 4.5]],
        [[-4.55, 28.89, 6.44], [0.84, 35.71, 14.99]],
        [[-6.2, 32.17, 4.62], [-2.46, 39.55, 22.22]],
        [[-5.5, 31.5, 7.5], [-5.72, 42.03, 26.1]],
        [[-5.5, 31.51, 7.5], [-5.88, 41.75, 26.25]],
        [[-5.5, 31.51, 7.51], [-5.83, 41.69, 26.33]],
        [[-5.63, 31.52, 7.47], [-5.96, 41.69, 26.21]],
    ]
)
LOOK_BOW = np.array(
    [
        [[1.72, 40.55, -9.6], [-0.18, -0.15, -0.97], [0.57, 0.79, -0.22]],
        [[3.821, 41.115, -4.54], [0.163, 0.118, -0.98], [0.565, 0.803, 0.191]],
        [[5.418, 40.625, 1.027], [0.471, 0.325, -0.82], [0.454, 0.708, 0.541]],
        [[7.263, 40.452, 9.042], [0.752, 0.5, -0.43], [0.18, 0.472, 0.863]],
        [[7.283, 40.689, 9.785], [0.766, 0.49, -0.415], [0.176, 0.462, 0.869]],
        [[7.304, 40.657, 10.075], [0.771, 0.486, -0.411], [0.18, 0.453, 0.873]],
        [[7.254, 40.532, 10.049], [0.77, 0.489, -0.409], [0.184, 0.443, 0.877]],
    ]
)


def lookout_contacts(name, world, names, px):
    keys = list(LOOK_KEYS[name])
    if len(world) != len(keys):
        return "unexpected lookout frame count"
    bow = world[:, names["Bow"]]
    if np.any(world[:, names["Arrow"], :3, :3]):
        return "arrow displayed while looking out"
    if not np.allclose(np.linalg.norm(bow[:, :3, :3], axis=1), 1, atol=0.001):
        return "lookout bow size changed"
    p, z, y = LOOK_BOW[keys].transpose(1, 0, 2)
    for actual, target, tol in [
        (bow[:, :3, 3] * px, p, 1),
        (bow[:, :3, 2], z, 0.05),
        (bow[:, :3, 1], y, 0.05),
    ]:
        if not np.all(np.linalg.norm(actual - target, axis=1) < tol):
            return "bow left the traced carry position"
    for j, side in enumerate(("Right", "Left")):
        hand = palm_positions(world, names, side) * px
        if not np.all(np.linalg.norm(hand - LOOK_HANDS[keys, j], axis=1) < 2.5):
            return side + " hand missed the lookout pose"
    return string_contacts(world, names, px, bow)

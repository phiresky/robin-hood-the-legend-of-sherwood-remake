"""Native sprite offsets for prone officer animations.

Moving the root in 3D would bury armor and feet. Instead, move the anchored
2D result including its shadow after rasterization. These small vertical
corrections were measured at all sixteen headings and use one displacement
for both sword and upright variants of each transition.
"""

from officer_surface import BANKS


def ground_offset(bank, action, pose):
    """Return (dx, dy) in screen pixels at one zero-based native pose.

    Positive y points down. Only the ground poses and their arrival and recovery
    use the correction. Paired, ladder, net and carrying clips retain their
    ordinary anchors. Returns zero for characters outside the officer banks.
    """
    if bank not in BANKS:
        return (0, 0)
    caped = bank.startswith("Officer")
    front = 5 if caped else 3
    back = 3 if caped else 1
    if action in ("DyingUpright", "DyingSword"):
        # Ease into the static prone anchor as the torso drops.
        keys = (0, 0, 0, 0, 0, 1, 3 if caped else 2, front)
    elif action in ("BeingDead", "BeingDeadSword"):
        keys = (front,)
    elif action in ("FallingBackUpright", "FallingBackSword"):
        keys = (0, 0, 0, 0, 1 if caped else 0, 2 if caped else 1, back)
    elif action in (
        "BeingUnconscious",
        "BeingUnconsciousSword",
        "BeingDeadFallenBack",
        "BeingDeadFallenBackSword",
    ):
        keys = (back,)
    elif action in ("StandingUp", "StandingUpSword"):
        keys = (back, back, 2 if caped else 1, 1 if caped else 0, 0, 0, 0, 0)
    else:
        return (0, 0)
    if not 0 <= pose < len(keys):
        raise IndexError(f"{bank} {action} has no native pose {pose}")
    return (0, keys[pose])

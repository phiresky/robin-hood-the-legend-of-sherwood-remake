"""Preserve the two guards' hand order as a running stride slows to a stop."""

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

UPRIGHT = "TransitionRunningUprightWaitingUpright"
ALERTED = "TransitionRunningAlertedWaitingAlerted"
WALK = "TransitionRunningUprightWalkingUpright"
ALERT_WALK = "TransitionRunningAlertedWalkingAlerted"
ARM = ("Shoulder", "Arm", "ForeArm", "Hand")


def native_times(clip):
    # The first member records extra ticks beyond the initial frame.
    frames = clip["extras"]["frames"]
    return np.cumsum([0] + [v[0] + 1 for v in frames[:-1]]) / 25


def donors(actor, doc, bank):
    """Snapshot the neighboring three-pose actions before replacing tracks."""
    result = {}
    if bank != "Guard A":
        return result
    for clip in doc["animations"]:
        name = clip["name"]
        if name not in (WALK, ALERT_WALK):
            continue
        samples = {}
        reference = native_times(clip)
        if len(reference) != 3:
            raise ValueError(f"Unexpected arm reference length in {name}")
        for channel in clip["channels"]:
            target = channel["target"]
            joint = actor.nodes[target["node"]].name
            if target["path"] != "rotation" or not joint.endswith(ARM):
                continue
            sampler = clip["samplers"][channel["sampler"]]
            times = actor.get(sampler["input"]).ravel()
            ids = np.argmin(abs(times[:, None] - reference), axis=0)
            if not np.allclose(times[ids], reference, atol=0.00001):
                raise ValueError(f"Missing native pose in {name}")
            samples[joint] = actor.get(sampler["output"])[ids]
        result[name] = samples
    return result


def stop(actor, bank, clip, tracks, arms):
    """Seed each local arm from the matching stride, then constrain contact."""
    name = clip["name"]
    if name not in (UPRIGHT, ALERTED):
        return {}, {}
    clock = actor.get(clip["samplers"][0]["input"]).ravel()
    t = native_times(clip)
    if len(t) != 7:
        raise ValueError(f"Unexpected stop length in {name}")
    if bank == "Guard B":
        # The spear stays in both hands through the horizontal carry. Only
        # the last pose shows the right hand at the guard's side.
        if name == UPRIGHT:
            return {"Right": np.interp(clock, t[-2:], [1.0, 0.0])}, {}
        return {}, {}
    # Both starts show the same stride, with the right hand nearest the
    # blade. The alert finish exchanges hands during the forward swing.
    alert = name == ALERTED
    for side in ("Left", "Right"):
        for joint in ARM:
            node = side + joint
            key = node, "rotation"
            up = arms[WALK][node]
            swap = arms[ALERT_WALK][node]
            values = tracks[key]
            if alert:
                poses = [swap[0], up[1], swap[1], swap[2], values[-1]]
                times = t[[0, 3, 4, 5, 6]]
            else:
                release = (
                    up[2] if side == "Right" else values[np.argmin(abs(clock - t[4]))]
                )
                poses = [up[0], up[1], release, values[-1]]
                times = t[[0, 3, 4, 6]]
            curve = Slerp(times, Rotation.from_quat(np.asarray(poses)))
            tracks[key] = curve(clock.clip(times[0], times[-1])).as_quat()
    amount = np.interp(clock, t, [1, 1, 1, 1, 0, int(alert), int(alert)])
    # Native pixels along the animated shaft. A free hand has no target.
    positions = {
        "Right": [7, 7, 7, 7, -9, -5.8, -6] if alert else [7, 7, 7, 7, 7.5, 8, 9.5],
        "Left": [-13, -13.5, -13.5, -13.5, -3.5, 8.3, 9.2],
    }
    return {"Left": amount}, {
        side: np.interp(clock, t, x) for side, x in positions.items()
    }

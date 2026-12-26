"""Fit ranged recoveries with continuous elbow twist and bow rotation."""

import precision_range
import precision_turn
from repair_ranged import _bow
from scipy.spatial.transform import Rotation


def select(bank, actions):
    targets, _, refs = precision_range.select(bank, actions)
    return targets & {"Hitting", "Rolling", "TakingNet", "DrinkingAle"}, repair, refs


def repair(bank, clip, actor, tracks, original):
    precision_range.repair(bank, clip, actor, tracks, original)
    precision_turn.repair(bank, clip, actor, tracks, original)
    if clip.name == "Hitting":
        # The punch holds at full extension. Carry the solved elbow twist
        # through both identical keys rather than relaxing it mid-hold.
        for values in tracks.values():
            values[4] = values[3]
    if clip.name == "DrinkingAle":
        # The stave rotates from palm to shoulder in a single sprite step.
        # Start the roll one key earlier and finish it one key later. Roll
        # about the limb axis so both the grip and limb direction stay fixed.
        for i, angle in ((3, 20), (4, -20)):
            grip = tracks["Bow", "translation"][i]
            initial = Rotation.from_quat(tracks["Bow", "rotation"][i])
            roll = Rotation.from_euler("y", angle, degrees=True)
            _bow(tracks, i, 1.78, grip, (initial * roll).as_matrix(), None)

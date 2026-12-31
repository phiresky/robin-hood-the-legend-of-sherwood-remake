"""Guard joins, shaft lines and hand placement in the strike and reactions."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_impacts as impacts
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from john_gait import SIDES
from sprite_clock import game_keys
from test_forest_combat import StaffMotion

# Independent measurements from the sixteen sprite directions. Each row
# records center XYZ, signed axis XYZ and the two peaks along the shaft.
MEASUREMENTS = {
    67: [
        [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.4875, 18.25, 0.75],
        [3.51217, 35.99166, 17.28565, 0.44061, -0.51337, -0.73642, 17.75, 0.5],
        [-0.73278, 32.8273, 16.52479, 0.68713, -0.72624, -0.02087, 8.5, -6],
        [-3.5358, 32.22946, 15.98651, 0.29672, -0.71079, 0.63776, 12.5, -7.5],
    ],
    101: [
        [1.82196, 33.65268, 19.24294, 0.67002, -0.42742, -0.60694, 19.75, 0.25],
        [1.85236, 28.70722, 17.72034, 0.72422, -0.33887, -0.60056, 18.5, 0.25],
        [-0.25781, 26.23875, 17.39377, 0.75786, -0.24778, -0.60354, 18.25, 0.25],
        [-2.48293, 24.39509, 16.67996, 0.78767, -0.1616, -0.59452, 19, 0.25],
        [-4.44093, 22.85705, 15.43984, 0.81688, -0.07967, -0.57128, 18, 0.75],
    ],
    102: [
        [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.4875, 18.25, 0.75],
        [-1.63898, 33.86906, 17.44175, 0.66208, -0.53491, -0.5249, 18.25, 0.25],
        [-3.6268, 31.56001, 14.65635, 0.69317, -0.4804, -0.53733, 17.75, 0.25],
    ],
}


def measured(seq):
    # The exhausted pose has no opening guard.
    indices = np.asarray(seq.order[:-1]) - min(seq.order)
    return np.asarray(MEASUREMENTS[seq.action])[indices]


class ImpactControls(unittest.TestCase):
    def test_clock_and_recovery(self):
        for name, seq in impacts.ACTIONS.items():
            source = {
                "actionId": seq.action,
                "actionDone": seq.done,
                "loop": False,
                "frames": [[int(d) - 1, 0, 0] for d in np.diff(seq.ticks)],
            }
            impacts.check_clock(name, source)
            for key, value in (
                ("loop", True),
                ("actionId", 54),
                ("actionDone", 0),
                ("frames", source["frames"][:-1]),
            ):
                with self.assertRaises(ValueError):
                    impacts.check_clock(name, {**source, key: value})
            self.assertEqual(len(seq.order), len(seq.ticks))
            self.assertEqual(seq.order[0], seq.order[-1])

    def test_grips_at_original_frames(self):
        data = impacts.controls()
        self.assertEqual(data.keys(), impacts.ACTIONS.keys())
        for name, seq in impacts.ACTIONS.items():
            with self.subTest(name):
                grips = combat.channel(
                    data[name]["grip"], seq.order, seq.ticks, 2, movement=seq.ticks
                )
                np.testing.assert_allclose(grips[:-1], measured(seq)[:, 6:], atol=1)
                if seq.action == 67:
                    # In this attack both palms move, including the hand
                    # that stays planted at the band during a parry.
                    self.assertGreater(np.ptp(grips[:, 0]), 9)
                    self.assertGreater(np.ptp(grips[:, 1]), 6)
                if seq.action == 101:
                    self.assertGreater(grips[0, 0], 19)
                    self.assertNotIn(0, seq.order)

    def test_repeated_sling_controls(self):
        for name, control in impacts.controls().items():
            if "mount" not in control:
                continue
            seq = impacts.ACTIONS[name]
            data = control["mount"]
            for j in range(len(seq.order)):
                if seq.order[j] and seq.order.count(seq.order[j]) == 1:
                    continue
                motion = np.array(data["motion"])
                motion[seq.ticks[j], 3] += 0.1
                with self.assertRaises(ValueError):
                    combat.sling(
                        {},
                        {},
                        34,
                        {**data, "motion": motion},
                        seq.ticks,
                        seq.ticks,
                        seq.order,
                    )


@unittest.skipUnless(os.getenv("FOREST_IMPACTS"), "Set FOREST_IMPACTS to the staff GLB")
class ImpactPlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_IMPACTS"
    previous = "FOREST_BEFORE_IMPACTS"
    actions = tuple(impacts.ACTIONS)
    boot_height_tolerance = 0.01

    def check_slide(self, name, side, station):
        seq = impacts.ACTIONS[name]
        ticks = np.clip(self.clock[name] * 25, 0, seq.ticks[-1])
        target = combat.channel(
            impacts.controls()[name]["grip"], seq.order, ticks, 2, movement=seq.ticks
        )
        np.testing.assert_allclose(station, target[:, SIDES.index(side)], atol=0.03)

    def test_measured_staff_lines(self):
        for name, seq in impacts.ACTIONS.items():
            with self.subTest(name):
                self.check_lines(name, seq.ticks[:-1], measured(seq)[:, :6], 0.30)

    def test_game_clock_and_exact_pose_repeats(self):
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        for name, seq in impacts.ACTIONS.items():
            clip = self.clips[name]
            impacts.check_clock(name, clip["extras"])
            times, tracks, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            ix = game_keys(clip["extras"], times)
            np.testing.assert_array_equal(times[ix], (seq.ticks / 25).astype("<f4"))
            self.assertEqual(tracks.keys(), guard.keys())
            for key, values in tracks.items():
                anchors = {0: guard[key][0]}
                if key[1] == "rotation":
                    self.assertTrue(
                        ((values[:-1] * values[1:]).sum(1) > 0).all(), (name, key)
                    )
                for pose, x in zip(seq.order, values[ix], strict=True):
                    want = anchors.setdefault(pose, x)
                    if key[1] == "rotation" and x @ want < 0:
                        x = -x
                    np.testing.assert_array_equal(x, want, err_msg=f"{name} {key}")

    def test_limb_turns(self):
        for name in self.actions:
            times, tr, _ = read_tracks(self.actor, self.clips[name])
            for side in SIDES:
                for part in ("UpLeg", "Leg", "Foot", "Arm", "ForeArm", "Hand"):
                    r = Rotation.from_quat(tr[side + part, "rotation"])
                    step = np.degrees((r[:-1].inv() * r[1:]).magnitude())
                    self.assertLess(
                        (step / np.diff(times)).max(), 1300, (name, side, part)
                    )
                    self.assertLess(max(step[0], step[-1]), 0.5, (name, side, part))


if __name__ == "__main__":
    unittest.main()

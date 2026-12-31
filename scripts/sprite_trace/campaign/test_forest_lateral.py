"""Check both lateral staff strikes through all six poses and the return to guard."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_lateral as lateral
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from john_gait import SIDES
from sprite_clock import game_keys
from test_forest_combat import StaffMotion

# Centers and signed unit axes triangulated across the sixteen sprite facings.
LINES = {
    "StrikingRightSword": [
        [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.4875],
        [-13.28483, 39.2094, 17.02051, 0.8504, -0.50741, 0.13912],
        [-23.666, 40.22064, 6.82782, 0.62972, -0.26209, 0.73127],
        [-27.94282, 40.01494, -6.35521, 0.16263, -0.09161, 0.98243],
        [-18.86949, 36.72824, 20.82455, 0.94716, -0.30716, -0.09242],
        [6.23442, 30.35872, 31.12416, 0.22878, -0.106, -0.96769],
    ],
    "StrikingLeftSword": [
        [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.4875],
        [11.68299, 41.31464, 13.14419, 0.15869, -0.9613, -0.22523],
        [18.11932, 42.2411, 1.6958, 0.05111, -0.93149, 0.36015],
        [17.72067, 39.75139, -10.22596, 0.39127, -0.58148, 0.71329],
        [18.59401, 36.88059, 14.2158, -0.90685, -0.17725, 0.38237],
        [-3.47865, 33.87844, 29.75515, -0.2006, 0.08966, -0.97556],
    ],
}


class LateralControls(unittest.TestCase):
    def test_clock(self):
        frames = [[0, 0, 0], [1, 0, 0], [2, 0, 0], [1, 0, 0], [1, 0, 0], [2, 0, 0]]
        for name, action_id in lateral.ACTIONS.items():
            cue = {
                "actionId": action_id,
                "actionDone": 3,
                "loop": False,
                "frames": frames,
            }
            lateral.check_clock(name, cue)
            for key, value in (
                ("loop", True),
                ("actionId", 71),
                ("actionDone", 4),
                ("frames", frames[:3] + [[1, 0, 194]] + frames[4:]),
            ):
                with self.assertRaises(ValueError):
                    lateral.check_clock(name, {**cue, key: value})

    def test_recovery_keeps_the_native_lines(self):
        data = lateral.controls()
        self.assertEqual(data.keys(), lateral.ACTIONS.keys())
        t = lateral.TICKS
        for name, row in data.items():
            with self.subTest(name):
                shaft = combat.curves(row, lateral.ORDER, t, movement=t)[2]
                np.testing.assert_allclose(
                    shaft, np.array(row["staff"])[lateral.ORDER], atol=1e-6
                )

    def test_palm_roll_ignores_aim_and_tracks_both_hands_across_wrap(self):
        names = {"Staff": 0, "LeftHand": 1, "RightHand": 2}
        aim = Rotation.from_euler(
            "xz", [[0, 0], [30, 40], [70, 55], [90, 30], [90, 0]], degrees=True
        )
        w = np.tile(np.eye(4), (5, 3, 1, 1))
        twist = np.array([0.0, 65, 125, 195, 220])
        for node, scale in enumerate([0.0, 0.75, 1.25]):
            grip = Rotation.from_euler("x", node * 57, degrees=True)
            turn = Rotation.from_euler("y", twist[:, None] * scale, degrees=True)
            w[:, node, :3, :3] = (aim * turn * grip).as_matrix()
        np.testing.assert_allclose(
            np.degrees(combat.palm_roll(w, names)), twist, atol=1e-6
        )
        w[-1, 1] = np.eye(4)
        with self.assertRaises(ValueError):
            combat.palm_roll(w, names)


@unittest.skipUnless(os.getenv("FOREST_LATERAL"), "Set FOREST_LATERAL to the staff GLB")
class LateralPlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_LATERAL"
    previous = "FOREST_BEFORE_LATERAL"
    actions = tuple(lateral.ACTIONS)

    def check_slide(self, name, side, station):
        t = lateral.TICKS
        ticks = np.clip(self.clock[name] * 25, 0, t[-1])
        target = combat.channel(
            lateral.controls()[name]["grip"], lateral.ORDER, ticks, 2, movement=t
        )
        np.testing.assert_allclose(station, target[:, SIDES.index(side)], atol=0.02)

    def test_guard_and_original_event(self):
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        for name in self.actions:
            clip = self.clips[name]
            lateral.check_clock(name, clip["extras"])
            times, tracks, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            ix = game_keys(clip["extras"], times)
            np.testing.assert_array_equal(times[ix], (lateral.TICKS / 25).astype("<f4"))
            self.assertEqual(tracks.keys(), guard.keys())
            for key, values in tracks.items():
                anchor = guard[key][0]
                ends = values[[0, -1]].copy()
                if key[1] == "rotation":
                    ends[(ends @ anchor) < 0] *= -1
                    self.assertTrue(
                        ((values[:-1] * values[1:]).sum(1) > 0).all(), (name, key)
                    )
                np.testing.assert_array_equal(
                    ends, np.tile(anchor, (2, 1)), err_msg=f"{name} {key}"
                )

    def test_measured_staff_lines_and_roll(self):
        for name in self.actions:
            self.check_lines(name, lateral.TICKS[:-1], np.asarray(LINES[name]), 0.36)
            sampled = self.poses[name][:: self.samples]
            np.testing.assert_allclose(
                combat.palm_roll(sampled, self.actor.names), 0.0, atol=2e-6
            )

    def test_limb_turns(self):
        for name in self.actions:
            times, tr, _ = read_tracks(self.actor, self.clips[name])
            for side in SIDES:
                for part in ("UpLeg", "Leg", "Foot", "Arm", "ForeArm", "Hand"):
                    r = Rotation.from_quat(tr[side + part, "rotation"])
                    step = np.degrees((r[:-1].inv() * r[1:]).magnitude())
                    self.assertLess(
                        (step / np.diff(times)).max(), 1600, (name, side, part)
                    )
                    self.assertLess(max(step[0], step[-1]), 0.5, (name, side, part))


if __name__ == "__main__":
    unittest.main()

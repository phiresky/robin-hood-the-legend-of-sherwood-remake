"""Check Robin’s two foot pivots, four circular attacks and the return to guard."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_circle as circle
import forest_combat as combat
import forest_stage
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from john_gait import SIDES
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from test_forest_combat import StaffMotion
from test_forest_relax import check_clearance

# Centers and signed unit axes triangulated across the sixteen sprite facings.
LINES = {
    "StrikingRoundRightSword": [
        [0.62728, 37.10643, 19.50362, 0.61801, -0.61677, -0.4875],
        [-13.19928, 39.15836, 17.03451, 0.8504, -0.50741, 0.13912],
        [-23.71169, 40.23966, 6.77475, 0.62972, -0.26209, 0.73127],
        [-27.94665, 40.0171, -6.37835, 0.16263, -0.09161, 0.98243],
        [-18.91826, 36.74406, 20.82931, 0.94716, -0.30716, -0.09242],
        [6.36625, 30.28564, 30.91544, 0.25217, -0.09294, -0.96321],
        [18.40797, 33.60256, 20.45652, -0.32174, -0.36735, -0.87266],
        [19.84917, 37.79349, 1.91641, -0.63599, -0.70131, -0.32199],
        [11.08045, 38.69152, 16.57281, 0.2313, -0.64191, -0.73106],
        [4.58217, 33.44467, 24.98953, 0.47025, -0.3844, -0.79442],
    ],
    "StrikingRoundLeftSword": [
        [0.62728, 37.10643, 19.50362, 0.61801, -0.61677, -0.4875],
        [11.628, 41.64774, 13.22224, 0.15869, -0.9613, -0.22523],
        [18.12504, 42.13685, 1.73611, 0.05111, -0.93149, 0.36015],
        [17.72632, 39.74299, -10.21566, 0.39127, -0.58148, 0.71329],
        [18.37138, 36.83707, 14.30968, -0.90685, -0.17725, 0.38237],
        [-3.44633, 33.97333, 29.47618, -0.25017, 0.08516, -0.96445],
        [-15.46763, 41.02991, 21.67035, 0.22507, -0.13026, -0.9656],
        [-22.13263, 44.75996, 6.65702, 0.66677, -0.44645, -0.59674],
        [-13.47437, 37.47168, 17.68562, 0.5397, -0.82716, -0.15661],
        [-1.44151, 35.33354, 25.22448, 0.33415, -0.79555, -0.50542],
    ],
}


def full(name):
    return circle.PAIRS.get(name, name)


class CircularControls(unittest.TestCase):
    def test_clock(self):
        frames = [[n, 0, 0] for n in (0, 1, 1, 1, 1, 1, 1, 2, 1, 1)]
        frames[3][-1] = 194
        for name, action_id in circle.ACTIONS.items():
            cue = {
                "actionId": action_id,
                "actionDone": 5,
                "loop": False,
                "frames": frames,
            }
            circle.check_clock(name, cue)
            for key, value in (
                ("loop", True),
                ("actionId", 70),
                ("actionDone", 4),
                ("frames", frames[:3] + [[1, 0, 0]] + frames[4:]),
            ):
                with self.assertRaises(ValueError):
                    circle.check_clock(name, {**cue, key: value})

    def test_reject_crossed_clocks_and_duplicate_ids(self):
        original = {"actionId": 71, "loop": False}
        twin = {**original, "actionId": 73}
        times = circle.TICKS / 25
        clip = {"name": "Full", "extras": original, "samplers": [], "channels": []}
        doc = {"animations": [clip]}
        for extra, clock in (
            (twin, times + 0.04),
            ({**twin, "loop": True}, times),
            (original, times),
        ):
            with self.assertRaises(ValueError):
                forest_stage.share(doc, "Half", (extra, clock), clip, (original, times))
        forest_stage.share(doc, "Half", (twin, times), clip, (original, times))
        self.assertEqual(len(doc["animations"]), 2)
        self.assertEqual(doc["animations"][1]["extras"], twin)

    def test_recovery_keeps_the_native_lines(self):
        data = circle.controls()
        self.assertEqual(data.keys(), LINES.keys())
        t = circle.TICKS
        for name, row in data.items():
            with self.subTest(name):
                shaft = combat.curves(row, circle.ORDER, t, movement=t)[2]
                np.testing.assert_allclose(
                    shaft, np.array(row["staff"])[circle.ORDER], atol=1e-6
                )


@unittest.skipUnless(os.getenv("FOREST_CIRCLE"), "Set FOREST_CIRCLE to the staff GLB")
class CircularPlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_CIRCLE"
    previous = "FOREST_BEFORE_CIRCLE"
    actions = tuple(circle.ACTIONS)

    def check_slide(self, name, side, station):
        t = circle.TICKS
        ticks = np.clip(self.clock[name] * 25, 0, t[-1])
        target = combat.channel(
            circle.controls()[full(name)]["grip"], circle.ORDER, ticks, 2, movement=t
        )
        np.testing.assert_allclose(station, target[:, SIDES.index(side)], atol=0.02)

    def test_guard_and_original_event(self):
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        for name in self.actions:
            clip = self.clips[name]
            circle.check_clock(name, clip["extras"])
            times, tracks, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            ix = game_keys(clip["extras"], times)
            np.testing.assert_array_equal(times[ix], (circle.TICKS / 25).astype("<f4"))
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
            self.check_lines(
                name, circle.TICKS[:-1], np.asarray(LINES[full(name)]), 0.36
            )
            sampled = self.poses[name][:: self.samples]
            np.testing.assert_allclose(
                combat.palm_roll(sampled, self.actor.names), 0.0, atol=2e-6
            )

    def check_support(self, name, w):
        ticks = self.clock[name] * 25
        left = w[:, self.actor.names["LeftFoot"], :3, 3] * self.px
        j = np.argmin(abs(ticks - 9))
        # The left boot steps out, plants on the hold and then comes back.
        self.assertGreater(left[j, 2] - left[0, 2], 13)
        self.assertLess(left[j, 2] - left[0, 2], 15)
        # A shin also weights heel vertices, so measure the actual sole.
        a = self.actor
        dominant = np.asarray(a.ids)[a.j[np.arange(len(a.v)), np.argmax(a.w, axis=1)]]
        boot = np.isin(dominant, [a.names["LeftFoot"], a.names["LeftToeBase"]])
        rows = skin_rows(a, np.flatnonzero(boot))
        ix = np.abs(ticks[:, None] - np.array([7, 8, 9, 10, 11])).argmin(0)
        sole = skin_batch(rows, w[ix][:, a.ids] @ a.inv) * self.px
        np.testing.assert_allclose(
            sole[:, :, 1].min(1), [0, 1.56, 0, 1.4, 0], atol=0.002
        )
        foot = w[:, self.actor.names["RightFoot"]]
        ankle = foot[:, :3, 3] * self.px
        self.assertLess(np.ptp(ankle[:, 1]), 0.002)
        if full(name) == "StrikingRoundRightSword":
            self.assertLess(np.ptp(ankle, axis=0).max(), 0.003)
        else:
            # At the other exit the supporting boot swivels over its heel.
            pivot = np.array([-3.29, 0, 5.48])
            local = np.linalg.solve(foot[0, :3, :3], pivot - ankle[0])
            fixed = foot[:, :3, :3] @ local + ankle
            np.testing.assert_allclose(fixed - pivot, 0, atol=0.004)
            self.assertGreater(np.ptp(ankle[:, 0]), 0.8)

    def test_clearance(self):
        # The two pairs point to exactly the same samples in the binary.
        for short, long in circle.PAIRS.items():
            for key in ("channels", "samplers"):
                self.assertEqual(self.clips[short][key], self.clips[long][key])
            np.testing.assert_array_equal(self.poses[short], self.poses[long])
        check_clearance(self, self.actor, self.px, {k: self.poses[k] for k in LINES})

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

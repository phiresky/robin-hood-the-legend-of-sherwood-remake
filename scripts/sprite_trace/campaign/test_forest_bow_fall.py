"""Verify the swinging bow, the stowed staff and both outcomes of a fall."""

import os
import unittest

import numpy as np

import forest_back as back
import forest_bow_fall as bow
import forest_fall as fall
from guard_restore_playback import read_tracks
from leg_posture import orientation
from test_forest_knockback import ArmedFall

# Centers and axes from the staff trace and a search for the curved bow
# limb across all views. The last row is the straight-legged pose. For
# the bow the third vector points from the string toward the handle.
STAFF = np.array(
    [
        [4.612195, 35.927302, -3.61959, 0.063008, 0.832146, 0.550966],
        [2.996623, 31.942656, -5.75061, 0.469565, 0.872595, 0.134485],
        [-0.808251, 26.791761, -8.643401, 0.478688, 0.815813, -0.324511],
        [-0.890184, 20.23697, -10.415297, 0.470957, 0.609773, -0.637476],
        [-0.677598, 2.718938, -9.505618, 0.456747, 0.108988, -0.882895],
        [-0.557534, -0.566221, -8.239509, 0.447752, 0.00505, -0.894143],
        [-0.675569, -0.574944, -8.291662, 0.455128, 0.008447, -0.890386],
        [-0.7907, -0.433931, -7.659366, 0.455398, 0.004491, -0.890277],
    ]
)
BOW = np.array(
    [
        [
            -3.032916,
            27.553744,
            14.352914,
            -0.855187,
            0.47765,
            -0.201259,
            -0.141087,
            0.159113,
            0.977127,
        ],
        [
            9.488747,
            23.846455,
            13.061402,
            -0.528696,
            0.481809,
            0.698813,
            0.50959,
            -0.478239,
            0.715267,
        ],
        [
            11.136136,
            46.080704,
            -1.581477,
            0.068051,
            -0.357988,
            -0.931243,
            0.995121,
            0.091186,
            0.037666,
        ],
        [
            11.437099,
            39.485476,
            3.266586,
            0.085069,
            0.276592,
            -0.957215,
            0.852155,
            0.477644,
            0.21375,
        ],
        [
            13.669021,
            16.477574,
            0.994254,
            -0.197797,
            0.505879,
            -0.83962,
            0.92464,
            0.380669,
            0.01153,
        ],
        [
            13.919053,
            5.448236,
            3.693228,
            -0.21668,
            0.383688,
            -0.897682,
            0.973262,
            0.013102,
            -0.229323,
        ],
        [
            15.441873,
            1.137372,
            3.710067,
            -0.190243,
            0.136348,
            -0.972223,
            0.971215,
            -0.118463,
            -0.20666,
        ],
        [
            15.360743,
            0.79291,
            2.336166,
            -0.20041,
            0.137307,
            -0.970043,
            0.959807,
            -0.171056,
            -0.222508,
        ],
    ]
)


class Controls(unittest.TestCase):
    def test_short_final_hold(self):
        action, frames = bow.ACTIONS[bow.FALL]
        extra = {"actionId": action, "frames": frames, "actionDone": 6, "loop": False}
        fall.check_clock(bow.FALL, extra, bow.ACTIONS)
        self.assertEqual(sum(f[0] + 1 for f in frames), 16)
        with self.assertRaises(ValueError):
            fall.check_clock(
                bow.FALL,
                {**extra, "frames": back.ACTIONS[back.UPRIGHT][1]},
                bow.ACTIONS,
            )

    def test_one_roll_per_control(self):
        data = bow.controls()
        self.assertEqual(set(data), {bow.FALL, bow.DEAD})
        for name, row in data.items():
            n = 1 if name == bow.DEAD else 1 + back.END * bow.STEPS
            fall.rows(row, n)
            self.assertEqual(np.shape(row["roll"]), (n, 1))
            self.assertTrue(np.all(np.array(row["curl"])[:, 0] == 1))
            with self.assertRaises(ValueError):
                fall.rows({**row, "bow": np.zeros((n, 9))}, n)
        curve = fall.curve(data[bow.FALL], back.END, steps=bow.STEPS)
        np.testing.assert_allclose(curve(back.END, 1), 0.0, atol=1.0e-10)


class CarriedBow:
    def test_closed_hand(self):
        for name, w in self.poses.items():
            b = w[:, self.actor.names["Bow"]]
            h = w[:, self.actor.names["LeftGrasp"]]
            offset = (b[:, :3, 3] - h[:, :3, 3]) * self.px
            self.assertLess(np.linalg.norm(offset, axis=1).max(), 0.024, name)
            frame = orientation(w[:, self.actor.names["LeftHand"]])
            axis = (frame.swapaxes(1, 2) @ orientation(b))[:, :, 1]
            self.assertLess(np.linalg.norm(axis - axis[0], axis=1).max(), 0.003, name)
            length = np.linalg.norm(b[:, :3, 1], axis=1)
            self.assertLess(np.ptp(length), 1e-5)


@unittest.skipUnless(
    os.getenv("FOREST_BOW_FALL"), "Set FOREST_BOW_FALL to the exported GLB"
)
class Playback(CarriedBow, ArmedFall, unittest.TestCase):
    variable = "FOREST_BOW_FALL"
    previous = "FOREST_BEFORE_BOW_FALL"
    definitions = bow.ACTIONS
    actions = tuple(definitions)
    # The handle turns more than a quarter turn in the two ticks between
    # the hip and the raised pose. The individual joints have lower limits.
    max_bow_speed = 2600

    def test_registration(self):
        ticks = np.array([0, 4, 6, 8, 10, 12, 15])
        self.check_lines(bow.FALL, ticks, STAFF[:-1], 0.91)
        self.check_lines(bow.REST, np.array([0]), STAFF[-2:-1], 0.85)
        self.check_lines(bow.DEAD, np.array([0]), STAFF[-1:], 1.1)
        ix = np.searchsorted(self.clock[bow.FALL], ticks / 25 - 1e-5)
        w = np.concatenate((self.poses[bow.FALL][ix], self.poses[bow.DEAD][:1]))
        origin = w[:, self.actor.names["SpriteOrigin"], :3, 3]
        gear = w[:, self.actor.names["Bow"]]
        h = (gear[:, :3, 3] - origin) * self.px
        m = orientation(gear)
        self.assertLess(np.linalg.norm(h - BOW[:, :3], axis=1).max(), 3.2)
        self.assertLess(
            21.0 * np.linalg.norm(m[:, :, 1] - BOW[:, 3:6], axis=1).max(), 2.4
        )
        self.assertGreater((m[:, :, 2] * BOW[:, 6:]).sum(1).min(), 0.83)
        end, _, _ = read_tracks(self.actor, self.clips[bow.FALL])
        self.assertAlmostEqual(end[-1], 16 / 25, places=6)


if __name__ == "__main__":
    unittest.main()

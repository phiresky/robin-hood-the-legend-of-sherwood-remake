"""Exercise Robin's beckon and return to the common staff guard."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_guard as guard
import forest_provoke as gesture
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices
from test_forest_relax import check_clearance, winding


class GesturePath(unittest.TestCase):
    def test_return_and_hold(self):
        intervals = guard.intervals(gesture.ORDER[gesture.TAUNT])
        np.testing.assert_array_equal(intervals[-1], [0, 0])
        for before, after in zip(intervals[:3], intervals[5:2:-1], strict=True):
            np.testing.assert_array_equal(before, after[::-1])

    def test_finger_cues(self):
        data = gesture.controls()
        right, left = (np.asarray(data[k]) for k in ("Right", "Left"))
        self.assertEqual(right.shape, (gesture.CURL, 18))
        self.assertEqual(left.shape, right.shape)
        np.testing.assert_array_equal(right[:, :2], 1)
        self.assertTrue(np.all(left[2:40, 1] < 0.06))
        self.assertTrue(np.all(np.diff(left[39:, 1]) >= 0))
        self.assertGreater(left[-1, 1], 0.75)


@unittest.skipUnless(os.getenv("FOREST_PROVOKE"), "Set FOREST_PROVOKE to the taunt GLB")
class GesturePlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["FOREST_PROVOKE"]), (gesture.TAUNT,))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        clips = {c["name"]: c for c in doc["animations"]}
        cls.clip = clips[gesture.TAUNT]
        cls.times, cls.tracks, _ = read_tracks(a, cls.clip)
        cls.guard = read_tracks(a, clips[guard.GUARD])[1]
        action = next(c for c in a.a.animations if c.name == gesture.TAUNT)
        cls.samples = 4
        cls.w = world_matrices(a, sample_tracks(a, action, cls.tracks, cls.samples))

    def test_clock_and_guard(self):
        ex = self.clip["extras"]
        self.assertFalse(ex["loop"])
        self.assertEqual(ex["actionDone"], 6)
        ix = game_keys(ex, self.times)
        np.testing.assert_array_equal(ix, [0, 24, 40, 56, 72, 88, 112, 113])
        np.testing.assert_allclose(self.times[ix] * 25, [0, 2, 5, 10, 14, 17, 20, 22])
        self.assertGreater(self.times[3], 0.007)
        for k, v in self.guard.items():
            for i in [0, -2, -1]:
                x = self.tracks[k][i]
                if k[1] == "rotation" and x @ v[0] < 0:
                    x = -x
                np.testing.assert_array_equal(x, v[0], err_msg=str(k))
        n = gesture.CURL * self.samples
        np.testing.assert_allclose(
            self.w[: n + 1], self.w[2 * n : n - 1 : -1], atol=2e-6
        )

    def test_staff_and_feet(self):
        a, w, px = self.actor, self.w, self.px
        shaft = w[:, a.names["Staff"]]
        axis = shaft[:, :3, 1]
        delta = (w[:, a.names["RightGrasp"], :3, 3] - shaft[:, :3, 3]) * px
        self.assertLess(np.linalg.norm(np.cross(delta, axis), axis=1).max(), 0.01)
        self.assertLess(np.ptp((delta * axis).sum(1)), 0.005)
        for side in ("Right", "Left"):
            foot = w[:, a.names[side + "Foot"]]
            self.assertLess(np.ptp(foot[:, [0, 2], 3] * px, axis=0).max(), 0.002)
        planted = w[40 * self.samples : 72 * self.samples + 1]
        np.testing.assert_allclose(
            np.ptp(planted[:, a.names["Staff"]], axis=0), 0, atol=1e-6
        )
        tip = prop(a, planted[0], "Staff", px)[0][:, 1].min()
        self.assertTrue(0 <= tip < 0.01)
        np.testing.assert_array_equal(winding(a, w, px), 0)

    def test_beckon(self):
        a, w = self.actor, self.w
        left = w[:, a.names["LeftGrasp"], :3, 3]
        gap = (left - w[:, a.names["Staff"], :3, 3]) * self.px
        distance = np.linalg.norm(np.cross(gap, w[:, a.names["Staff"], :3, 1]), axis=1)
        self.assertLess(distance[: 3 * self.samples + 1].max(), 0.1)
        self.assertGreater(distance[24 * self.samples : 88 * self.samples].min(), 7)
        near = np.linalg.norm(left - w[:, a.names["Head"], :3, 3], axis=1) * self.px
        self.assertGreater(near[40 * self.samples] - near[56 * self.samples], 2.5)
        t = np.interp(
            np.arange(len(w)) / self.samples, np.arange(len(self.times)), self.times
        )
        speed = np.linalg.norm(np.diff(left, axis=0), axis=1) / np.diff(t)
        self.assertLess(speed.max(), 9.5)

    @unittest.skipUnless(os.getenv("FOREST_PROVOKE_DENSE"), "Enable triangle contacts")
    def test_triangles(self):
        check_clearance(self, self.actor, self.px, {gesture.TAUNT: self.w})


if __name__ == "__main__":
    unittest.main()

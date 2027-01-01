"""Verify the frozen pose, opposing limbs and both ends of the stowed staff."""

import os
import unittest

import numpy as np

import forest_fall as fall
import forest_net as net
from forest_sling import quiver
from guard_restore_playback import read_tracks
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Centers and signed shaft axes triangulated from all sixteen views.
STOWED = np.array(
    [
        [-0.85405, -0.303627, -7.745476, 0.460764, 0.000102, -0.887523],
        [-0.954664, -0.366412, -8.001864, 0.46446, -0.006737, -0.885569],
        [-0.941957, -0.543842, -7.831082, 0.466807, -0.005927, -0.884339],
        [-0.954664, -0.366412, -8.001864, 0.46446, -0.006737, -0.885569],
    ]
)


class Controls(unittest.TestCase):
    def test_return_through_same_middle_pose(self):
        path = net.path(net.controls()[net.STRUGGLE])
        np.testing.assert_array_equal(path([0, 3]), path([net.END, 13]))
        self.assertGreater(np.linalg.norm(path(0) - path(10)), 25)
        for t in (0, 10, net.END):
            u = t + 1e-5 if t == 0 else t - 1e-5
            np.testing.assert_allclose(path(t), path(u), atol=1e-7)

    def test_no_travel(self):
        data = net.controls()[net.STRUGGLE]
        with self.assertRaises(ValueError):
            net.path({**data, "steps": 0})
        data["travel"][0][1] = 2
        with self.assertRaises(ValueError):
            net.path(data)


@unittest.skipUnless(os.getenv("FOREST_NET"), "Set FOREST_NET to the exported GLB")
class Playback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_NET"
    previous = "FOREST_BEFORE_NET"
    actions = tuple(net.ACTIONS)

    def test_wait_and_repeated_frames(self):
        clip = self.clips[net.STRUGGLE]
        fall.check_clock(net.STRUGGLE, clip["extras"], net.ACTIONS)
        t, tracks, mode = read_tracks(self.actor, clip)
        self.assertEqual(set(mode.values()), {"LINEAR"})
        keys = game_keys(clip["extras"], t)
        np.testing.assert_allclose(t[keys] * 25, [0, 3, 10, 13, net.END], atol=2e-6)
        for k, v in tracks.items():
            np.testing.assert_array_equal(
                v[keys[[0, 1]]], v[keys[[4, 3]]], err_msg=str(k)
            )
        self.check_lines(net.STRUGGLE, np.array([0, 3, 10, 13]), STOWED, 1.15)

    def test_alternating_reach(self):
        w = self.poses[net.STRUGGLE]
        n = self.actor.names
        i = np.searchsorted(self.clock[net.STRUGGLE] * 25, np.array([0, 3, 10]) - 1e-5)

        def delta(part, axis):
            return self.px * (
                w[i, n["Left" + part], axis, 3] - w[i, n["Right" + part], axis, 3]
            )

        knee = delta("Leg", 1)
        glove = delta("Grasp", 1)
        reach = delta("Foot", 2)
        self.assertGreater(knee[0], 2.4)
        self.assertLess(knee[2], -2.35)
        self.assertLess(glove[0], -4)
        self.assertGreater(glove[2], 5)
        self.assertLess(reach[0], -5)
        self.assertGreater(reach[2], 5)
        self.assertLess(np.max(np.abs([knee[1], glove[1], reach[1]])), 1.0)

    def test_quiver_support(self):
        for i, world in enumerate(self.poses[net.STRUGGLE]):
            case, _ = quiver(self.actor, world, self.px)
            bottom = case[:, 1].min()
            self.assertGreater(bottom, -0.002, i)
            self.assertLess(bottom, 0.14, i)


if __name__ == "__main__":
    unittest.main()

"""Verify the repeated tuck, palm contact and trajectory between poses."""

import os
import unittest

import numpy as np

import forest_fall as fall
import forest_roll as roll
from forest_flight import center_of_mass
from forest_sling import quiver
from guard_restore_playback import read_tracks
from leg_posture import orientation
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion, check_clearance

# All sixteen facings determine each shaft line. Follow the same end as
# it swings over the body twice, maintaining the right wrist's orientation.
SHAFT = np.array(
    [
        [-6.347276, 6.008276, -9.699612, 0.008495, -0.180454, 0.983547],
        [-6.70961, 8.964699, -0.194605, -0.000996, 0.266373, 0.963869],
        [-6.268552, 14.238748, 9.554234, 0.009733, 0.42654, -0.904416],
        [-6.931957, 16.662325, 7.72256, -0.000672, -0.278211, -0.96052],
    ]
)


class Controls(unittest.TestCase):
    def test_return_and_velocity(self):
        path = roll.path(roll.controls()[roll.ROLL])
        eps = 1e-5
        for channel in path([0, eps, roll.END - eps, roll.END]):
            np.testing.assert_allclose(channel[0], channel[-1], atol=1e-10)
            np.testing.assert_allclose(
                channel[1] - channel[0], channel[-1] - channel[-2], atol=1e-7
            )

    def test_closed_hand(self):
        data = roll.controls()[roll.ROLL]
        with self.assertRaises(ValueError):
            roll.path({**data, "steps": 0})
        data["curl"][2][1] = 0.3
        with self.assertRaises(ValueError):
            roll.path(data)

    def test_midair_seam(self):
        times = np.array([1.0, 5.0])
        px = 40.0
        y = roll.arc([0, 1, 3, 5, 7, 8], times, [15.0, 17.0], px)
        mid = 16 + 0.5 * 9.81 * px * (2 / 25) ** 2
        np.testing.assert_allclose(y[1:5], [15, mid, 17, mid])
        self.assertAlmostEqual(y[0], y[-1])


@unittest.skipUnless(os.getenv("FOREST_ROLL"), "Set FOREST_ROLL to the exported GLB")
class Playback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_ROLL"
    previous = "FOREST_BEFORE_ROLL"
    actions = tuple(roll.ACTIONS)
    gripping_sides = ("Right",)

    def test_clock_and_cycle(self):
        clip = self.clips[roll.ROLL]
        fall.check_clock(roll.ROLL, clip["extras"], roll.ACTIONS)
        t, tracks, mode = read_tracks(self.actor, clip)
        self.assertEqual(set(mode.values()), {"LINEAR"})
        keys = game_keys(clip["extras"], t)
        np.testing.assert_allclose(t[keys] * 25, [0, 2, 4, 6, 8], atol=2e-6)
        for key, values in tracks.items():
            first = values[0]
            if key[1] == "rotation":
                dot = (values[:-1] * values[1:]).sum(1)
                self.assertGreater(dot.min(), 0, str(key))
                if key[0] == "Hips":
                    self.assertLess(float(first @ values[-1]), -0.99999)
                if first @ values[-1] < 0:
                    first = -first
            np.testing.assert_array_equal(first, values[-1], err_msg=str(key))
        self.check_lines(roll.ROLL, np.array([0, 2, 4, 6]), SHAFT, 1.15)

    def test_turn_and_support(self):
        w = self.poses[roll.ROLL]
        a = self.actor
        up = w[:, a.names["Head"], :3, 3] - w[:, a.names["Hips"], :3, 3]
        turn = np.unwrap(np.arctan2(up[:, 2], up[:, 1]))
        self.assertAlmostEqual(turn[-1] - turn[0], -2 * np.pi, places=5)
        self.assertLess(np.diff(turn).max(), 0.002)
        pole = w[:, a.names["Staff"]]
        palm = w[:, a.names["RightHand"]]
        relative = orientation(palm).transpose(0, 2, 1) @ orientation(pole)
        self.assertLess(np.abs(relative - relative[0]).max(), 0.002)
        center = center_of_mass(a, w) * self.px
        self.assertLess(np.abs(center[:, [0, 2]]).max(), 0.01)
        touch = np.array(roll.controls()[roll.ROLL]["contacts"])
        tick = self.clock[roll.ROLL] * 25
        indices = np.searchsorted(tick, touch - 1e-5)
        np.testing.assert_allclose(tick[indices], touch, atol=1e-5)
        height = roll.arc(tick, touch, center[indices, 1], self.px)
        np.testing.assert_allclose(center[:, 1], height, atol=0.01)
        feet = []
        for m, v in zip(w[indices], skin_frames(a, w[indices], self.px), strict=True):
            q, _ = quiver(a, m, self.px)
            feet.append(min(v[:, 1].min(), q[:, 1].min()))
        np.testing.assert_allclose(feet, 0.0, atol=0.002)

    def test_clearance(self):
        a = self.actor
        check_clearance(self, a, self.px, self.poses, airborne=lambda name, i: True)
        for i, m in enumerate(self.poses[roll.ROLL]):
            q, _ = quiver(a, m, self.px)
            self.assertGreater(q[:, 1].min(), -0.002, (i, "quiver"))
            for node in ("Bow", "Top string", "Bottom string"):
                v, _ = prop(a, m, node, self.px)
                self.assertGreater(v[:, 1].min(), -0.002, (i, node))


if __name__ == "__main__":
    unittest.main()

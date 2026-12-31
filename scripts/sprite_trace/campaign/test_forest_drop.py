"""Check Robin's melee fall, shaft release and transition into the resting clip."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_drop as drop
import forest_fall as fall
from guard_restore_playback import read_tracks
from sling_clearance import prop
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Measured from the upper, unobscured section at release. The boots and
# knees obscure the other end in several views. After impact the staff
# runs under the bent torso and settles along the forward axis.
MEASURED = np.array(
    [
        [4.47, 36.41, 13.66, 0.156, 0.906, 0.394],
        [0.26, 22.55, 16.89, 0.03, 0.69, 0.72],
        [0.33, 9.94, 15.88, -0.02, 0.31, 0.95],
        *[[0.16, -0.47, 11.9, 0.0, 0.0, 1.0]] * 5,
    ]
)


class Controls(unittest.TestCase):
    def test_release_and_impact(self):
        px = 34.45
        times = np.linspace(0, 20, 401)
        p, d = drop.trajectory(times, px)
        np.testing.assert_allclose(np.linalg.norm(d, axis=1), 1)
        support = drop.support(d[:, 1])
        air = times < drop.IMPACT
        self.assertTrue(np.all(p[air, 1] > support[air]))
        np.testing.assert_allclose(p[~air, 1], support[~air])
        accel = np.diff(p[air], n=2, axis=0) * (25 / (times[1] - times[0])) ** 2 / px
        np.testing.assert_allclose(accel[:, 1], -9.81)
        np.testing.assert_allclose(accel[:, [0, 2]], 0.0, atol=1.0e-8)
        flat = times >= drop.FLAT
        np.testing.assert_allclose(d[flat, 1], 0.0)
        slide = np.diff(p[flat, 2])
        self.assertTrue(np.all(slide > 0))
        self.assertTrue(np.all(np.diff(slide) < 0))
        self.assertLess(slide[-1], 0.001)

    def test_continuous_path(self):
        for tick in (drop.IMPACT, drop.FLAT):
            p, d = drop.trajectory(np.array([tick - 1e-7, tick, tick + 1e-7]), 34.45)
            self.assertLess(abs(np.diff(p, axis=0)).max(), 1e-6)
            self.assertLess(abs(np.diff(d, axis=0)).max(), 1e-7)
        for t in ([-1], [21], [np.nan], [[3]]):
            with self.assertRaises(ValueError):
                drop.trajectory(t, 34.45)

    def test_body_control_count_and_stop(self):
        data = drop.controls()
        fn = drop.curve(data)
        np.testing.assert_allclose(fn(drop.END, 1), 0.0, atol=1.0e-10)
        data["travel"].pop()
        with self.assertRaises(ValueError):
            drop.curve(data)


@unittest.skipUnless(os.getenv("FOREST_DROP"), "Set FOREST_DROP to the exported GLB")
class Playback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_DROP"
    previous = "FOREST_BEFORE_DROP"
    actions = tuple(drop.ACTIONS)

    def test_clock_and_resting_pose(self):
        tracks = []
        for name in self.actions:
            clip = self.clips[name]
            fall.check_clock(name, clip["extras"], drop.ACTIONS)
            t, tr, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            self.check_contact(name)
            native = game_keys(clip["extras"], t)
            self.assertEqual(native[-2], len(t) - 2)
            self.assertEqual(native[-1], len(t) - 1)
            tracks.append(tr)
        dying, rest = tracks
        self.assertEqual(dying.keys(), rest.keys())
        for key in dying:
            left = dying[key][-2:]
            right = rest[key]
            if key[1] == "rotation" and left[0] @ right[0] < 0:
                right = -right
            np.testing.assert_array_equal(left, right, err_msg=str(key))
            np.testing.assert_array_equal(left[0], left[1], err_msg=str(key))

    def test_staff_registration(self):
        self.check_lines(
            drop.DROP, np.array([0, 3, 6, 8, 12, 15, 17, 20]), MEASURED, 1.55
        )
        self.check_lines(drop.REST, np.array([0]), MEASURED[-1:], 1.55)

    def test_fall_between_knees(self):
        a = self.actor
        t = self.clock[drop.DROP] * 25
        w = self.poses[drop.DROP]
        sample = (t >= 6.0) & (t <= 15.0)
        pole = w[:, a.names["Staff"]]
        for side, sign in (("Left", 1), ("Right", -1)):
            knee = w[:, a.names[side + "Leg"], :3, 3]
            dx = (knee[:, 0] - pole[:, 0, 3]) * self.px
            self.assertGreater((sign * dx[sample]).min(), 3.0, side)
            hand = w[:, a.names[side + "Grasp"], :3, 3]
            axis = pole[:, :3, 1]
            axis = axis / np.linalg.norm(axis, axis=1, keepdims=True)
            gap = (
                np.linalg.norm(np.cross(hand - pole[:, :3, 3], axis), axis=1) * self.px
            )
            self.assertLess(gap[0], 3.2, side)
            self.assertGreater(gap[np.searchsorted(t, 3.0)], 7.0, side)
        for m in w[t >= drop.IMPACT + 1.0e-4]:
            shaft = prop(a, m, "Staff", self.px)[0]
            self.assertLess(shaft[:, 1].min(), 0.085)

    def test_joint_speed(self):
        t, tr, _ = read_tracks(self.actor, self.clips[drop.DROP])
        for joint in (*fall.BONES, "Bow", "Staff"):
            q = Rotation.from_quat(tr[joint, "rotation"])
            speed = np.rad2deg((q[:-1].inv() * q[1:]).magnitude()) / np.diff(t)
            self.assertLess(speed.max(), 1200, joint)


if __name__ == "__main__":
    unittest.main()

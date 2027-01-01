"""Check Robin's handspring at sprite times and throughout GLB playback."""

import os
import unittest

import numpy as np

import forest_back as back
import forest_fall as fall
import forest_rise as rise
from forest_flight import center_of_mass
from forest_sling import quiver
from guard_restore_playback import read_tracks
from skin import skin_frames
from sling_clearance import prop
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion, check_clearance

# Staff center relative to the anchor and signed direction from 16 views.
STOWED = np.array(
    [
        [-0.626353, -0.524874, -8.244262, 0.455292, 0.005146, -0.890327],
        [0.223325, 0.559632, -6.948937, 0.487536, -0.047119, -0.87183],
        [0.254957, 0.206157, -5.440794, 0.512245, -0.021902, -0.85856],
        [0.020033, 4.078272, 0.082796, 0.508807, -0.141869, -0.849111],
        [0.34974, 7.445516, -1.929721, 0.503124, -0.255447, -0.825599],
        [0.742664, 15.955272, -7.763008, 0.605016, -0.217818, -0.76584],
        [1.174163, 27.87744, -7.210344, 0.46311, 0.800175, 0.381117],
        [0.685156, 27.317106, -5.708025, 0.476157, 0.813671, 0.333487],
        [-0.039472, 30.889453, -7.918358, 0.502848, 0.847705, 0.168937],
        [0.094648, 36.650867, -4.615997, 0.453905, 0.864817, 0.21462],
    ]
)


class Controls(unittest.TestCase):
    def test_separate_ground_and_flight(self):
        data = rise.controls()[rise.RISE]
        n = data["steps"]
        path = fall.curve(data, rise.END, steps=n)
        height = rise.flight(data, rise.TAKEOFF, rise.LANDING, n)
        np.testing.assert_allclose(path(rise.END, 1), 0.0, atol=1e-10)
        values = height(np.arange(rise.END + 1))
        np.testing.assert_array_equal(np.flatnonzero(np.isfinite(values)), [12, 13, 14])
        self.assertRaises(
            ValueError, rise.flight, data, rise.TAKEOFF, rise.LANDING, n + 1
        )

    def test_matching_pose_ignores_quaternion_sign(self):
        key = ("Hips", "rotation")
        a = {key: np.array([[0.0, 0.0, 0.0, 1.0]])}
        rise.match_rest(a, {key: -a[key]})
        np.testing.assert_array_equal(a[key], [[0.0, 0.0, 0.0, 1.0]])
        self.assertRaises(ValueError, rise.match_rest, a, {})
        self.assertRaises(
            ValueError, rise.match_rest, a, {key: np.array([[1.0, 0.0, 0.0, 0.0]])}
        )


class Recovery(EquippedMotion, SampledMotion):
    """Test the held and unarmed get-ups on their own source clocks."""

    bind_translations = ()

    def test_clock_and_rest(self):
        for name in self.actions:
            clip = self.clips[name]
            fall.check_clock(name, clip["extras"], self.motion.ACTIONS)
            _, rest, _ = read_tracks(self.actor, self.clips[self.rest])
            _, tr, _ = read_tracks(self.actor, clip)
            for node in self.bind_translations:
                self.assertNotIn((node, "translation"), rest)
                rest[node, "translation"] = np.asarray(
                    self.actor.nodes[self.actor.names[node]].translation
                )[None]
            self.assertEqual(rest.keys(), tr.keys())
            for key, values in tr.items():
                target = rest[key][-1]
                if key[1] == "rotation" and values[0] @ target < 0:
                    target = -target
                np.testing.assert_allclose(
                    values[0], target, atol=1e-6, err_msg=str(key)
                )
                np.testing.assert_array_equal(values[-1], values[-2])

    def test_clearance(self):
        def airborne(name, i):
            t = self.clock[name][i] * 25
            # The quiver can take the weight as Robin rocks onto his back.
            # Require physical contact with the ground at each such sample.
            if t < 2.0:
                q, _ = quiver(self.actor, self.poses[name][i], self.px)
                return q[:, 1].min() < 0.002
            return self.motion.TAKEOFF < t < self.motion.LANDING

        a = self.actor
        check_clearance(self, a, self.px, self.poses, airborne=airborne)
        for name, w in self.poses.items():
            for i, m in enumerate(w):
                q, _ = quiver(a, m, self.px)
                self.assertGreater(q[:, 1].min(), -0.002, (name, i, "quiver"))
                for node in ("Bow", "Top string", "Bottom string"):
                    v, _ = prop(a, m, node, self.px)
                    self.assertGreater(v[:, 1].min(), -0.001, (name, i, node))

    def test_takeoff_and_landing(self):
        for name, w in self.poses.items():
            h = center_of_mass(self.actor, w) * self.px
            self.assertGreater(h[-1, 2] - h[0, 2], 29.0)
            self.assertLess(h[0, 1], 9.2)
            self.assertGreater(h[-1, 1], 30.0)
            t = self.clock[name] * 25
            j = np.argmin(abs(t - (self.motion.TAKEOFF + 2)))
            v = next(iter(skin_frames(self.actor, w[j : j + 1], self.px)))
            self.assertGreater(v[:, 1].min(), 1.0)
            for side in ("Left", "Right"):
                foot = w[:, self.actor.names[side + "Foot"], :3, 3] * self.px
                self.assertGreater(foot[t < self.motion.TAKEOFF, 1].max(), h[-1, 1])
                self.assertLess(foot[t >= self.motion.LANDING, 1].max(), 8.0)


@unittest.skipUnless(os.getenv("FOREST_RISE"), "Set FOREST_RISE to the exported GLB")
class Playback(Recovery, unittest.TestCase):
    variable = "FOREST_RISE"
    previous = "FOREST_BEFORE_RISE"
    actions = tuple(rise.ACTIONS)
    motion = rise
    rest = back.REST

    def test_staff_path(self):
        ticks = np.r_[0, 1, 4, 8, 11, 13, 15, 17, 21, 24]
        self.check_lines(rise.RISE, ticks, STOWED, 1.65)


if __name__ == "__main__":
    unittest.main()

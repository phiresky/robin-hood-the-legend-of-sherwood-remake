"""Validate the common landing, the loose bow and the staff's traced endpoints."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_fall as fall
from forest_flight import center_of_mass
from guard_restore_playback import read_tracks
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Centers and signed directions measured from all sixteen original views.
STANDING = np.array(
    [
        [-2.16552, 34.601785, -2.599107, 0.466984, 0.73461, 0.492213],
        [-2.260844, 30.243016, -5.372993, 0.459926, 0.782974, 0.418832],
        [-2.293616, 22.810174, -3.355811, 0.450674, 0.677612, 0.581149],
        [-2.107973, 22.846883, -3.679672, 0.425491, 0.68848, 0.587327],
        [-2.025069, 22.60987, -3.885612, 0.401209, 0.643568, 0.651807],
        [-2.132647, 19.021119, 2.302445, 0.411317, 0.487548, 0.77014],
        [-2.244771, 7.829156, 6.060433, 0.507438, 0.175742, 0.843577],
        [-2.908129, 7.834941, 9.972641, 0.514367, 0.027994, 0.857113],
    ]
)
CROUCHING = np.array(
    [
        [-1.470326, 23.506674, -1.101758, 0.464242, 0.543913, 0.699026],
        [-2.122626, 22.462434, -3.421658, 0.426181, 0.688082, 0.587293],
        [-2.236539, 20.490528, -0.165898, 0.41703, 0.597365, 0.685012],
    ]
)


class Controls(unittest.TestCase):
    def test_clock_and_events(self):
        for name, (action, frames) in fall.ACTIONS.items():
            raw = {
                "actionId": action,
                "frames": frames,
                "actionDone": len(frames) - 1,
                "loop": False,
            }
            fall.check_clock(name, raw)
            for key, other in (
                ("loop", True),
                ("actionId", action + 1),
                ("actionDone", -1),
                ("frames", frames[1:]),
            ):
                with self.assertRaises(ValueError):
                    fall.check_clock(name, {**raw, key: other})

    def test_spline_join_and_stop(self):
        data = fall.controls()
        u = fall.curve(data[fall.UPRIGHT], fall.END)
        c = fall.curve(data[fall.CROUCHED], fall.PREFIX, u)
        np.testing.assert_array_equal(c(0, 1), 0.0)
        for k in (0, 1):
            np.testing.assert_allclose(c(fall.PREFIX, k), u(fall.JOIN, k), atol=1.0e-10)
        np.testing.assert_allclose(u(fall.END, 1), 0.0, atol=1.0e-10)
        with self.assertRaises(ValueError):
            fall.curve(data[fall.CROUCHED], fall.PREFIX)

    def test_invalid_controls(self):
        data = fall.controls()[fall.UPRIGHT]
        with self.assertRaises(ValueError):
            fall.curve({**data, "joints": {}}, fall.END)
        data["bow"][1][0] = float("nan")
        with self.assertRaises(ValueError):
            fall.curve(data, fall.END)

    def test_interpolation_is_independent_of_quaternion_sign(self):
        key = "Hips", "rotation"
        q = Rotation.from_euler("x", [[30.0], [60.0]], degrees=True).as_quat().copy()
        q[1] *= -1.0
        v = fall.midpoints({key: q[:1]}, {key: q[1:]})[key]
        np.testing.assert_allclose(
            v, Rotation.from_euler("x", [[45.0]], degrees=True).as_quat()
        )


@unittest.skipUnless(os.getenv("FOREST_FALL"), "Set FOREST_FALL to the exported GLB")
class Playback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_FALL"
    previous = "FOREST_BEFORE_FALL"
    actions = tuple(fall.ACTIONS)

    def test_common_landing(self):
        pairs = {}
        for name in self.actions:
            clip = self.clips[name]
            fall.check_clock(name, clip["extras"])
            t, tr, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            native = game_keys(clip["extras"], t)
            pairs[name] = t, tr, native
            for key, v in tr.items():
                np.testing.assert_array_equal(v[-1], v[-2], err_msg=str((name, key)))
            self.assertEqual(len(native), len(fall.ACTIONS[name][1]) + 1)

        t, a, ai = pairs[fall.UPRIGHT]
        p, b, bi = pairs[fall.CROUCHED]
        _, c, _ = pairs[fall.REST]
        self.assertEqual(a.keys(), b.keys())
        self.assertEqual(b.keys(), c.keys())
        left, right = ai[5], bi[3]
        np.testing.assert_allclose(t[left:] - t[left], p[right:] - p[right], atol=1e-7)
        for key in a:
            for x, y in ((a[key][left:], b[key][right:]), (a[key][-2:], c[key])):
                if key[1] == "rotation" and x[0] @ y[0] < 0:
                    y = -y
                np.testing.assert_array_equal(x, y, err_msg=str(key))

    def test_staff_registration(self):
        self.check_lines(
            fall.UPRIGHT, np.array([0, 3, 5, 9, 12, 14, 16, 19]), STANDING, 1.1
        )
        self.check_lines(
            fall.CROUCHED,
            np.array([0, 2, 4, 7, 9, 12]),
            np.vstack((CROUCHING, STANDING[5:])),
            1.1,
        )

    def test_transfer(self):
        # The first contact with the knees should interrupt the fall.
        name = fall.UPRIGHT
        t = self.clock[name] * 25
        center = center_of_mass(self.actor, self.poses[name]) * self.px
        h = np.interp([0, 5, 10, 16, 19], t, center[:, 1])
        self.assertGreater(h[0] - h[1], 12)
        self.assertLess(abs(h[1] - h[2]), 1.2)
        self.assertGreater(h[2] - h[3], 8)
        self.assertLess(h[-1], 7)
        self.assertGreater(center[-1, 2] - center[0, 2], 24)

    def test_joint_speed(self):
        for name in self.actions:
            t, tr, _ = read_tracks(self.actor, self.clips[name])
            for joint in (*fall.BONES, "Bow", "Staff"):
                q = Rotation.from_quat(tr[joint, "rotation"])
                speed = np.rad2deg((q[:-1].inv() * q[1:]).magnitude()) / np.diff(t)
                self.assertLess(speed.max(), 1550, (name, joint))


if __name__ == "__main__":
    unittest.main()

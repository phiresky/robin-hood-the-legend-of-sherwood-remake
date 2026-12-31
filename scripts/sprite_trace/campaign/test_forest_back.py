"""Verify the playback of Robin's two backward falls and resting poses."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_back as back
import forest_fall as fall
from forest_flight import center_of_mass
from forest_sling import quiver
from guard_restore_playback import read_tracks
from sling_clearance import prop
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Staff center relative to the sprite anchor, then the signed unit
# direction from the sixteen silhouettes. Use the actual shaft length
# even where part of the lower end is hidden by the ground.
STANDING = np.array(
    [
        [0.428782, 36.344323, -9.10259, 0.565936, 0.729966, 0.383232],
        [0.545217, 32.107036, -6.553534, 0.539202, 0.841744, -0.026972],
        [-0.729452, 27.015603, -8.692991, 0.481767, 0.835024, -0.265774],
        [-0.92026, 19.977009, -10.663976, 0.473952, 0.6191, -0.626166],
        [-0.665453, 0.90351, -9.962372, 0.454687, 0.052939, -0.889077],
        [-0.572376, -0.568452, -8.303603, 0.455239, 0.010221, -0.890311],
        [-0.626353, -0.524874, -8.244262, 0.455292, 0.005146, -0.890327],
    ]
)
CROUCHING = np.array(
    [
        [0.902781, 21.660721, -2.767022, 0.564604, 0.653381, 0.504298],
        [2.322534, 20.454985, -7.374323, 0.67336, 0.69451, -0.25346],
        [-0.247896, 20.374109, -9.086852, 0.560182, 0.659564, -0.50117],
        [-0.808493, 20.447085, -10.531594, 0.554708, 0.640959, -0.530538],
    ]
)
EXTENDED = np.array([[-0.739384, -0.300286, -7.744578, 0.462745, -0.000534, -0.886491]])


class Controls(unittest.TestCase):
    def test_matched_landing(self):
        data = back.controls()
        u, c = back.curves(data)
        for k in (0, 1):
            np.testing.assert_allclose(c(back.PREFIX, k), u(back.JOIN, k), atol=1.0e-10)
        np.testing.assert_allclose(u(back.END, 1), 0.0, atol=1.0e-10)
        self.assertNotIn(back.REST, data)
        self.assertEqual(len(data[back.DEAD]["travel"]), 1)

    def test_reject_wrong_transition(self):
        action, frames = back.ACTIONS[back.UPRIGHT]
        extra = {"actionId": action, "actionDone": 6, "frames": frames, "loop": False}
        fall.check_clock(back.UPRIGHT, extra, back.ACTIONS)
        with self.assertRaises(ValueError):
            fall.check_clock(back.CROUCHED, extra, back.ACTIONS)
        with self.assertRaises(ValueError):
            fall.check_clock(
                back.UPRIGHT,
                {**extra, "frames": [[1, 0, 0], *frames[1:]]},
                back.ACTIONS,
            )


@unittest.skipUnless(os.getenv("FOREST_BACK"), "Set FOREST_BACK to the exported GLB")
class Playback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_BACK"
    previous = "FOREST_BEFORE_BACK"
    actions = tuple(back.ACTIONS)

    def test_common_landing(self):
        result = {}
        for name in self.actions:
            clip = self.clips[name]
            fall.check_clock(name, clip["extras"], back.ACTIONS)
            self.check_contact(name)
            t, tr, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            native = game_keys(clip["extras"], t)
            self.assertEqual(len(native), len(back.ACTIONS[name][1]) + 1)
            result[name] = t, tr, native
            for key, v in tr.items():
                np.testing.assert_array_equal(v[-1], v[-2], err_msg=str((name, key)))
        t, a, ai = result[back.UPRIGHT]
        p, b, bi = result[back.CROUCHED]
        _, c, _ = result[back.REST]
        self.assertEqual(a.keys(), b.keys())
        self.assertEqual(b.keys(), c.keys())
        left, right = ai[4], bi[4]
        np.testing.assert_allclose(
            t[left:] - t[left], p[right:] - p[right], atol=1.0e-7
        )
        for key in a:
            for x, y in ((a[key][left:], b[key][right:]), (a[key][-2:], c[key])):
                if key[1] == "rotation" and x[0] @ y[0] < 0:
                    y = -y
                np.testing.assert_array_equal(x, y, err_msg=str(key))

    def test_staff_registration(self):
        self.check_lines(
            back.UPRIGHT, np.array([0, 4, 6, 8, 10, 12, 15]), STANDING, 1.25
        )
        self.check_lines(
            back.CROUCHED,
            np.array([0, 2, 4, 6, 8, 10, 13]),
            np.vstack((CROUCHING, STANDING[4:])),
            1.25,
        )
        self.check_lines(back.REST, np.array([0]), STANDING[-1:], 0.87)
        self.check_lines(back.DEAD, np.array([0]), EXTENDED, 0.87)

    def test_visible_equipment_support(self):
        a = self.actor
        for name, w in self.poses.items():
            for j, m in enumerate(w):
                q, _ = quiver(a, m, self.px)
                self.assertGreater(q[:, 1].min(), -0.001, (name, j, "quiver"))
                for node in ("Bow", "Top string", "Bottom string"):
                    v, _ = prop(a, m, node, self.px)
                    self.assertGreater(v[:, 1].min(), -0.001, (name, j, node))

    def test_knees_and_direction(self):
        for name in (back.UPRIGHT, back.CROUCHED):
            w = self.poses[name]
            h = center_of_mass(self.actor, w) * self.px
            self.assertGreater(h[0, 2] - h[-1, 2], 27)
            self.assertLess(h[-1, 1], 9.2)
            if name == back.CROUCHED:
                self.assertGreater(h[:, 1].max() - h[0, 1], 3.7)
            else:
                self.assertGreater(h[0, 1], 30)

        def bend(name, side):
            w = self.poses[name][0]
            hip, knee, ankle = (
                w[self.actor.names[side + j], :3, 3] for j in ("UpLeg", "Leg", "Foot")
            )
            u = knee - hip
            v = ankle - knee
            return np.rad2deg(
                np.arccos(
                    np.clip(u @ v / (np.linalg.norm(u) * np.linalg.norm(v)), -1.0, 1.0)
                )
            )

        for side in ("Left", "Right"):
            self.assertGreater(bend(back.REST, side), bend(back.DEAD, side) + 8.0, side)

    def test_joint_speed(self):
        for name in self.actions:
            t, tr, _ = read_tracks(self.actor, self.clips[name])
            for joint in (*fall.BONES, "Bow", "Staff"):
                q = Rotation.from_quat(tr[joint, "rotation"])
                speed = np.rad2deg((q[:-1].inv() * q[1:]).magnitude()) / np.diff(t)
                self.assertLess(speed.max(), 1450, (name, joint))


if __name__ == "__main__":
    unittest.main()

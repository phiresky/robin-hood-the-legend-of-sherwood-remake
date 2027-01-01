"""Check both outcomes of the armed fall and the hand-driven staff."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_back as back
import forest_fall as fall
import forest_knockback as hit
from forest_sling import quiver
from guard_restore_playback import read_tracks
from leg_posture import orientation
from sling_clearance import prop
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Triangulated center and direction of the staff in sprite pixels. Match
# signs between frames to distinguish a continuous swing from a half-turn.
FALLING = np.array(
    [
        [-12.495179, 25.418955, 4.467275, -0.089632, -0.386417, -0.917959],
        [-8.527523, 36.148912, 11.85904, -0.160371, -0.974727, 0.155524],
        [-5.88866, 46.538813, 3.530269, 0.021149, -0.215985, 0.976168],
        [-4.764047, 39.768864, 2.327537, -0.40573, -0.454376, 0.793049],
        [-3.972629, 21.663291, -2.076968, -0.632465, -0.171465, 0.755373],
        [-2.019882, 14.322092, -6.85747, -0.545196, -0.018235, 0.83811],
        [-1.787157, 8.274158, -4.902628, -0.436349, -0.06396, 0.897502],
    ]
)
EXTENDED = np.array([[-1.245358, 8.67623, -4.826881, -0.434943, -0.046305, 0.899267]])


class Controls(unittest.TestCase):
    def test_staff_is_driven_once(self):
        data = hit.controls()
        self.assertEqual(set(data), {hit.FALL, hit.DEAD})
        path = fall.curve(data[hit.FALL], back.END, external_staff=True)
        np.testing.assert_allclose(path(back.END, 1), 0.0, atol=1e-10)
        for name, row in data.items():
            n = 1 if name == hit.DEAD else 2 * back.END + 1
            self.assertEqual(len(row["travel"]), n)
            np.testing.assert_array_equal(np.array(row["curl"])[:, 1], 1)
            with self.assertRaises(ValueError):
                fall.rows({**row, "staff": np.zeros((n, 6))}, n, external_staff=True)


class ArmedFall(EquippedMotion, SampledMotion):
    """Both weapon states have a fall, its unconscious hold and a second rest."""

    max_bow_speed = 1450

    def test_common_landing(self):
        poses = {}
        for name in self.actions:
            clip = self.clips[name]
            fall.check_clock(name, clip["extras"], self.definitions)
            t, tr, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            native = game_keys(clip["extras"], t)
            self.assertEqual(len(native), len(self.definitions[name][1]) + 1)
            for key, v in tr.items():
                np.testing.assert_array_equal(v[-1], v[-2], err_msg=str((name, key)))
            poses[name] = tr
        end, rest, dead = (poses[name] for name in self.actions)
        self.assertEqual(end.keys(), rest.keys())
        for key in end:
            last = end[key][-2:]
            still = rest[key]
            if key[1] == "rotation" and last[0] @ still[0] < 0:
                still = -still
            np.testing.assert_array_equal(last, still, err_msg=str(key))
        for side in ("Left", "Right"):
            key = side + "Leg", "rotation"
            difference = Rotation.from_quat(rest[key][0]).inv() * Rotation.from_quat(
                dead[key][0]
            )
            self.assertGreater(np.rad2deg(difference.magnitude()), 24)

    def test_visible_equipment_support(self):
        a = self.actor
        for name, w in self.poses.items():
            for j, m in enumerate(w):
                q, _ = quiver(a, m, self.px)
                self.assertGreater(q[:, 1].min(), -0.001, (name, j, "quiver"))
                for node in ("Bow", "Top string", "Bottom string"):
                    v, _ = prop(a, m, node, self.px)
                    self.assertGreater(v[:, 1].min(), -0.001, (name, j, node))

    def test_joint_speed(self):
        t, tr, _ = read_tracks(self.actor, self.clips[self.actions[0]])
        for joint in (*fall.BONES, "Bow", "Staff"):
            q = Rotation.from_quat(tr[joint, "rotation"])
            speed = np.rad2deg((q[:-1].inv() * q[1:]).magnitude()) / np.diff(t)
            limit = self.max_bow_speed if joint == "Bow" else 1450
            self.assertLess(speed.max(), limit, joint)


@unittest.skipUnless(
    os.getenv("FOREST_KNOCKBACK"), "Set FOREST_KNOCKBACK to the exported GLB"
)
class Playback(ArmedFall, unittest.TestCase):
    variable = "FOREST_KNOCKBACK"
    previous = "FOREST_BEFORE_KNOCKBACK"
    definitions = hit.ACTIONS
    actions = tuple(hit.ACTIONS)
    gripping_sides = ("Right",)

    def test_staff_registration(self):
        self.check_lines(hit.FALL, np.array([0, 4, 6, 8, 10, 12]), FALLING[:-1], 0.5)
        self.check_lines(hit.FALL, np.array([15]), FALLING[-1:], 1.94)
        self.check_lines(hit.REST, np.array([0]), FALLING[-1:], 1.94)
        self.check_lines(hit.DEAD, np.array([0]), EXTENDED, 2.32)

    def check_slide(self, name, side, station):
        self.assertLess(np.abs(station).max(), 0.025, name)
        w = self.poses[name]
        hand = orientation(w[:, self.actor.names[side + "Hand"]])
        shaft = orientation(w[:, self.actor.names["Staff"]])
        relative = hand.swapaxes(1, 2) @ shaft
        rotation = Rotation.from_matrix(relative)
        slip = (rotation[0].inv() * rotation).magnitude()
        self.assertLess(np.degrees(slip).max(), 0.12, name)


if __name__ == "__main__":
    unittest.main()

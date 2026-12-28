"""Regression checks for shield fitting and the two playback paths."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from shield_playback import playback_arcs
from shield_refine import blend, punch


class ShieldMotionTests(unittest.TestCase):
    def test_blend_uses_short_arc_and_leaves_end_sample(self):
        key = "Hips", "rotation"
        loc = "Hips", "translation"
        orig = {
            key: Rotation.from_euler("x", [[175]] * 4, degrees=True).as_quat(),
            loc: np.zeros((4, 3)),
        }
        tr = {
            key: Rotation.from_euler("x", [[-175]] * 4, degrees=True).as_quat(),
            loc: np.ones((4, 3)),
        }
        blend(tr, orig, np.array([0.0, 0.5, 1.0]))
        expected = Rotation.from_euler("x", [[175], [180], [185], [185]], degrees=True)
        np.testing.assert_allclose(
            (Rotation.from_quat(tr[key]).inv() * expected).magnitude(), 0, atol=1e-7
        )
        np.testing.assert_allclose(tr[loc][:, 0], [0, 0.5, 1, 1])

    def test_refined_arcs_leave_base_export_unchanged(self):
        base = playback_arcs(False).copy()
        other = playback_arcs(True)
        self.assertIn(("DrinkingAle", 8), base)
        self.assertNotIn(("DrinkingAle", 8), other)
        self.assertIn(("Pointing", 8), other)
        self.assertEqual(playback_arcs(False), base)

    def test_extension_is_held_even_if_solver_moves_the_two_keys_apart(self):
        c = SimpleNamespace(extras={"frames": list(range(8))})
        tr = {
            ("Hips", "translation"): np.zeros((9, 3)),
            ("Shield", "translation"): np.zeros((9, 3)),
            ("Shield", "rotation"): np.tile([0.0, 0.0, 0.0, 1.0], (9, 1)),
        }

        def move(*args, **kwargs):
            tr["Hips", "translation"][3:5, 0] = [1, 2]

        with patch("shield_refine.prop_scale", return_value=32), patch(
            "shield_refine.solve", side_effect=move
        ), patch("shield_refine.fit"):
            punch(None, "Soldier A00", c, None, tr)
        for v in tr.values():
            np.testing.assert_allclose(v[3], v[4])
        self.assertAlmostEqual(tr["Hips", "translation"][4, 0], 0.73)
        c.extras["frames"].pop()
        with self.assertRaises(ValueError):
            punch(None, "Soldier A00", c, None, tr)

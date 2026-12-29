"""Action-specific contact and timing invariants without campaign files."""

import unittest
from unittest.mock import patch

import numpy as np

from duelist_actions import basis, dense, targets


class ActionTargets(unittest.TestCase):
    def test_scatlock_repeats_impact_and_retracts_gesture(self):
        hit = targets("Scatlock", "Hitting")
        point = targets("Scatlock", "Pointing")
        self.assertEqual(len(hit), 6)
        self.assertEqual(len(point), 6)
        self.assertEqual(hit[2], hit[3])
        self.assertEqual(point, point[::-1])
        self.assertGreater(point[2][2][2], point[0][2][2] + 10)
        self.assertIsNone(targets("Trainer", "Hitting"))

    def test_trainer_reverses_lift_and_shares_carry_target(self):
        for carrier, count in (("LittleJohn", 5), ("PeasantC", 3)):
            lift = targets("Trainer", "BeingLifted" + carrier)
            self.assertEqual(len(lift), count)
            self.assertEqual(targets("Trainer", "BeingDropped" + carrier), lift[::-1])
            self.assertEqual(targets("Trainer", "BeingCarried" + carrier), lift[-1:])
            normal = np.array([row[3] for row in lift])
            y = np.cross(normal, np.cross([0, 1, 0], normal))
            actual = basis(y, normal).as_matrix()
            np.testing.assert_allclose(
                actual[:, :, 2], normal / np.linalg.norm(normal, axis=1)[:, None]
            )
            np.testing.assert_allclose(np.linalg.det(actual), 1.0)

    def test_native_keys_preserved_when_only_right_palm_holds(self):
        keys = np.array([0.0, 0.08, 0.20], dtype=np.float32)
        name = ("Axe", "translation")
        tr = {name: np.zeros((3, 3), dtype=np.float32)}

        def lock(_actor, bank, tracks, px, hands, masks):
            self.assertTrue(masks["Right"].all())
            self.assertFalse(masks["Left"].any())
            n = len(tracks[name])
            drift = np.zeros(n)
            if n == 2:
                drift[0] = 1
                tracks[name][0, 0] = 1
            return drift, np.zeros(n)

        with patch(
            "duelist_actions.separate",
            side_effect=lambda a, t, *args: np.zeros(len(t[name]), bool),
        ), patch("duelist_actions.seat", side_effect=lock):
            t, updated = dense(
                None,
                "Scatlock",
                keys,
                tr,
                {name: "LINEAR"},
                32,
                {"Right": None, "Left": None},
                None,
                {"Right"},
            )
        np.testing.assert_array_equal(t[[0, 2, 3]], keys)
        np.testing.assert_array_equal(updated[name][:, 0], [0, 1, 0, 0])

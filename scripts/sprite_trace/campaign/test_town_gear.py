"""RobinTown sword and belt contact checks."""

import unittest

import numpy as np

from pixel_guard import _contact, town_sheathed


class TownSword(unittest.TestCase):
    def test_only_exactly_seated_swords(self):
        hips = np.tile(np.eye(4), (5, 1, 1))
        sheath = hips.copy()
        sheath[:, 0, 3] = 0.2264
        sheath[3, 0, 3] = 0.4
        sword = sheath.copy()
        sword[:, :2, :2] *= -1
        sword[:, 1, 3] += 0.1181
        sword[1, 2, 3] += 0.01
        sword[2, :2, :2] *= -1
        sheath[4, :3, :3] = 0
        np.testing.assert_array_equal(
            town_sheathed(sword, sheath, hips), [True, False, False, False, False]
        )

    def test_nearby_glove_can_only_leave_sheathed_blade(self):
        def props(stored, gap):
            return (
                np.array([True]),
                np.array([[11.0, gap]]),
                np.array([stored]),
                np.zeros((1, 2, 3)),
            )

        def check(before, after):
            empty = np.array([], int)
            return _contact("RobinTown", "Sword", before, after, empty, empty, empty)

        self.assertIsNone(check(props(True, 3), props(True, 10)))
        self.assertIn("grip", check(props(False, 3), props(False, 10)))
        self.assertIn("sheath", check(props(True, 3), props(False, 3)))
        self.assertIn("sheath", check(props(False, 3), props(True, 3)))

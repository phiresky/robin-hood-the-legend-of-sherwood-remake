"""RobinTown sword, belt and archery contact checks."""

import unittest

import numpy as np

from pixel_guard import _contact, town_sheathed
from town_contacts import REST, contacts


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


class TownArcher(unittest.TestCase):
    def setUp(self):
        names = (
            "LeftHand",
            "LeftForeArm",
            "RightHand",
            "RightForeArm",
            "Bow",
            "Upper string",
            "Lower string",
            "Arrow",
        )
        self.ids = {name: i for i, name in enumerate(names)}
        w = self.w = np.tile(np.eye(4), (5, len(names), 1, 1))
        w[:, 0, 0, 3] = -0.05
        w[:, 1, 0, 3] = -0.25
        w[:, 2, 2, 3] = -0.75
        w[:, 3, 2, 3] = -0.95
        w[:, 7, 2, 3] = -0.70
        shaft = REST / 32 - w[0, 7, :3, 3]
        w[0, 7, :3, 1] = 0.44 * shaft / np.linalg.norm(shaft)
        w[1:, 7, :3, :3] = 0
        for i, sign in ((5, 1), (6, -1)):
            w[:, i, 1, 3] = sign * 0.356 * 1.78
            w[:, i, 2, 3] = -0.129 * 1.78
            w[:, i, 1, 1] = -sign * 0.356 * 1.78 / 1.79
            w[0, i, 2, 1] = (-0.70 + 0.129 * 1.78) / 1.79

    def reason(self, event=1):
        return contacts("ShootingWithBowAnonymous", event, self.w, self.ids, 32)

    def test_release(self):
        self.assertIsNone(self.reason())
        self.assertIn("release", self.reason(2))
        self.w[1, 7] = self.w[0, 7]
        self.assertIn("visibility", self.reason())

    def test_moving_rest(self):
        self.w[0, 7, 0, 1] *= -1
        self.assertIn("rest", self.reason())

    def test_draw_hand_and_string(self):
        self.w[0, 5, 2, 1] += 0.04
        self.assertIn("nock", self.reason())
        self.w[0, 2, 2, 3] += 0.06
        self.assertIn("Right grip", self.reason())

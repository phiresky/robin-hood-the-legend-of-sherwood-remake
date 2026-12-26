"""Regression cases for stance fitting and independent transition keys."""

import unittest

import numpy as np

from motion_arrow import select as arrows
from motion_cast import select
from motion_feet import support
from motion_seams import correspondence


class MotionTest(unittest.TestCase):
    def test_wrap_contact_uses_distance_entering_first_pose(self):
        points = np.array([[0, 2, 0], [0, 2, -3], [0, 7, 0], [0, 2, 4]], dtype=float)
        change = support(points, [4, 3, 2, 2])
        np.testing.assert_allclose(change, 0, atol=1e-10)

    def test_drift_reduces_without_moving_an_airborne_foot(self):
        points = np.array([[0, 2, 1], [1, 2, -4], [0, 7, 0], [0, 2, 4]], dtype=float)
        change = support(points, [4, 3, 2, 2])
        adjusted = points + change
        np.testing.assert_allclose(change[2], 0, atol=1e-10)
        self.assertLess(np.linalg.norm(adjusted[1] - adjusted[0] + [0, 0, 3]), 0.3)

    def test_matching_images_require_all_offsets_and_facings(self):
        rest = [[[0, 5, str(i)]] for i in range(16)]
        trans = [[[0, 5, str(i)], [0, 5, str(i)]] for i in range(16)]
        self.assertEqual(correspondence(rest, trans), {0: 0, 1: 0})
        trans[15][0][0] = 1
        self.assertEqual(correspondence(rest, trans), {1: 0})
        self.assertFalse(correspondence(rest, trans[:-1]))

    def test_do_not_draw_a_shaft_in_placeholder_or_mounted_actions(self):
        self.assertEqual(arrows("MerryManStaff", {"ExtractingArrowBow"})[0], set())
        self.assertEqual(arrows("Knight01", {"ExtractingArrowSword"})[0], set())

    def test_solving_multiple_attachments(self):
        actions = {
            "TransitionLoadingBow",
            "ExtractingArrowBow",
            "WalkingUpright",
            "WaitingHidden",
        }
        self.assertEqual(select("Archer00", actions)[0], actions - {"WaitingHidden"})

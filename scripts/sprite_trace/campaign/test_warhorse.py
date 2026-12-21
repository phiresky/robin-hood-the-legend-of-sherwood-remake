"""Regression tests for the mounted leg solver."""

import unittest

import numpy as np

from warhorse import leg_ik


class LegTests(unittest.TestCase):
    def test_contact_and_flexion(self):
        origin = np.array([0.11, 0.75, 0.3])
        mid = origin - [0, 0.36, 0]
        end = mid - [0, 0.28, 0]
        for front in (True, False):
            for height in (0.0, 0.28):
                target = np.array([0.11, height, 0.3])
                (root, upper), (knee, lower) = leg_ik(
                    origin, mid, end, origin, target, front
                )
                np.testing.assert_allclose(root + upper @ (mid - origin), knee)
                np.testing.assert_allclose(
                    knee + lower @ (end - mid), target, atol=1e-10
                )
                self.assertEqual(knee[2] > origin[2], front)

"""Sword placement checks independent of the installed game data."""

import unittest

import numpy as np

from soldier_b import ACTIONS, REACH, sword_pose


class SoldierTests(unittest.TestCase):
    def test_planted_idle(self):
        for name in ("WaitingUprightBored", "WaitingUprightBoredRandom"):
            for y in (0.55, 0.57, 0.60):
                grip, basis, _ = sword_pose(np.array([0, y, 0]), 1, name, 0, 6)
                tip = grip + REACH * basis[:, 1]
                self.assertAlmostEqual(tip[1], 0)
                self.assertGreater(tip[2], 0.15)

    def test_blade_direction(self):
        def axis(name):
            return sword_pose(np.zeros(3), 1, name, 0, 1)[1][:, 1]

        self.assertGreater(axis("WaitingUpright")[0], 0.85)
        self.assertGreater(axis("WaitingAlerted")[1], 0.95)
        self.assertGreater(axis("WaitingSword")[1], 0.95)
        self.assertLess(axis("WaitingSword")[0], 0)

    def test_transition_ends(self):
        def pose(name, k=0):
            pos, rot, _ = sword_pose(np.array([0, 0.57, 0]), 1, name, k, 6)
            return np.column_stack([pos, rot])

        for a, b in (
            ("WaitingUprightBored", "WaitingUpright"),
            ("WaitingUpright", "WaitingAlerted"),
            ("WaitingSword", "ParryingSword"),
            ("WaitingSword", "Menacing"),
            ("WaitingUpright", "Sitting"),
        ):
            for src, dst in ((a, b), (b, a)):
                clip = "Transition" + src + dst
                np.testing.assert_allclose(pose(clip), pose(src), atol=1e-8)
                np.testing.assert_allclose(pose(clip, 5), pose(dst), atol=1e-8)
        for action in ACTIONS:
            for k in range(6):
                basis = pose(action, k)[:, 1:]
                np.testing.assert_allclose(basis.T @ basis, np.eye(3), atol=1e-8)
                self.assertAlmostEqual(np.linalg.det(basis), 1)

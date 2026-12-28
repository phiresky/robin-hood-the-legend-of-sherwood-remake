"""Numerically check shield rotation derivatives at small and large angles."""

import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from pixel_guard import _contact
from shield_fit import clearance, parry_travel, rotation_gradient


class ShieldTests(unittest.TestCase):
    def test_parry_travel(self):
        rotation = np.repeat(np.eye(3)[None], 5, axis=0)
        p = np.zeros((5, 3))
        p[3:, 0] = 56
        self.assertEqual(parry_travel(p, rotation)[0], 0)
        p[3:, 0] += 2
        cost, shift, moment = parry_travel(p, rotation)
        self.assertAlmostEqual(cost, 76)
        np.testing.assert_allclose(shift.sum(0), 0)
        np.testing.assert_allclose(moment.sum(0), 0)
        self.assertGreater(shift[3, 0], 0)
        with self.assertRaises(ValueError):
            parry_travel(p[:4], rotation[:4])

    def test_only_assigned_hand_can_hold_prop(self):
        def snapshot(right, left):
            return (
                np.ones(1, bool),
                np.array([[right, left]]),
                np.zeros(1, bool),
                np.zeros((1, 2, 3)),
            )

        def check(name, old, new):
            return _contact("Soldier A00", name, old, new, [], [], [])

        near = snapshot(1, 1)
        right = snapshot(1, 8)
        left = snapshot(8, 1)
        self.assertIsNone(check("Shield", near, left))
        self.assertIsNone(check("Sword", near, right))
        self.assertIn("grip", check("Shield", left, right))
        self.assertIn("grip", check("Sword", right, left))

    def test_clearance(self):
        joints = np.array([[[1.0, 2.0, 1.0], [3.0, 1.0, -4.0]]])

        def loss(x):
            normal = Rotation.from_rotvec(x[3:]).as_matrix()[:, 2]
            return clearance(x[None, :3], normal[None], joints, [1.0, 1.0])

        cost, shift, moment = loss(np.zeros(6))
        self.assertEqual(cost, 160)
        numeric = [(loss(d)[0] - loss(-d)[0]) / 2e-6 for d in np.eye(6) * 1e-6]
        np.testing.assert_allclose(np.r_[shift[0], moment[0]], numeric, atol=1e-7)
        self.assertEqual(loss(np.array([0.0, 0.0, 3.0, 0.0, 0.0, 0.0]))[0], 0)

    def test_world_torque(self):
        y = np.array(
            [[0.0, 0.0, 0.0], [1e-8, 0.0, 0.0], [0.6, -1.1, 0.2], [-2.8, 0.4, -0.6]]
        )
        points = np.array([[1.0, -15.0, 3.0], [2.0, 12.0, 2.0]])
        force = np.random.default_rng(42).normal(size=(len(y), 2, 3))

        def arms(x):
            return points @ Rotation.from_rotvec(x).as_matrix().transpose(0, 2, 1)

        torque = np.cross(arms(y), force).sum(1)
        numeric = np.column_stack(
            [
                ((arms(y + d) - arms(y - d)) * force).sum((1, 2)) / 2e-6
                for d in np.eye(3) * 1e-6
            ]
        )
        np.testing.assert_allclose(rotation_gradient(y, torque), numeric, atol=1e-7)

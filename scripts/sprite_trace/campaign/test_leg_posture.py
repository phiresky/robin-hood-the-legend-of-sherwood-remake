"""Ankle articulation and contact tests for the biped pose pass."""

import unittest
from types import SimpleNamespace

import numpy as np
from leg_posture import (
    constrain,
    correct_side,
    degrees,
    relocate,
    soft_limit,
    transpose,
)
from scipy.spatial.transform import Rotation


def angle(axis, x):
    return Rotation.from_euler(axis, np.array(x)[:, None], degrees=True).as_matrix()


class Legs(unittest.TestCase):
    def test_limit_with_rotated_shin(self):
        shin = angle("y", [90, -120, 0, 45, 171, 23])
        foot = shin @ angle("x", [0, 36, 51, 100, 170, 180])
        fixed = soft_limit(shin, foot)
        np.testing.assert_allclose(fixed[:2], foot[:2], atol=1.0e-10)
        values = degrees(transpose(shin) @ fixed)
        self.assertLessEqual(values.max(), 60.0001)
        self.assertGreater(values[2], 50.9)
        self.assertLess(values[-2], 5)
        self.assertLess(values[-1], 1.0e-5)

    def test_link_length_and_bend_direction(self):
        hip = np.array([[0, 19, 0], [0, 20, 0]], float)
        knee = np.array([[0, 10, 5], [0, 10, 0]], float)
        foot = np.zeros((2, 3))
        desired = np.array([[2, 1.5, 2], [0, 2, 0]], float)
        m = np.broadcast_to(np.eye(3), (2, 3, 3)).copy()
        thigh, shin, new, ankle = relocate(hip, knee, foot, m, m, desired)
        np.testing.assert_allclose(ankle, desired, atol=1.0e-9)
        np.testing.assert_allclose(
            np.einsum("ijk,ik->ij", thigh, knee - hip), new - hip, atol=1.0e-9
        )
        np.testing.assert_allclose(
            np.einsum("ijk,ik->ij", shin, foot - knee), ankle - new, atol=1.0e-9
        )
        self.assertTrue((new[:, 2] > 0).all())

    def test_indeterminate_plane_is_rejected(self):
        v = np.zeros((1, 3))
        m = np.eye(3)[None]
        with self.assertRaises(ValueError):
            relocate(v, v + [0, -7, 4], v + [0, -14, 0], m, m, v)

    def test_toe_anchor_and_swing(self):
        hip = np.array([[0, 18, 0], [0, 28, 0]], float)
        knee = hip + np.array([0, -8, 6])
        foot = hip + np.array([0, -16, 0])
        thigh = angle("x", [-36.87] * 2)
        shin = angle("x", [36.87] * 2)
        shoe = shin @ angle("y", [92, 92])
        offset = np.array([0.0, -1.0, 2.0])
        anchor = foot + shoe @ offset
        before = shin.copy()
        _, lower, shoe, new = constrain(
            hip, knee.copy(), foot, thigh, shin.copy(), shoe, anchor, offset
        )
        actual = new + np.einsum("ijk,ik->ij", lower @ transpose(before), foot - knee)
        np.testing.assert_allclose(actual[0] + shoe[0] @ offset, anchor[0], atol=2.0e-4)
        np.testing.assert_allclose(actual[1], foot[1], atol=1.0e-8)
        self.assertTrue((degrees(transpose(lower) @ shoe) <= 60.0001).all())

    def test_untwist_without_changing_limb_lengths(self):
        names = ["Hips", "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase"]
        model = SimpleNamespace(
            names={n: i for i, n in enumerate(names)},
            nodes=[SimpleNamespace(name=n) for n in names],
        )
        bind = np.tile(np.eye(4), (5, 1, 1))
        bind[:, :3, 3] = [[0, 21, 0], [2, 21, 0], [2, 11, 0], [2, 1, 0], [2, 0, 2]]
        worlds = np.tile(bind, (3, 1, 1, 1))
        worlds[1:, 2, :3, :3] = angle("y", [175, -175])
        tr = {}
        stats = correct_side(model, worlds, "Left", 1.0, bind, tr)
        self.assertGreater(stats[:, 1].max(), 170)
        self.assertLess(stats[:, 2].max(), 10)
        self.assertEqual(set(tr), {(n, "rotation") for n in names[1:4]})
        for q in tr.values():
            np.testing.assert_allclose(np.linalg.norm(q, axis=1), 1)
            np.testing.assert_allclose(q[0], [0, 0, 0, 1], atol=1.0e-9)

"""Ground and equipment constraints for forest Robin."""

import unittest
from pathlib import Path

import numpy as np
from forest_balance import anchor_idle, balance
from forest_staff import PALMS, contacts, offsets
from halberd_hands import weights


class ForestStaff(unittest.TestCase):
    def test_strike_spacing_and_midpoint(self):
        right = np.array([-15.0, 3.0, 20.0])
        left = np.array([5.0, -8.0, -18.0])
        r, l = offsets(right, left)
        np.testing.assert_allclose(r + l, right + left)
        np.testing.assert_allclose(r - l, [6.8, 11.0, 22.0])

    def test_jump_and_transfer(self):
        for side in ("Right", "Left"):
            held = contacts("TransitionWaitingSwordJumpingLongSword", side, 4)
            self.assertTrue(np.all(held == (side == "Right")))
        np.testing.assert_array_equal(
            contacts("TransitionLoweringSword", "Left", 5), [1, 0, 1, 1, 0]
        )
        np.testing.assert_array_equal(
            contacts("TransitionRaisingSword", "Right", 7), [0, 1, 1, 1, 1, 1, 1]
        )

    def test_glove_weights_are_a_partition(self):
        points = np.zeros((101, 3))
        points[:, 1] = np.linspace(-7, 0, len(points))
        for side, sign in (("Right", 1), ("Left", -1)):
            w = weights(points, sign, PALMS[side].bends)
            self.assertGreaterEqual(w.min(), 0)
            np.testing.assert_allclose(w.sum(1), 1)
            np.testing.assert_array_equal(w[[0, -1]], [[0, 0, 0, 1], [1, 0, 0, 0]])


class ForestBalance(unittest.TestCase):
    def test_idle_contacts_and_loop_boundary(self):
        names = ["Hips", "LeftUpLeg", "RightLeg", "RightFoot", "RightToeBase", "Head"]
        orig = {(name, "rotation"): np.arange(24).reshape(6, 4) for name in names}
        tr = {key: value + 100 for key, value in orig.items()}
        anchor_idle(tr, orig)
        for key, original in orig.items():
            expected = original.copy()
            if key[0] == "Head":
                expected[1:4] += 100
            np.testing.assert_array_equal(tr[key], expected)

    def test_preserve_source_and_reject_other_rig(self):
        src = Path("RobinHood.glb")
        with self.assertRaises(ValueError):
            balance(src, src)
        with self.assertRaises(ValueError):
            balance(Path("RobinTown.glb"), src)

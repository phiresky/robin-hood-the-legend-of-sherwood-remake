"""Integrity checks for the native edge fit, shadow policy and publication gate."""

import unittest

import numpy as np

from contour_bake import detached, encode, metrics, packed, suspended_frames
from contour_grade import apply, samples, solve
from contour_release import accept
from reconstruct_pixels import compare, decode


class ContourTests(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((12, 10, 3), (0, 251, 0), "u1")
        self.rgb[1:6, :6] = [160, 83, 32]
        self.rgb[6, 1:5] = [0, 0, 255]
        self.mask = self.rgb[:, :, 0] > 0

    def test_mask_and_keys(self):
        before = self.rgb.copy()
        result = apply(self.rgb, self.mask, np.full((3, 6), -0.75))
        np.testing.assert_array_equal(self.rgb, before)
        np.testing.assert_array_equal(result[~self.mask], before[~self.mask])
        np.testing.assert_array_equal(result[2:5, 1:5], before[2:5, 1:5])
        self.assertTrue(np.all(result[self.mask, 0] >= 8))
        self.assertFalse(np.array_equal(before, result))
        np.testing.assert_array_equal(packed(result, self.mask), decode(encode(result)))

    def test_isolated_pixel_and_missing_neighbors(self):
        mask = np.zeros_like(self.mask)
        mask[-1, -1] = True
        _, _, data = samples(self.rgb, mask)
        self.assertEqual(len(data), 1)
        np.testing.assert_array_equal(data[:, 3:], 0)
        self.assertTrue(np.isfinite(solve(data, np.ones((1, 3)))).all())

    def test_no_shadow_only_for_verified_passengers(self):
        src = (self.rgb, self.mask, 0, 0)
        self.assertTrue(detached("BeingLiftedPeasantC", [src]))
        self.assertTrue(detached("BeingCarriedLittleJohn", [src]))
        self.assertFalse(detached("StandingUp", [src]))
        other = self.rgb.copy()
        other[10, :] = [0, 0, 255]
        self.assertFalse(
            detached("ClimbingLadderDown", [src, (other, self.mask, 0, 0)])
        )

    def test_only_suppress_the_airborne_part_of_a_transition(self):
        key = "TransitionClimbingWallUpWaitingCrouched"
        ref = (self.rgb, self.mask, 0, 0)
        floor = self.rgb.copy()
        floor[10, :] = [0, 0, 255]
        refs = {(d, k): ref for k in range(3) for d in range(16)}
        refs[15, 1] = (floor, self.mask, 0, 0)
        del refs[15, 2]
        self.assertEqual(suspended_frames(key, refs, 3), {0})
        self.assertFalse(suspended_frames("WalkingUpright", refs, 3))
        self.assertFalse(detached(key, []))

    def test_whole_bank_gates(self):
        pixel = packed(self.rgb, self.mask)
        row = metrics([compare(pixel, pixel, 0, 0)])
        self.assertEqual(row["iou"], 1)
        self.assertEqual(row["shadow"], 0)
        self.assertFalse(accept(row, row))
        earlier = {**row, "loss": 0.45}
        self.assertTrue(accept(earlier, row))
        for key, val in [("iou", 0.8), ("mae", 1), ("shadow", 0.1)]:
            self.assertFalse(accept(earlier, {**row, key: val}))

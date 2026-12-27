"""Verify numbered-bank comparisons with different crops and palette swaps."""

import unittest

import numpy as np


class VariantTests(unittest.TestCase):
    def setUp(self):
        try:
            from variant_audit import align, measure
        except FileNotFoundError as e:
            self.skipTest(str(e))
        self.align = align
        self.measure = measure

    def test_padding_and_recolor(self):
        a = np.array([[0, 0xFFFF0000], [0xFF172652, 0]], dtype="<u4")
        b = np.array([[0xFFFF0000, 0], [0, 0]], dtype="<u4")
        b = np.pad(b, ((1, 0), (1, 0)))
        b[2, 0] = 0xFF502010
        stats = self.measure(*self.align(a, b, 0, -1))
        self.assertEqual(stats["mask_pixels"], 0)
        self.assertEqual(stats["shadow_pixels"], 0)
        self.assertEqual(stats["shared"], 1)
        self.assertGreater(stats["rgb_abs"], 0)
        self.assertEqual(stats["strong_color_pixels"], 1)

    def test_anchor_shift(self):
        a = np.array([[0xFF010101]], dtype="<u4")
        stats = self.measure(*self.align(a, a, -1, 0))
        self.assertEqual(stats["mask_pixels"], 2)
        self.assertEqual(stats["shared"], 0)
        self.assertEqual(stats["union"], 2)

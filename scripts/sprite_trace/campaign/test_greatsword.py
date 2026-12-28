"""Check both hands during one-handed actions and the arrow release."""

import unittest

import numpy as np

from pixel_guard import arrow_pull, left_sword_hold, sword_extraction


class GreatswordTests(unittest.TestCase):
    def test_return_after_punch(self):
        for name, n in (("Hitting", 8), ("GettingFreeFromWasp", 6)):
            shown = np.ones(n, bool)
            gaps = np.zeros((n, 2))
            gaps[:6, 0] = 12
            self.assertTrue(left_sword_hold(name, shown, gaps))
            self.assertFalse(left_sword_hold(name, shown, gaps[:, ::-1]))
            gaps[-1, 0] = 4
            self.assertFalse(left_sword_hold(name, shown, gaps))

    def test_pull_and_regrip(self):
        for name, n in (("ExtractingArrowSword", 12), ("ExtractingArrowUpright", 10)):
            visible = np.ones(n, bool)
            gaps = np.zeros((n, 2))
            gaps[:9, 1] = 20
            self.assertTrue(sword_extraction(name, visible, gaps))
            gaps[9, 1] = 10
            self.assertFalse(sword_extraction(name, visible, gaps))
            visible[9:] = False
            gaps[5:9, 1] = 0
            self.assertTrue(arrow_pull(name, visible, gaps))
            gaps[6, 1] = 5
            self.assertFalse(arrow_pull(name, visible, gaps))
            self.assertFalse(arrow_pull("Hitting", visible, gaps))

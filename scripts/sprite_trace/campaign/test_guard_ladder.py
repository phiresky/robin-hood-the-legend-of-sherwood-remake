"""Verify the ladder support hand and spear direction."""

import unittest

import numpy as np

from pixel_guard import LADDER_ENTRY, LADDER_EXIT, climbs_with_spear, spear_trace


class LadderTests(unittest.TestCase):
    def test_rung_reach(self):
        active = np.ones(12, bool)
        gaps = np.zeros((12, 2))
        gaps[:, 0] = [7, 7, 7, 6, 11, 12, 14, 12, 4, 5, 7, 7]
        for name in ("ClimbingLadderUp", "ClimbingLadderDownAlerted"):
            self.assertTrue(climbs_with_spear(name, active, gaps))
            for k, side, v in ((5, 0, 2), (4, 1, 3), (1, 0, 18)):
                wrong = gaps.copy()
                wrong[k, side] = v
                self.assertFalse(climbs_with_spear(name, active, wrong))

    def test_reversed_exit_preserves_both_ends(self):
        active = np.ones(8, bool)
        gaps = np.zeros((8, 2))
        gaps[:-1, 0] = 9
        ends = np.zeros((8, 2, 3))
        ends[-3:] = LADDER_ENTRY[::-1]
        self.assertTrue(spear_trace(LADDER_EXIT, active, gaps, ends))
        ends[-1] = ends[-1, ::-1].copy()
        self.assertFalse(spear_trace(LADDER_EXIT, active, gaps, ends))

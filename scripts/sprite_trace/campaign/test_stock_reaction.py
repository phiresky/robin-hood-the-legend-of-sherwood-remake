import unittest

import numpy as np

from pixel_guard import struggle_grips
from stock_fall import pose
from stock_reaction import BOOTS, STOCK, STRUGGLE


class ReactionTests(unittest.TestCase):
    def test_struggle_requires_transfer_at_the_traced_key(self):
        live = np.ones(12, bool)
        gaps = np.zeros((12, 2))
        gaps[3:10, 1] = [10, 12, 15, 15, 18, 19, 20]
        gaps[10:, 0] = [10, 5]
        ends = np.zeros((12, 2, 3))
        for i in range(3, 10):
            p, r = pose(i, STOCK[STRUGGLE])
            ends[i, 1] = p + 19 * r[:, 2]
        ends[10:, 1] = [[18, 34, 19], [15, 30, 19]]
        self.assertTrue(struggle_grips(live, gaps, ends))
        self.assertFalse(struggle_grips(live, gaps[:, ::-1], ends))
        self.assertFalse(struggle_grips(live, gaps, ends[:, ::-1]))
        gaps[10, 1] = 4
        self.assertFalse(struggle_grips(live, gaps, ends))

    def test_low_parry_lifts_both_toes_and_lands_left_first(self):
        y = np.asarray(BOOTS)[:, :, 1]
        np.testing.assert_array_equal(y[1], y[2])
        np.testing.assert_array_equal(y[3], y[4])
        self.assertGreaterEqual(y[3].min(), 14)
        self.assertGreater(y[5, 0], y[5, 1])
        np.testing.assert_array_equal(y[0], y[6])

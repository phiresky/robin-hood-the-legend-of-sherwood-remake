"""Camera regressions independent of the installed sprite banks."""

import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np

with patch.dict(sys.modules, roster=Mock()):
    from sequence import facings


class OrbitTests(unittest.TestCase):
    def test_short_arc_across_north(self):
        angles = facings((14, 15, 0, 1), 100)
        np.testing.assert_allclose(angles, np.linspace(14, 17, 100))
        self.assertEqual([round(x) % 16 for x in angles[::33]], [14, 15, 0, 1])

    def test_direction_change_slows_at_turn(self):
        angles = facings((8, 7, 6, 5.25, 5, 5.25, 6, 7, 8), 225)
        np.testing.assert_allclose(angles, angles[::-1])
        self.assertEqual(angles[112], 5)
        step = np.diff(angles)
        self.assertTrue(np.all(step[:112] < 0))
        self.assertLess(np.abs(step).max() * 22.5, 1)
        self.assertLess(abs(step[111]), abs(step[110]))

    def test_single_direction(self):
        np.testing.assert_array_equal(facings((5,), 30), np.full(30, 5))

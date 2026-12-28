"""Ground and equipment constraints for forest Robin."""

import unittest
from pathlib import Path

import numpy as np

from forest_balance import anchor_idle, balance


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

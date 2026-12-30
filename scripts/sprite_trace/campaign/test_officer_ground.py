"""Only detached ground poses may receive the small vertical adjustment."""

import itertools
import unittest

from officer_ground import ground_offset
from officer_surface import BANKS


class OfficerGroundTests(unittest.TestCase):
    def test_no_shift_for_contacts_or_other_banks(self):
        for bank in sorted(BANKS):
            for act in (
                "WalkingUpright",
                "WaitingSword",
                "BeingCarriedPeasantC",
                "BeingTied",
                "BeingDroppedLittleJohn",
                "ClimbingLadderDown",
                "WriggleUnderNet",
            ):
                self.assertEqual(ground_offset(bank, act, 0), (0, 0))
        self.assertEqual(ground_offset("Robin", "BeingDead", 0), (0, 0))

    def test_transition_ends_have_identical_anchor(self):
        for bank in sorted(BANKS):
            for sword in ["", "Sword"]:

                def y(act, key, bank=bank):
                    return ground_offset(bank, act, key)[1]

                upright = sword or "Upright"
                df = y("Dying" + upright, 7)
                self.assertEqual(df, y("BeingDead" + sword, 0))
                db = y("FallingBack" + upright, 6)
                self.assertEqual(db, y("BeingUnconscious" + sword, 0))
                self.assertEqual(db, y("BeingDeadFallenBack" + sword, 0))
                self.assertEqual(db, y("StandingUp" + sword, 0))
                self.assertEqual(y("StandingUp" + sword, 7), 0)
                for name, count in [
                    ("Dying" + upright, 8),
                    ("FallingBack" + upright, 7),
                    ("StandingUp" + sword, 8),
                ]:
                    positions = [y(name, i) for i in range(count)]
                    self.assertLessEqual(
                        max(abs(a - b) for a, b in itertools.pairwise(positions)), 2
                    )
                    with self.assertRaises(IndexError):
                        y(name, count)


if __name__ == "__main__":
    unittest.main()

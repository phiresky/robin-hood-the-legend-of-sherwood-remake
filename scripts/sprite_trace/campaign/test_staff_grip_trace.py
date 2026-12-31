"""Exercise the multiview grip measurement independently of the rig."""

import os
import unittest

import numpy as np

import staff_grip_trace as grip
from repair_staff import images

CENTER = np.array([3.2, 39.5, 15.7])
AXIS = np.array([0.6, -0.8, 0.0])


def views(hands=(0.5, 20.25), obscured=()):
    """Synthetic narrow shaft, two gloves and a few overlapping sleeves."""
    yy, xx = np.mgrid[:94, :94]
    for i, camera in enumerate(grip.PROJECTION):
        xy = camera @ CENTER
        origin = np.floor(xy) - [44 + i % 5, 45 + i % 3] + 0.5
        p = np.stack((xx, yy), axis=-1) + origin - xy
        delta = camera @ AXIS
        t = np.clip(p @ delta / (delta @ delta), -35, 35)
        mask = np.linalg.norm(p - t[..., None] * delta, axis=2) < 0.98
        # Hidden RGB behind transparent pixels should not create peaks.
        rgb = np.full((94, 94, 3), (190, 130, 75), dtype=np.uint8)
        rgb[mask] = (120, 80, 46)
        for hand in hands:
            glove = np.linalg.norm(p - hand * delta, axis=2) < 2.45
            mask |= glove
            rgb[glove] = (239, 193, 113)
        if i in obscured:
            sleeve = np.linalg.norm(p - 10 * delta, axis=2) < 13.0
            rgb[sleeve] = (67, 115, 48)
            mask |= sleeve
        yield origin, rgb, mask


class GripTrace(unittest.TestCase):
    def test_occlusion_and_shifted_origins(self):
        found = grip.trace(views(obscured=(2, 6, 8, 14)))
        self.assertGreater(found.axis @ AXIS, 0.999)
        np.testing.assert_allclose(found.center, CENTER, atol=0.4)
        np.testing.assert_allclose(found.grips, [0.5, 20.25], atol=0.65)
        self.assertAlmostEqual(found.gap, 19.75, delta=0.65)

    def test_sign_is_independent_of_line_fit(self):
        found = grip.trace(views((-26, -0.5)))
        self.assertLess(found.axis @ AXIS, -0.999)
        np.testing.assert_allclose(found.grips, [0.5, 26], atol=0.65)

    def test_bare_wood_single_hand_or_ambiguous_pair_needs_review(self):
        for hands in ((), (6,), (-17, 0, 17)):
            with self.subTest(hands=hands), self.assertRaisesRegex(ValueError, "grip"):
                grip.trace(views(hands))

    def test_needs_all_view_offsets(self):
        with self.assertRaisesRegex(ValueError, "sixteen"):
            grip.trace(list(views())[1:])

    @unittest.skipUnless(
        os.getenv("CAST_STAFF_SOURCE"), "Set CAST_STAFF_SOURCE to the cast directory"
    )
    def test_guard_block_and_strike(self):
        for action, k, gap in (
            ("ParryingLeftSmalltalk", 0, 17.5),
            ("ParryingLeftSmalltalk", 3, 26.5),
            ("StrikingRightSmalltalk", 3, 9.75),
        ):
            with self.subTest(action=action, k=k):
                obs = grip.trace(images("RobinHood", action, k))
                self.assertAlmostEqual(obs.gap, gap, delta=0.5)
                self.assertLess(abs(obs.grips[0]), 1.0)

    @unittest.skipUnless(
        os.getenv("CAST_STAFF_SOURCE"), "Set CAST_STAFF_SOURCE to the cast directory"
    )
    def test_john_releases_and_recovers_his_left_hand(self):
        clip = "ParryingLowLeftSmalltalk"
        with self.assertRaisesRegex(ValueError, "release"):
            grip.trace(images("LittleJohn", clip, 1), 81)
        recovered = grip.trace(images("LittleJohn", clip, 2), 81)
        self.assertAlmostEqual(recovered.gap, 23.5, delta=0.5)


if __name__ == "__main__":
    unittest.main()

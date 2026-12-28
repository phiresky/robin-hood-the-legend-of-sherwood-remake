import unittest
from collections import Counter

import numpy as np

from halberd import halberd


class HalberdTest(unittest.TestCase):
    def test_shorter_helmet_does_not_rescale_props(self):
        from types import SimpleNamespace

        from batches import height
        from halberd import prop_scale

        actor = SimpleNamespace(
            transforms=lambda: np.eye(4),
            skin=lambda bind: np.array([[0, 0, 0], [0, 1.75, 0]]),
            a=SimpleNamespace(
                asset=SimpleNamespace(extras={"spriteReferenceHeight": 1.84})
            ),
        )
        self.assertAlmostEqual(
            prop_scale(actor, "Guard A00"), height("Guard A00") / 1.84
        )

    def test_release_timing_and_reversed_drop(self):
        from pixel_guard import HALBERD_RELEASE, halberd_release

        self.assertEqual(
            HALBERD_RELEASE["BeingLiftedLittleJohn"][::-1],
            HALBERD_RELEASE["BeingDroppedLittleJohn"],
        )
        for action, release in HALBERD_RELEASE.items():
            active = np.ones(len(release), bool)
            gaps = np.ones((len(release), 2))
            gaps[np.asarray(release), 1] = 9
            self.assertTrue(halberd_release(action, active, gaps))
            for k, free in enumerate(release):
                for side, distance in ((0, 3), (1, 1 if free else 9)):
                    broken = gaps.copy()
                    broken[k, side] = distance
                    self.assertFalse(halberd_release(action, active, broken))

    def test_scale_and_blade_direction(self):
        points, normals, colors, faces = halberd(32)
        np.testing.assert_allclose(points.min(0)[:2] * 32, [-6.9, -41])
        np.testing.assert_allclose(points.max(0)[:2] * 32, [3, 53])
        np.testing.assert_allclose(points * 2, halberd(16)[0])
        self.assertEqual(colors.shape, points.shape)
        self.assertTrue(((0 <= colors) & (colors <= 1)).all())
        np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1)
        a, b, c = points[faces].transpose(1, 0, 2)
        winding = np.cross(b - a, c - a)
        self.assertTrue((np.sum(winding * normals[faces[:, 0]], axis=1) > 0).all())

    def test_shaft_and_blade_are_closed(self):
        points, _, _, faces = halberd(1)
        vertices = [tuple(row) for row in points.round(7)]
        edges = Counter(
            (vertices[i], vertices[j])
            for tri in faces
            for i, j in zip(tri, np.roll(tri, 1))
        )
        self.assertEqual(edges, Counter({(j, i): n for (i, j), n in edges.items()}))

    def test_blade_spin_does_not_change_axis(self):
        from scipy.spatial.transform import Rotation

        from halberd_roll import path, twist

        angles = np.array([0, 170, 0])
        m = Rotation.from_euler("y", angles[:, None], degrees=True).as_matrix()
        turns = twist(m)
        np.testing.assert_allclose(turns, [0, 170, -170])
        choices = np.array([0, 180])
        # One ambiguous profile should not invert the blade and immediately undo it.
        cost = np.array([[0, 1], [0, 0.1], [0, 1]])
        pick = path(cost, turns, choices, True)
        self.assertEqual(pick, [0, 1, 0])
        roll = Rotation.from_euler("y", choices[pick, None], degrees=True).as_matrix()
        np.testing.assert_allclose((m @ roll)[:, :, 1], m[:, :, 1])
        np.testing.assert_allclose(twist(m @ roll), [0, -10, 10])

    def test_loop_uses_last_to_first_cost(self):
        from itertools import product

        from halberd_roll import path

        angles = np.array([-90, 0, 90])
        turns = np.array([-95, 60, 35])
        cost = np.array([[0.3, 0, 0.2], [0, 0.1, 0.4], [0.3, 0.25, 0.15]])

        def loss(sequence, loop):
            total = sum(cost[k, i] for k, i in enumerate(sequence))
            for k in range(0 if loop else 1, len(sequence)):
                angle = turns[k] + angles[sequence[k]] - angles[sequence[k - 1]]
                total += 0.08 * (((angle + 180) % 360 - 180) / 45) ** 2
            return total

        for loop in (False, True):
            expected = min(loss(s, loop) for s in product(range(3), repeat=3))
            self.assertAlmostEqual(
                loss(path(cost, turns, angles, loop), loop), expected
            )

    def test_samples_prefer_thin_edges_over_occlusion(self):
        from unittest.mock import patch

        from halberd_trace import field

        mask = np.zeros((24, 24), bool)
        mask[:, 3:5] = True
        mask[:, 10:] = True
        with patch("halberd_trace._reference", return_value=(None, mask, -12, -12)):
            value = field("Guard A00", 1, 0)
        self.assertEqual(value.shape, (16, 240, 240))
        self.assertLess(value[0, 120, 111], value[0, 120, 124])
        self.assertLess(value[0, 120, 124], value[0, 120, 96])

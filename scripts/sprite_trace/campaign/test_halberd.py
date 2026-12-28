import unittest
from collections import Counter

import numpy as np

from halberd import halberd


class HalberdTest(unittest.TestCase):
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

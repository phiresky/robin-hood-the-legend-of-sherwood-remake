import unittest

import numpy as np

from archer_bow import bow


class BowMesh(unittest.TestCase):
    def setUp(self):
        self.v, self.n, self.colors, self.faces = bow([1.0, 1.0, 1.0], [0.2, 0.2, 0.2])

    def test_closed_surface_without_internal_caps(self):
        # Every directed edge has exactly one reversed counterpart.
        edges = [(a, b) for face in self.faces for a, b in zip(face, np.roll(face, -1))]
        self.assertEqual(len(edges), len(set(edges)))
        self.assertEqual(set(edges), {(b, a) for a, b in edges})
        self.assertEqual(len(self.v) - len(edges) // 2 + len(self.faces), 2)
        a, b, c = self.v[self.faces].transpose(1, 0, 2)
        normals = np.cross(b - a, c - a)
        self.assertTrue(np.all((normals * self.n[self.faces].mean(1)).sum(1) > 0))
        np.testing.assert_allclose(np.linalg.norm(self.n, axis=1), 1)
        self.assertTrue(np.all(self.n[16:-18:16, 0] > 0.95))
        self.assertGreater(self.n[-1, 1], 0)
        self.assertLess(self.n[-2, 1], 0)

    def test_tip_positions_and_handle_clearance(self):
        np.testing.assert_allclose(
            self.v[-2:], np.array([[0, -0.356, -0.129], [0, 0.356, -0.129]]) * 1.78
        )
        handle = self.v[np.all(self.colors == 0.2, axis=1)]
        self.assertEqual(len(handle), 8 * 16)
        np.testing.assert_allclose(np.linalg.norm(handle[:, [0, 2]], axis=1), 0.0178)
        self.assertLess(np.abs(handle[:, 1]).max(), 0.09)

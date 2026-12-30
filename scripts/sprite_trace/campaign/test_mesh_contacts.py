"""Cross-check accelerated contact pairs against independent edge tests."""

import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from hand_intersections import crosses
from mesh_contacts import first_pair, first_self_pair, intersects


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.face = np.array([[0, 1, 2]])
        self.first = np.array([[0.0, 0.0, 0.0], [1, 0, 0], [0, 1, 0]])
        self.second = np.array([[0.2, 0.2, -1.0], [0.3, 0.3, 1.0], [2, 0.5, 0.5]])

    def test_strict_contact_and_clearance(self):
        def hit(mesh):
            return intersects(self.first, self.face, np.eye(3), mesh, self.face)

        self.assertTrue(hit(self.second))
        self.assertFalse(hit(self.second + [2, 0, 0]))
        self.assertFalse(hit(self.second + [0, 0, 1]))
        self.assertFalse(hit(self.first))
        self.assertFalse(hit(self.first * 0))

    def test_wrong_indices_and_nonfinite_data_fail(self):
        for faces in (
            np.array([[0, 1, -1]]),
            np.array([[0, 1, 3]]),
            np.array([[0, 1, 2**32]]),
        ):
            with self.assertRaises(ValueError):
                first_pair(self.first, self.face, np.eye(3), self.second, faces)
            with self.assertRaises(ValueError):
                first_self_pair(self.first, faces)

        with self.assertRaises(ValueError):
            first_self_pair(self.first * np.nan, self.face)
        with self.assertRaises(ValueError):
            first_pair(
                self.first * np.nan, self.face, np.eye(3), self.second, self.face
            )
        with self.assertRaises(ValueError):
            first_pair(self.first, self.face, np.eye(2), self.second, self.face)
        with self.assertRaises(TypeError):
            first_pair(
                self.first, self.face.astype("f"), np.eye(3), self.second, self.face
            )

    def test_random_pairs_match_brute_force_in_oblique_frames(self):
        rng = np.random.default_rng(42)
        for k in range(160):
            v = rng.normal(size=(11, 3)).astype(np.float32)
            p = rng.normal(size=(17, 3)) + rng.normal(size=3) * (k % 5)
            f = np.stack([rng.choice(len(v), 3, replace=False) for _ in range(7)])
            t = np.stack([rng.choice(len(p), 3, replace=False) for _ in range(10)])
            a = np.repeat(v[f].astype(float), len(t), axis=0)
            b = np.tile(p[t], (len(f), 1, 1))
            table = (crosses(a, b) | crosses(b, a)).reshape(len(f), len(t))
            axes = Rotation.from_rotvec(rng.normal(size=3)).as_matrix()
            got = first_pair(v, f, axes, p, t)
            self.assertEqual(got is not None, table.any())
            if got is not None:
                self.assertTrue(table[got])

    def test_self_contact_excludes_neighbors(self):
        points = np.vstack([self.first, self.second])
        # The second face shares a corner and folds through the first.
        joint = np.array([[0, 1, 2], [1, 3, 4]])
        self.assertIsNone(first_self_pair(points, joint))
        for n in (1, 63, 64, 65, 130):
            faces = np.vstack((np.tile(joint[0], (n, 1)), [3, 4, 5]))
            self.assertEqual(first_self_pair(points, faces), (0, n))
        self.assertIsNone(first_self_pair(points, joint[:0]))

    def test_self_contact_against_all_pairs(self):
        rng = np.random.default_rng(8143)
        for _ in range(24):
            v = rng.normal(size=(62, 3))
            f = np.stack([rng.choice(len(v), 3, replace=False) for _ in range(69)])
            j, i = np.tril_indices(len(f), -1)
            separate = ~(f[i, :, None] == f[j, None, :]).any((1, 2))
            a, b = v[f[i]], v[f[j]]
            hits = np.where(separate & (crosses(a, b) | crosses(b, a)))[0]
            expected = (i[hits[0]], j[hits[0]]) if len(hits) else None
            self.assertEqual(first_self_pair(v, f), expected)

    def test_slab_boundaries_and_original_face_order(self):
        # A flat surface exercises a zero span. Move the only intersecting
        # triangle across both the machine word and the bin boundaries.
        n = 193
        centers = np.arange(n) * 2.0
        v = (
            self.first[None] + np.column_stack((centers, np.zeros((n, 2))))[:, None]
        ).reshape(-1, 3)
        f = np.arange(3 * n).reshape(-1, 3)
        for i in [0, 15, 16, 63, 64, 65, 127, 128, 191, 192]:
            pos = self.second + [centers[i], 0, 0]
            q = np.vstack([pos + [0, 4, 0], pos, self.second])
            other = np.arange(9).reshape(3, 3)
            for axis in (np.eye(3), Rotation.from_euler("zy", [0.4, -0.5]).as_matrix()):
                self.assertEqual(first_pair(v, f, axis, q, other), (i, 1))
                self.assertEqual(
                    first_pair(v, np.vstack([f, f[i]]), axis, q, other), (i, 1)
                )

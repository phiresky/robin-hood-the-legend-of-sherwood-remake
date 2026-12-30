"""Cross-check batched skinning against the single-pose renderer."""

import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from skin import Actor, skin_batch, skin_frames, skin_rows


class SkinBatchTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(77)
        a = Actor.__new__(Actor)
        a.ids = [5, 1, 3, 7]
        a.v = rng.uniform(-0.4, 1.7, (29, 3)).astype("f")
        a.coords = np.column_stack([a.v, np.ones(len(a.v), "f")])
        a.j = rng.integers(0, 4, (len(a.v), 4), dtype=np.uint8)
        a.w = rng.uniform(0, 1, a.j.shape).astype("f")
        a.w[::2, 1:] = 0
        a.w /= a.w.sum(1, keepdims=True)

        def matrices(n):
            m = np.tile(np.eye(4), (n, 1, 1))
            m[:, :3, 3] = rng.normal(0, 0.1, (n, 3))
            m[:, :3, :3] = Rotation.from_rotvec(rng.normal(size=(n, 3))).as_matrix()
            return m

        a.inv = matrices(4)
        self.actor = a
        self.world = matrices(17 * 8).reshape(17, 8, 4, 4)

    def test_multiple_batches_and_one_frame_tail(self):
        a = self.actor
        rows = skin_rows(a, np.arange(len(a.v)))
        self.assertLess(rows.nnz, 16 * len(a.v))
        self.assertEqual(list(skin_frames(a, self.world[:0], 31.0, rows)), [])
        for prepared in (None, rows):
            projected = list(skin_frames(a, self.world, 31.0, prepared))
            self.assertEqual(len(projected), len(self.world))
            for actual, frame in zip(projected, self.world, strict=True):
                self.assertTrue(actual.flags.c_contiguous)
                np.testing.assert_allclose(actual, a.skin(frame) * 31, atol=2e-5)

    def test_selected_vertices_keep_order_and_duplicates(self):
        a = self.actor
        indices = [4, 0, 4, 8, 12, 9]
        rows = skin_rows(a, indices)
        actual = skin_batch(rows, self.world[:, a.ids] @ a.inv)
        expected = [a.skin(m)[indices] for m in self.world]
        np.testing.assert_allclose(actual, expected, atol=9e-7)

"""Verify the batched hand audit against direct skinning."""

import unittest
from types import SimpleNamespace

import numpy as np
from hand_intersections import HandSurfaces, count, regions


class SurfaceTests(unittest.TestCase):
    def test_curled_fingers_and_chunk_boundaries(self):
        names = ["LeftHand", "LeftCurl1", "RightHand", "RightCurl1"]
        coords = np.array(
            [
                [-1, -1, 0, 1],
                [1, -1, 0, 1],
                [0, 1, 0, 1],
                [0, 0, -1, 1],
                [0, 0, 1, 1],
                [0, 2, 1, 1],
            ]
        )
        a = SimpleNamespace(
            nodes=[SimpleNamespace(name=n) for n in names],
            ids=list(range(4)),
            inv=np.tile(np.eye(4), (4, 1, 1)),
            coords=coords,
            faces=np.arange(6).reshape(2, 3),
            j=np.repeat([[0, 1, 1, 0], [2, 3, 3, 0]], 3, axis=0),
            w=np.tile([0.1, 0.6, 0.3, 0], (6, 1)),
        )
        w = np.tile(np.eye(4), (131, 4, 1, 1))
        w[:, 3, 0, 3] = 3
        w[[0, 127, 128, 130], 3, 0, 3] = 0
        region = regions(a)
        expected = [(k, n) for k, m in enumerate(w) if (n := count(a, m, 1, region))]
        self.assertEqual(expected, [(0, 1), (127, 1), (128, 1), (130, 1)])
        self.assertEqual(list(HandSurfaces(a).intersections(w, 1)), expected)

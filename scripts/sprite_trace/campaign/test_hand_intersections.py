"""Verify the batched hand audit against direct skinning."""

import unittest
from types import SimpleNamespace

import numpy as np

from hand_intersections import HandClearance, HandSurfaces, count, regions


class SurfaceTests(unittest.TestCase):
    def test_sleeve_does_not_hide_a_crossing_with_the_thigh(self):
        names = ["LeftHand", "LeftCurl1", "LeftForeArm", "LeftUpLeg"]
        mesh = SimpleNamespace(
            nodes=[SimpleNamespace(name=n) for n in names],
            ids=list(range(len(names))),
            names={n: i for i, n in enumerate(names)},
            faces=np.arange(9).reshape(3, 3),
            j=np.repeat([[0, 1], [2, 0], [3, 0]], 3, axis=0),
            w=np.repeat([[0.2, 0.8], [1, 0], [1, 0]], 3, axis=0),
        )
        hand = HandClearance(mesh, "Left")
        sleeve = HandClearance(mesh, "Left", forearm=True)
        world = np.tile(np.eye(4), (4, 1, 1))
        plane = [[-1, -1, 0], [1, -1, 0], [0, 1, 0]]
        cross = [[0, 0, -1], [0, 0, 1], [0, 2, 1]]
        skin = np.array(plane + cross + cross, dtype=float)
        self.assertEqual(hand.first(skin, world), 2)
        skin[6:, 0] += 3
        self.assertIsNone(hand.first(skin, world))
        skin[:3, 0] += 3
        skin[6:] = plane
        self.assertIsNone(hand.first(skin, world))
        self.assertEqual(sleeve.first(skin, world), 2)
        world[0, :3, 1] = 0
        with self.assertRaises(ValueError):
            hand.first(skin, world)
        with self.assertRaises(ValueError):
            HandClearance(mesh, "Right")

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

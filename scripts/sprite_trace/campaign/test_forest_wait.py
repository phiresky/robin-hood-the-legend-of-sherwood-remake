"""Check the fitted loop, attachment isolation and source-dependent clearance."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from forest_wait import STUDS, attach, curves, verify


class ForestWait(unittest.TestCase):
    def test_exact_repeats_and_continuous_quaternions(self):
        tracks = curves()
        self.assertIn(("Spine", "rotation"), tracks)
        for node in ("Staff", "Hips", "Quiver mount"):
            self.assertIn((node, "translation"), tracks)
        for (_, path), v in tracks.items():
            self.assertEqual(len(v), 13)
            for i, j in [(0, 6), (0, 12), (1, 5), (2, 4), (7, 11), (8, 10)]:
                np.testing.assert_array_equal(v[i], v[j])
            if path == "rotation":
                np.testing.assert_allclose(np.linalg.norm(v, axis=1), 1.0, atol=2e-7)
                self.assertTrue(np.all((v[1:] * v[:-1]).sum(1) > 0.0))

    def test_tips_use_strap_weights_and_bases_keep_rigid_weights(self):
        body = SimpleNamespace(
            v=np.zeros((25921, 3)), j=np.zeros((25921, 4), int), w=np.zeros((25921, 4))
        )
        v = np.zeros((900, 3))
        j = np.ones((900, 4), int)
        w = np.tile([1.0, 0, 0, 0], (900, 1))
        for start, vertex, _ in STUDS:
            v[start + 1 : start + 34 : 2, 2] = 0.04
            body.v[vertex] = [0.02, 0, 0.03]
            body.w[vertex] = [0.6, 0.4, 0, 0]
            body.j[vertex] = [4, 5, 0, 0]
        attach(v, j, w, body, 32)
        for start, vertex, _ in STUDS:
            tips = np.arange(start + 1, start + 34, 2)
            np.testing.assert_allclose(v[tips].mean(0), body.v[vertex])
            np.testing.assert_array_equal(j[tips[0]], body.j[vertex])
            np.testing.assert_array_equal(w[tips[-1]], body.w[vertex])
            np.testing.assert_array_equal(w[start], [1.0, 0, 0, 0])
        self.assertFalse(v[:798].any() or v[866:].any())
        with self.assertRaises(ValueError):
            attach(np.zeros_like(v), j, w, body, 32)

    @unittest.skipUnless(
        os.getenv("FOREST_IDLE"), "Set FOREST_IDLE to the exported GLB"
    )
    def test_dense_contacts(self):
        report = verify(Path(os.environ["FOREST_IDLE"]), samples=4)
        self.assertEqual(report["samples"], 49)
        self.assertLess(report["max_gap"], 0.0001)

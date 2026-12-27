"""Spatial pilot regression checks. Set SPATIAL_EGL=1 for the GL checks."""

import os
import unittest

import numpy as np

from spatial_color import features
from spatial_splat import Renderer, check, fields


class SpatialTests(unittest.TestCase):
    def test_distance_and_edge_weights(self):
        image = np.zeros((1, 1, 24, 24), "f")
        image[:, :, 8:16, 8:16] = 1
        data = fields(image)
        np.testing.assert_array_equal(data[..., 0], image)
        w = data[0, 0, :, :, 1]
        self.assertGreater(w[8, 10], w[10, 10])
        self.assertGreater(w[2, 10], w[5, 10])

    def test_background_keys_do_not_affect_material_features(self):
        rgb = np.full((7, 8, 3), 80, "u1")
        mask = np.zeros((7, 8), bool)
        mask[:4, :4] = True
        a = features(rgb, mask)
        rgb[~mask] = [0, 251, 0]
        np.testing.assert_allclose(a, features(rgb, mask))

    @unittest.skipUnless(os.environ.get("SPATIAL_EGL") == "1", "requires EGL compute")
    def test_gpu(self):
        renderer = Renderer()
        try:
            check(renderer)
        finally:
            renderer.close()

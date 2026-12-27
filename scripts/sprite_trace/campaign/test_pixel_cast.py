"""Small regressions for the per-key and whole-clip acceptance checks."""

import unittest

import numpy as np
from fastbake import STYLES, Fast
from pixel_bake import choose, measure
from pixel_guard import _temporal
from pixel_light import palette, resolve, table
from test_fastbake import triangle


class PixelCastTests(unittest.TestCase):
    def test_legacy_light_profiles(self):
        matrix = np.eye(4, dtype="f")
        for style in STYLES.values():
            raster = Fast("RobinHood", 24, 1, style=style, model=triangle())
            for slope in [(0, 0.065, 3), (0, 0, 0), (0.1, 0.2, 1)]:
                self.assertEqual(
                    list(raster.render(matrix, shadow=slope)),
                    list(raster.render(matrix, shadow=(*slope, 0, 0, 0, 0, 0, 2))),
                )
            for invalid in [
                (0, 0, 0, 0),
                (0, 0, 0, 0, 0, 0, 0, 0, 4),
                (0, 0, 0, 0, 0, 0, 0, 2, 1),
                (0, 0, 0, 0.3, 0, 0, 0, 0, 1),
            ]:
                with self.assertRaises(ValueError):
                    list(raster.render(matrix, shadow=invalid))

    def test_anchored_shadows(self):
        rgb = np.array([[[0, 0, 255], [31, 51, 17]]], "u1")
        ref = rgb, np.array([[False, True]]), -1, 3
        frame = rgb.tobytes(), 2, 1, -1, 3
        self.assertEqual(measure(ref, frame, shadow=True)[5:], (0, 1))
        self.assertEqual(measure(ref, (*frame[:3], 0, 3), shadow=True)[5:], (2, 2))

    def test_packaged_shadow_regression(self):
        from reconstruct_report import check_package

        old = [10, 4, 1, 0, 0, 90, 6, 12, 27]
        new = [11, 3, 1, 0, 0, 88, 5, 12, 27]
        check_package("fixture", old, new, True)
        check_package("fixture", old, old, False)
        with self.assertRaises(ValueError):
            check_package("fixture", old, new, False)
        new[6] = 7
        with self.assertRaises(ValueError):
            check_package("fixture", old, new, True)

    def test_contour_treatments(self):
        from edge_options import features, filter_rgb, options

        rgb = np.array([[[0, 0, 255], [83, 100, 170], [0, 251, 0]]], dtype="f")
        data = features(rgb, np.array([[False, True, False]]))
        np.testing.assert_array_equal(data[0, 1, 3:6], rgb[0, 1])
        samples = data[0, 1:2]
        self.assertEqual(len(list(options())), 74)
        for name, strength in options():
            output = filter_rgb(samples, name, strength)
            if name != "RGB565":
                np.testing.assert_array_equal(filter_rgb(samples, name, 0), rgb[0, 1:2])
            self.assertTrue(np.all(np.isfinite(output)))
            self.assertTrue(np.all(output[:, 0] > 0))
            self.assertTrue(np.all(output <= 255))
        np.testing.assert_array_equal(filter_rgb(samples, "brown", 0), rgb[0, 1:2])

    def test_exact_native_expansion(self):
        codes = np.indices((32, 64, 32)).reshape(3, -1).T
        expanded = (codes << [3, 2, 3]) | (codes >> [2, 4, 2])
        self.assertTrue(np.array_equal(palette(expanded), expanded))

    def test_resolve_keeps_color_keys(self):
        identity = table({"curve": None}, np.zeros((256, 3)), None)
        quantized = table({"curve": None}, np.zeros((256, 3)), 0)
        rgb = bytes([0, 251, 0, 0, 0, 255, 1, 1, 255])
        frame = (rgb, 3, 1, 0, 0)
        self.assertEqual(resolve(identity)(frame), frame)
        corrected = resolve(quantized)(frame)
        self.assertEqual(corrected[0][:6], rgb[:6])
        self.assertGreater(corrected[0][6], 0)

    def test_anchored_error(self):
        ref = (np.array([[[0, 10, 12]]], "u1"), np.ones((1, 1), bool), -1, 2)
        frame = (bytes([10, 10, 12]), 1, 1, -1, 2)
        self.assertEqual(measure(ref, frame), (10 / 765, 1.0, 1, 1, 10))
        self.assertEqual(measure(ref, (*frame[:3], 0, 2)), (1.0, 0.0, 0, 2, 0))

    def test_regression_guard(self):
        base = np.full((10, 16, 2), 0.5)
        trial = base + [-0.02, 0.01]
        self.assertFalse(choose(base, trial))
        self.assertTrue(choose(base, base))
        self.assertTrue(choose(base, trial - [0, 0.02]))
        trial[2, 3, 0] = 0.60
        self.assertEqual(choose(base, trial), "outlier")
        trial[2, :, 0] = 0.52
        self.assertEqual(choose(base, trial), "outlier")

    def test_existing_outlier_and_new_slip(self):
        self.assertFalse(_temporal({"drift_px": 11}, {"drift_px": 11}))
        self.assertTrue(_temporal({"drift_px": 11}, {"drift_px": 13}))

    def test_projection_preserves_opaque_samples(self):
        m = np.eye(4, dtype="f")
        for style in STYLES.values():
            raster = Fast("RobinHood", 24, 1, style=style, model=triangle())

            def opaque(frame):
                raw, w, h, x, y = frame
                rgb = np.frombuffer(raw, "u1").reshape(h, w, 3)
                return {
                    (int(i + x), int(j + y)): tuple(rgb[j, i])
                    for j, i in zip(*np.where(rgb[:, :, 0] > 0), strict=True)
                }

            for a, b in zip(
                raster.render(m),
                list(raster.render(m, shadow=(0.08, 0.1, 3))),
                strict=True,
            ):
                self.assertEqual(opaque(a), opaque(b))
            with self.assertRaises(ValueError):
                list(raster.render(m, shadow=(0, 0, 9)))

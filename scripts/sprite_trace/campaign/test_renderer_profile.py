"""Renderer calibration preserves legacy output and independent shadow keys."""

import unittest
from unittest.mock import patch

import numpy as np
from fastbake import STYLES, Fast
from pixel_shadow import _shadow
from reconstruct_score import _rendered
from renderer_profile import _search, expand
from test_fastbake import triangle


class RendererProfileTests(unittest.TestCase):
    def setUp(self):
        self.matrix = np.eye(4, dtype="f")
        self.raster = Fast("RobinHood", 24, 1, model=triangle())
        self.base = expand(None, "sharp")

    def render(self, profile):
        return list(self.raster.render(self.matrix, shadow=profile))

    def test_neutral_profile(self):
        for style, flags in STYLES.items():
            self.raster = Fast("RobinHood", 24, 1, style=flags, model=triangle())
            for old in (None, (0.03, 0.01, 1), (0, 0.05, 2, 0, 0, 0, 0.2, 0.6, 2)):
                self.assertEqual(self.render(old), self.render(expand(old, style)))

    def test_rotated_grid_and_shadow_threshold(self):
        profile = self.base._replace(rotated=1, shift_y=0.25, azimuth=-20, elevation=60)
        loose = self.render(profile._replace(shadow_coverage=1))
        strict = self.render(profile._replace(shadow_coverage=4))

        def extract(frame):
            rgb, body, x, y = _rendered(frame)
            points = {
                (i + x, j + y): tuple(rgb[j, i])
                for j, i in zip(*np.where(body), strict=True)
            }
            return points, _shadow(rgb).sum()

        reduced = 0
        for a, b in zip(loose, strict, strict=True):
            body, more = extract(a)
            other, less = extract(b)
            self.assertEqual(body, other)
            self.assertGreaterEqual(more, less)
            reduced += more - less
        self.assertGreater(reduced, 0)
        self.assertEqual(self.render(profile._replace(shadow_coverage=1)), loose)

    def test_invalid_profiles(self):
        for invalid in (
            self.base._replace(shift_y=float("nan")),
            self.base._replace(pitch=96),
            self.base._replace(shadow_coverage=0),
            self.base._replace(rotated=2),
            self.base._replace(mip_bias=8),
        ):
            with self.assertRaises(ValueError):
                self.render(invalid)

    def test_validation_can_keep_only_the_lamp(self):
        def measure(_, poses, profile, transform):
            overlap = 0.6
            if profile.pitch != self.base.pitch:
                overlap += 0.05 if poses == "train" else -0.02
            return 0.5, overlap, 38 if profile.elevation else 40, 4

        with patch("renderer_profile._measure", side_effect=measure):
            profile, before, after = _search(None, "train", "held", self.base, None)
        self.assertEqual(profile.pitch, self.base.pitch)
        self.assertGreater(profile.elevation, 0)
        self.assertLess(after[2], before[2])

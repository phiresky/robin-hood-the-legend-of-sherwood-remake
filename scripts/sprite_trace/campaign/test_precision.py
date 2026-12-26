"""Regression tests for the final motion and appearance review."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import precision_cast
from precision_look import _shape


class PrecisionTest(unittest.TestCase):
    def test_silhouette_fit_preserves_grips_and_floor(self):
        points = np.array(
            [[0.84, 1.37, 0.1], [-0.84, 1.37, 0.1], [0.19, 0, 0.1], [0.1, 1.1, 0.1]]
        )
        result = _shape(points)
        np.testing.assert_array_equal(result[:2], points[:2])
        np.testing.assert_array_equal(result[:, 1], points[:, 1])
        self.assertGreater(result[3, 0], points[3, 0])

    def test_screen_detects_new_jumps_without_rejecting_improvements(self):
        prior = {"drift_px": 17, "max_deg": 110, "loop_relative_px": ""}
        cases = [
            ("Rise", {"drift_px": 12}),
            ("Fall", {"max_deg": 151}),
            ("Stride", {"loop_relative_px": 11}),
            ("Walk", {"drift_px": 18}),
        ]
        rows = [dict(action=name, **stats) for name, stats in cases]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(precision_cast, "audit", return_value=rows),
        ):
            candidate = Path(folder) / "Trial.glb"
            candidate.with_suffix(".json").write_text('["Rise","Fall","Stride","Walk"]')
            rejected = precision_cast.regressions(
                candidate, {k: prior for k, _ in cases}
            )
        self.assertEqual(rejected, {"Fall": False, "Stride": False, "Walk": False})

    def test_ranged_turn_override_runs_once(self):
        from types import SimpleNamespace

        with (
            patch.object(precision_cast.precision_range, "repair") as basic,
            patch.object(precision_cast.precision_ranged_turn, "repair") as smooth,
        ):
            names, callback, _ = precision_cast.select("Crossbowman00", {"Rolling"}, {})
            self.assertEqual(names, {"Rolling"})
            callback("Crossbowman00", SimpleNamespace(name="Rolling"), None, {}, {})
            smooth.assert_called_once()
            basic.assert_not_called()

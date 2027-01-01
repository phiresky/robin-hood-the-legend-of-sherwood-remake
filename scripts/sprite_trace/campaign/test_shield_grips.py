"""Audit the two grips independently of their hand and sword tracks."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from greatsword_hilt import geometric_normals
from reconstruct_sheath_mesh import sword
from shield_fit import GRIP
from shield_grips import CROSSGUARD, handle, hilt
from shield_mount import geometry
from test_greatsword_hilt import check_grip_edits


class Grips(unittest.TestCase):
    def test_strap_wraps_and_brackets(self):
        points, _, _, faces = geometry(1.0)
        fitted = handle(points, faces)
        center = fitted - GRIP
        near = abs(center[:, 1]) < 2.6
        self.assertAlmostEqual(
            float(np.linalg.norm(center[near][:, [0, 2]], axis=1).max()),
            0.3922,
            places=5,
        )
        brackets = np.linalg.norm((points - GRIP)[:, [0, 2]], axis=1) > 0.54
        np.testing.assert_allclose(fitted[brackets], points[brackets], atol=1e-6)
        np.testing.assert_allclose(fitted[:, 1], points[:, 1], atol=1e-6)
        with self.assertRaises(ValueError):
            handle(fitted, faces)

    def test_sword_seat_and_bevels(self):
        points, normals, _, faces = sword(58, False)
        adjusted, shading = hilt(points, normals, faces)
        np.testing.assert_array_equal(points[CROSSGUARD:], adjusted[CROSSGUARD:])
        np.testing.assert_array_equal(points[:, 1], adjusted[:, 1])
        np.testing.assert_array_equal(
            points[points[:, 1] < -3.1], adjusted[points[:, 1] < -3.1]
        )
        winding = adjusted[abs(points[:, 1]) < 2.6]
        radius = np.linalg.norm(winding[:, [0, 2]], axis=1)
        self.assertGreater(float(radius.min()), 0.44)
        self.assertLess(float(radius.max()), 0.5)
        np.testing.assert_allclose(np.linalg.norm(shading, axis=1), 1.0, atol=2e-6)
        surface = geometric_normals(adjusted.astype(float), faces.reshape(-1, 3))
        original = geometric_normals(points.astype(float), faces.reshape(-1, 3))
        np.testing.assert_allclose(
            (shading * surface).sum(1), (normals * original).sum(1), atol=2e-5
        )
        with self.assertRaises(ValueError):
            hilt(adjusted, shading, faces)

    def test_reject_unexpected_geometry(self):
        points, normals, _, faces = sword(1.8, True)
        with self.assertRaises(ValueError):
            hilt(points, normals, faces)
        points, _, _, faces = geometry(1.0)
        with self.assertRaises(ValueError):
            handle(points, faces[::-1])


@unittest.skipUnless(
    os.getenv("SHIELD_FINISH") and os.getenv("SHIELD_GRIPS"),
    "Set SHIELD_FINISH and SHIELD_GRIPS to compare the exported uniforms",
)
class Export(unittest.TestCase):
    def test_only_handles_change(self):
        before, after = (
            Model(Path(os.environ[k])) for k in ("SHIELD_FINISH", "SHIELD_GRIPS")
        )
        check_grip_edits(
            self,
            before,
            after,
            {
                ("Shield", 1, "POSITION"),
                ("Sword", 0, "POSITION"),
                ("Sword", 0, "NORMAL"),
            },
        )


if __name__ == "__main__":
    unittest.main()

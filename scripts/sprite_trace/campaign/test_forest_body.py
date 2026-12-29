"""Exercise the costume edits without requiring the campaign assets."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from forest_body import build, feather_fit, leg_shape, seal


class TestForestBody(unittest.TestCase):
    def test_profile_keeps_soles_and_knees_and_orders_the_cuff(self):
        y = np.linspace(0, 20, 1201)
        for side in (-1, 1):
            p = np.column_stack([np.full(len(y), 6.5 * side), y, np.full(len(y), 1.2)])
            q = leg_shape(p)
            stable = (y <= 3.35) | (y >= 18.6)
            np.testing.assert_array_equal(q[stable], p[stable])
            self.assertTrue(np.all(np.diff(q[:, 1]) > 0))
            self.assertAlmostEqual(np.interp(14.18, y, q[:, 1]), 6.9, places=3)

    def test_seal_handles_welded_uv_seam_and_preserves_winding(self):
        u = np.arange(6) * np.pi / 3
        loop = np.column_stack([np.cos(u), np.sin(u), np.zeros(6)])
        pos = np.vstack([loop, loop + [0, 0, 1], loop[:1]])
        # Duplicate the first UV vertex on the last segment.
        triangles = []
        for i in range(6):
            nxt = (i + 1) % 6
            triangles.extend(
                [[i, i + 1 if i < 5 else 12, 6 + nxt], [i, 6 + nxt, 6 + i]]
            )
        tri = np.array(triangles)
        ids = np.r_[np.arange(12), 0]
        caps = seal(pos, pos[:, :2], tri, ids, ids >= 6)
        self.assertEqual(len(caps), 8)
        self.assertTrue(np.all(np.ptp(pos[caps, 2], axis=1) == 0))

        def boundary(faces):
            edges = {
                (a, b) for face in ids[faces] for a, b in zip(face, np.roll(face, -1))
            }
            return {(a, b) for a, b in edges if (b, a) not in edges}

        self.assertEqual(boundary(caps), boundary(tri))
        with self.assertRaises(ValueError):
            seal(pos, pos[:, :2], tri[:-1], ids, ids >= 6)

    def test_feather_is_an_affine_edit_confined_to_marked_vertices(self):
        rng = np.random.default_rng(42)
        points = rng.normal(size=(64, 3)) * [0.012, 0.025, 0.008] + [-0.11, 1.76, -0.10]
        mask = np.arange(len(points)) % 2 == 0
        new, gradient = feather_fit(points, mask)
        np.testing.assert_array_equal(new[~mask], points[~mask])
        np.testing.assert_allclose(
            np.diff(new[mask], axis=0), np.diff(points[mask], axis=0) @ gradient.T
        )
        self.assertGreater(np.linalg.det(gradient), 0)

    def test_rejects_output_aliases_before_reading_the_body(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            motion = folder / "RobinHood.glb"
            motion.write_bytes(b"input")
            alias = folder / "duplicate" / motion.name
            alias.parent.mkdir()
            alias.hardlink_to(motion)
            for dst in (motion, alias):
                with self.assertRaises(ValueError):
                    build(motion, folder, dst)
            self.assertEqual(motion.read_bytes(), b"input")

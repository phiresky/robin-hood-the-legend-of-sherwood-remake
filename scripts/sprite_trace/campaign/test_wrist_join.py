"""Exercise the wrist fit and texture packing without campaign data."""

import unittest
from io import BytesIO

import numpy as np
from PIL import Image

import wrist_atlas as atlas
from wrist_join import contour, join


def tube(n, radius):
    # Duplicate the last column to put a UV seam through the cut.
    t = np.arange(n + 1) * 2 * np.pi / n
    ring = np.column_stack([radius * np.cos(t), np.zeros_like(t), radius * np.sin(t)])
    ring[-1] = ring[0]
    levels = np.arange(-8.5, 2.0, 1.0)
    points = np.vstack([ring + [0, y, 0] for y in levels])
    faces = []
    for j in range(len(levels) - 1):
        for i in range(n):
            a = j * (n + 1) + i
            b = a + n + 1
            faces.extend(((a, b, a + 1), (a + 1, b, b + 1)))
    return points, np.array(faces)


class WristTests(unittest.TestCase):
    def test_two_different_rings_share_every_edge(self):
        a, fa = tube(11, 2.1)
        b, fb = tube(8, 2.0)
        cuff = contour(a, fa, a[:, 1])
        hand = contour(b, fb, -b[:, 1] - 0.1)
        upper, lower, target, surface = join(cuff, hand, 0.037)
        self.assertEqual(len(target), 2 * (11 + 8))
        # The extra seam samples on subdivided edges preserve affine fields.
        result = upper.interpolate(a)
        np.testing.assert_allclose(result[upper.stations()], target, atol=1.0e-10)
        np.testing.assert_allclose(upper.weights.sum(1), 1)
        ring = surface.slots[lower.stations()]
        fitted, distance = surface.fit(ring, target)
        np.testing.assert_array_equal(fitted[ring], target)
        self.assertTrue(np.any((distance > 0) & (distance < 6.8)))
        np.testing.assert_array_equal(
            fitted[distance >= 6.8], surface.points[distance >= 6.8]
        )
        self.assertTrue(np.all(fitted[distance > 0, 1] < 0))

        # Each geometric seam edge has two faces with opposite winding.
        def rim(p):
            first = len(p.retained)
            return sorted(
                (p.border[i - first], p.border[j - first])
                for i, j in zip(
                    p.faces.ravel(), np.roll(p.faces, -1, axis=1).ravel(), strict=True
                )
                if i >= first and j >= first
            )

        self.assertEqual(rim(upper), sorted((b, a) for a, b in rim(lower)))
        self.assertEqual(len(rim(upper)), len(target))

    def test_rejects_open_and_disconnected_cuts(self):
        points, faces = tube(10, 2.0)
        with self.assertRaisesRegex(ValueError, "open edge"):
            contour(points, faces[np.arange(len(faces)) % 20 != 0], points[:, 1])
        together = np.vstack([points, points + [14, 0, 0]])
        with self.assertRaisesRegex(ValueError, "one closed"):
            contour(together, np.vstack([faces, faces + len(points)]), together[:, 1])
        with self.assertRaisesRegex(ValueError, "missed"):
            contour(points, faces, np.ones(len(points)))

    def test_texture_space_and_jpeg_blocks(self):
        size = (128, 128)
        uv = np.array([[0.25, 0.25], [0.5, 0.25], [0.25, 0.5]])
        tri = np.array([[0, 1, 2]])
        src = uv.copy()
        mask = atlas.occupancy(uv, tri, size)
        boxes = atlas.layout(mask, list(atlas.charts(src, tri, size)))
        self.assertEqual(len(boxes), 1)
        self.assertFalse(np.allclose(src, uv))
        original = Image.new("RGB", size, (41, 81, 121))
        buf = BytesIO()
        original.save(buf, "JPEG", quality=95, subsampling=2)
        decoded = Image.open(BytesIO(buf.getvalue())).convert("RGB")
        image = decoded.copy()
        _, (x, y), (w, h) = boxes[0]
        image.paste((147, 99, 32), (x, y, x + w, y + h))
        mime, data = atlas.encode_map(buf.getvalue(), image, boxes)
        self.assertIn(mime, ("image/png", "image/jpeg"))
        result = np.asarray(Image.open(BytesIO(data))).astype(int)
        np.testing.assert_array_equal(
            result[32:64, 32:64], np.asarray(decoded)[32:64, 32:64]
        )
        np.testing.assert_allclose(
            result[y + h // 2, x + w // 2], [147, 99, 32], atol=4
        )
        with self.assertRaisesRegex(ValueError, "No unused space"):
            atlas.layout(np.ones_like(mask), list(atlas.charts(uv, tri, size)))

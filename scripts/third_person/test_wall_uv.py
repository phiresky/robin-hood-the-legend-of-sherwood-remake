"""Small synthetic walls exercise the converter without the campaign asset library."""

from io import BytesIO
import unittest

import numpy as np
from PIL import Image

from .wall_uv import stitch_walls


def wall(mask=False):
    # Four curved facets, with unrelated magenta texels in the gutters.
    texture = Image.new("RGB", (32, 64), "magenta")
    vertices = []
    for i in range(4):
        texture.paste((50, 100, 150), (8*i, 0, 8*i+4, 64))
        for x, y in [(0, 0), (1, 0), (0, 1), (1, 0), (1, 1), (0, 1)]:
            vertices.append([i+x, y*32, (i+x)**2/10, 0, 0, 1, (8*i+4*x)/32, y])
    stream = BytesIO()
    texture.save(stream, "PNG")
    key = b"wall", mask, False
    textures = {(b"ground", False, False): None, key: (texture.size, stream.getvalue())}
    return [[(key, np.array(vertices, dtype="f4"), np.arange(24))]], textures


class WallTests(unittest.TestCase):
    def test_curved_band_shares_uv_without_gutter_bleed(self):
        chunks, textures = wall()
        original = chunks[0][0][1].copy()
        self.assertEqual(stitch_walls(chunks, textures), (1, 8))
        (key, vertices, indices), = chunks[0]
        np.testing.assert_array_equal(vertices[indices.ravel(), :6], original[:, :6])
        for x in range(1, 4):
            self.assertEqual(len(set(vertices[vertices[:, 0] == x, 6])), 1)
        with Image.open(BytesIO(textures[key][1])) as image:
            self.assertEqual(image.getcolors(), [(image.width * image.height, (50, 100, 150))])

    def test_closed_tower_has_one_seam(self):
        chunks, textures = wall()
        vertices = chunks[0][0][1]
        corners = np.array([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)])
        vertices[:, [0, 2]] = corners[vertices[:, 0].astype(int)]
        self.assertEqual(stitch_walls(chunks, textures), (1, 8))
        _, mesh, _ = chunks[0][0]
        u = [set(mesh[(mesh[:, 0] == x) & (mesh[:, 2] == z), 6])
             for x, z in corners[:-1]]
        self.assertEqual(sorted(map(len, u)), [1, 1, 1, 2])
        self.assertIn({0., 1.}, u)

    def test_cutouts_and_incomplete_strips_are_untouched(self):
        for mask in (False, True):
            chunks, textures = wall(mask)
            key, vertices, indices = chunks[0][0]
            if not mask:
                indices = indices[:-3]
                chunks[0][0] = key, vertices, indices
            self.assertEqual(stitch_walls(chunks, textures), (0, 0))
            np.testing.assert_array_equal(chunks[0][0][2].ravel(), indices)

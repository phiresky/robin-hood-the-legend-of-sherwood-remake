import base64
import io
import unittest

import numpy as np
from PIL import Image, features

from gear_gallery import compact


def strip(image):
    raw = io.BytesIO()
    image.save(raw, "PNG", compress_level=0)
    return {"data": base64.b64encode(raw.getvalue()).decode(), "ticks": [1, 2]}


class CompactTests(unittest.TestCase):
    @unittest.skipUnless(features.check("webp"), "WebP encoder unavailable")
    def test_roundtrip_keeps_mask_rgb_and_timing(self):
        image = np.zeros((64, 64, 4), dtype="u1")
        image[:16] = [0, 0, 255, 255]
        image[16:32] = [45, 37, 85, 255]
        image[32:48] = [1, 2, 3, 0]
        result = compact(strip(Image.fromarray(image)))
        self.assertEqual(result["format"], "webp")
        self.assertEqual(result["ticks"], [1, 2])
        self.assertIs(compact(result), result)
        with Image.open(io.BytesIO(base64.b64decode(result["data"]))) as actual:
            np.testing.assert_array_equal(np.asarray(actual), image)

    def test_tall_strip_keeps_png(self):
        item = strip(Image.new("RGBA", (1, 16384)))
        self.assertIs(compact(item), item)

import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image

from reconstruct_color import _recolor


class ColorTests(unittest.TestCase):
    def test_strong_log_gains_saturate_without_reversing(self):
        actor = SimpleNamespace(
            pic=Image.new("RGB", (32, 32), (100, 100, 100)),
            faces=np.array([[0, 1, 2], [2, 1, 3]], dtype="i"),
            uv=np.array([[0, 0], [1, 0], [0, 1], [1, 1]], dtype="f"),
        )
        gains = np.tile(np.array([[0.7, -0.7, 0]], dtype="f"), (4, 1))
        rgb = _recolor(actor, gains).getpixel((16, 16))
        self.assertEqual(rgb, (170, 59, 100))

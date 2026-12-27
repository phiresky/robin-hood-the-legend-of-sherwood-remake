import base64
import io
import unittest

import numpy as np
from PIL import Image

from gear_gallery import Strip
from lift_john import LIFT, PHASES
from passenger_gear import SHIELDS, SWORDS


class PassengerTests(unittest.TestCase):
    def test_sword_tip_preserved(self):
        for poses in SWORDS.values():
            axes = np.array([p[1] for p in poses])
            np.testing.assert_allclose(np.linalg.norm(axes, axis=1), 1, atol=0.002)
            self.assertTrue(((axes[:-1] * axes[1:]).sum(axis=1) > 0).all())
        self.assertEqual(len(SHIELDS), len(PHASES[LIFT]))

    def test_negative_frame_anchors_and_blue_key(self):
        strip = Strip()
        source = (np.array([[0xFFFF0000]], dtype="<u4"), -2, -1)
        trial = (np.array([[0xFF0000FF]], dtype="<u4"), 1, 1)
        for k in range(2):
            for d in range(16):
                strip("lift", k, d, [[2], [0]], source, source, trial)
        item = strip.items["lift"]
        self.assertEqual(item["ticks"], [3, 1])
        sheet = Image.open(io.BytesIO(base64.b64decode(item["data"])))
        self.assertEqual(sheet.size, (64, 18))
        self.assertEqual(sheet.getpixel((60, 9)), (0, 0, 255, 255))
        self.assertEqual(sheet.getpixel((63, 17)), (255, 0, 0, 255))
        self.assertEqual(sheet.getpixel((60, 15)), (0, 0, 0, 0))

    def test_refuse_shifted_panels(self):
        with self.assertRaises(ValueError):
            Strip()("lift", 0, 1, [[2]], None, None, None)

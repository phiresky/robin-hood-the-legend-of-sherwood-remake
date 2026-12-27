"""One-pixel fixtures for registration, key colors, shadows and quantization."""

import base64
import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import compare_passes
from PIL import Image
from reconstruct_light import grade
from reconstruct_pixels import compare, decode
from reconstruct_report import metrics


def sprite(*pixels):
    image = Image.new("RGBA", (len(pixels), 1))
    image.putdata(pixels)
    with BytesIO() as raw:
        image.save(raw, "PNG")
        return decode(raw.getvalue())


BACKGROUND = (0, 251, 0, 255)
SHADOW = (0, 0, 255, 255)
BODY = (64, 72, 80, 255)


class PixelTests(unittest.TestCase):
    def test_extra_facings_with_repeated_basenames(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            prior = root / "old"
            src = root / "sprites"
            for folder in (
                src,
                prior / "patch/Cast Test.rhs.d",
                root / "patch/Cast Test.rhs.d",
            ):
                rows = []
                for d in (16, 17):
                    path = folder / f"dir_{d}"
                    path.mkdir(parents=True)
                    (path / "00.png").write_bytes(bytes([d]))
                    frame = {"offset_x": 0, "offset_y": 0, "file": "00.png", "delay": 1}
                    rows.append(
                        {
                            "direction": d,
                            "action": "Wave",
                            "action_id": 5,
                            "path": path.name,
                            "frames": [frame],
                        }
                    )
                profile = {"center_x": 0, "center_y": 0, "rows": rows}
                (folder / "manifest.json").write_text(
                    json.dumps({"profiles": [profile]})
                )
            with (
                patch.object(compare_passes, "source", return_value=src),
                patch.object(compare_passes, "embedded_frames", return_value=[]),
            ):
                compare_passes.build("Test", prior, root)
            data = (root / "comparisons" / b"Test".hex() / "5.js").read_text()
            _, _, views, images = json.loads(data.removeprefix("receiveFrames(")[:-1])
            for d in (16, 17):
                original = views[str(d)][0][1][0][2]
                self.assertEqual(base64.b64decode(images[original]), bytes([d]))

    def test_exact_rgb_and_transparency(self):
        a = sprite(BACKGROUND, BODY, SHADOW)
        b = sprite((12, 0, 1, 0), BODY, SHADOW, BACKGROUND)
        result = compare(a, b, 0, 0)
        self.assertEqual(result, (1, 0, 0, 1, 1, 0, 0, 1, 2))
        self.assertEqual(metrics(result)["visible_exact"], 100)

    def test_crop_registration(self):
        a = sprite(BODY)
        b = sprite(BACKGROUND, BODY)
        self.assertEqual(compare(a, b, -1, 0), compare(b, a, 1, 0))
        self.assertEqual(compare(a, b, -1, 0)[3], 1)
        self.assertEqual(compare(a, b, 0, 0)[:3], (0, 1, 1))
        self.assertEqual(compare(a, b, -1, -1)[:3], (0, 1, 1))
        with self.assertRaises(ValueError):
            compare(a, b, 0.5, 0)

    def test_channel_boundaries(self):
        a = sprite(BODY)
        b = sprite((71, 75, 87, 255))
        self.assertEqual(compare(a, b, 0, 0)[3:6], (0, 1, 17))
        for pixel in ((72, 72, 80, 255), (64, 76, 80, 255), (64, 72, 88, 255)):
            self.assertEqual(compare(a, sprite(pixel), 0, 0)[4], 0)

    def test_shadow_to_body(self):
        a = sprite(SHADOW, BODY, SHADOW)
        b = sprite(BODY, SHADOW, BACKGROUND)
        self.assertEqual(compare(a, b, 0, 0), (0, 1, 1, 0, 0, 0, 3, 3, 3))
        self.assertIsNone(metrics(compare(a, b, 0, 0))["mae"])

    def test_grade_preserves_keys_and_clamps(self):
        data = bytes(BACKGROUND[:3] + SHADOW[:3] + BODY[:3])
        frame = grade(1, [-65, 200, 0])((data, 3, 1, -1, -2))
        self.assertEqual(frame, (data[:6] + bytes((1, 255, 80)), 3, 1, -1, -2))


if __name__ == "__main__":
    unittest.main()

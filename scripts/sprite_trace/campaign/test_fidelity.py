"""Check pixel semantics, offset sign, time weighting, and frame selection."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from fidelity import compare, measure, overlap
from PIL import Image


class FidelityTests(unittest.TestCase):
    def test_relative_offsets(self):
        a = np.ones((4, 5), bool)
        b = np.ones((3, 4), bool)
        self.assertEqual(overlap(a, b, 4, 3), 1)
        self.assertEqual(overlap(a, b, -2, -1), 4)
        self.assertEqual(overlap(a, b, 10, 8), 0)

    def test_clips(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "source"
            new = folder / "bank"
            for root, displacement in ((source, 0), (new, 1)):
                root.mkdir()
                image = Image.new("RGBA", (4, 1))
                image.putdata(
                    [
                        (0, 251, 0, 255),
                        (0, 0, 255, 255),
                        (255, 255, 255, 0),
                        (0, 0, 0, 255),
                    ]
                )
                image.save(root / "a.png")
                frames = [
                    {
                        "file": "a.png",
                        "delay": d,
                        "distance": 0,
                        "sound_id": 0,
                        "offset_x": x,
                        "offset_y": 0,
                    }
                    for d, x in ((2, 0), (0, displacement))
                ]
                row = {
                    "action": "Walk",
                    "direction": 0,
                    "action_id": 1,
                    "action_done": 0,
                    "path": ".",
                    "frames": frames,
                }
                profile = {"rows": [row], "center_x": 0, "center_y": 0}
                (root / "manifest.json").write_text(
                    json.dumps({"profiles": [profile]})
                )
            self.assertEqual(
                compare(source / "a.png", new / "a.png", 1, 0), (0.0, 1.0, 1.0, 1, 1)
            )
            (result,) = measure(("Test", source, new, folder / "images" / "Test", []))
            self.assertEqual(
                (result["entries"], result["ticks"], result["frame"]), (2, 4, 1)
            )
            self.assertEqual(
                (result["iou"], result["centered"], result["drift_px"]),
                (0.75, 1.0, 0.25),
            )
            self.assertTrue((folder / result["image"]).is_file())

"""Small regression fixtures for merging disjoint animation edits."""

import copy
import struct
import tempfile
import unittest
from pathlib import Path

from merge_poses import apply, values, write_glb


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.data = bytearray(struct.pack("<4f", 0, 1, 2, 3))
        self.doc = {
            "buffers": [{"byteLength": 16}],
            "bufferViews": [{"buffer": 0, "byteLength": 16}],
            "nodes": [],
            "accessors": [
                {"bufferView": 0, "type": "SCALAR", "componentType": 5126, "count": 1},
                {
                    "bufferView": 0,
                    "type": "VEC3",
                    "componentType": 5126,
                    "byteOffset": 4,
                    "count": 1,
                },
            ],
            "animations": [
                {
                    "name": name,
                    "channels": [],
                    "extras": {},
                    "samplers": [{"input": 0, "output": 1}],
                }
                for name in ("Walk", "Sit")
            ],
        }

    def test_shared_outputs_are_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            patch = Path(d) / "edit.glb"
            write_glb(patch, copy.deepcopy(self.doc), struct.pack("<4f", 0, 4, 5, 6))
            apply(self.doc, self.data, patch, {"Sit"})
            ids = [a["samplers"][0]["output"] for a in self.doc["animations"]]
            self.assertEqual(ids, [1, 2])
            self.assertEqual(
                values(self.doc, self.data, 1), struct.pack("<3f", 1, 2, 3)
            )
            self.assertEqual(
                values(self.doc, self.data, 2), struct.pack("<3f", 4, 5, 6)
            )

    def test_different_timing_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            patch = Path(d) / "edit.glb"
            write_glb(patch, copy.deepcopy(self.doc), struct.pack("<4f", 1, 4, 5, 6))
            with self.assertRaisesRegex(ValueError, "timeline"):
                apply(self.doc, self.data, patch, {"Sit"})

"""Regression checks for lossless packing and native frame selection."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from cast_export import export, game_keys
from merge_poses import write_glb

from scripts.third_person.actors import Model


class Packing(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "test.glb"
        self.dst = Path(tmp.name) / "packed.glb"
        raw = bytearray()
        doc = {
            "asset": {
                "version": "2.0",
                "extras": {"playbackSubdivisions": 4, "spriteReferenceHeight": 1.8},
            },
            "nodes": [{}, {}],
            "buffers": [{}],
            "accessors": [],
            "bufferViews": [],
        }

        def put(arr, kind):
            data = np.array(arr, dtype="<f4")
            idx = len(doc["accessors"])
            doc["accessors"].append(
                {
                    "bufferView": idx,
                    "count": len(data),
                    "componentType": 5126,
                    "type": kind,
                }
            )
            doc["bufferViews"].append(
                {"buffer": 0, "byteOffset": len(raw), "byteLength": data.nbytes}
            )
            raw.extend(data.tobytes())
            return idx

        put([99.0], "SCALAR")
        inv = put([np.eye(4)], "MAT4")
        doc["skins"] = [{"inverseBindMatrices": inv, "joints": [0]}]
        doc["meshes"] = [
            {
                "primitives": [
                    {"attributes": {"POSITION": put([[0.0, 0.0, 0.0]], "VEC3")}}
                ]
            }
        ]
        doc["images"] = [{"bufferView": put([2.5], "SCALAR")}]
        times = put([0, 0.01, 0.04, 0.06, 0.10, 0.12, 0.16, 0.20], "SCALAR")
        doc["accessors"][times].update(min=[0], max=[0.20])
        self.pts = np.arange(24, dtype="<f4").reshape(-1, 3)
        clip = {
            "name": "Test",
            "extras": {"frames": [[0, 0, 0], [1, 1, 0], [1, 0, 1]], "actionDone": 1},
            "channels": [],
            "samplers": [],
        }
        for i in range(2):
            clip["samplers"].append(
                {
                    "input": times,
                    "output": put(self.pts, "VEC3"),
                    "interpolation": "STEP" if i else "LINEAR",
                }
            )
            clip["channels"].append(
                {"sampler": i, "target": {"node": i, "path": "translation"}}
            )
        doc["animations"] = [clip]
        write_glb(self.src, doc, raw)

    def test_roundtrip(self):
        for native in (True, False):
            with self.subTest(native=native):
                export(self.src, self.dst, native=native)
                src = Model(self.src)
                out = Model(self.dst)
                self.assertEqual(len(out.doc["accessors"]), 4)
                self.assertEqual(len(out.doc["bufferViews"]), 5)
                self.assertEqual(
                    src.view(src.doc["images"][0]["bufferView"]),
                    out.view(out.doc["images"][0]["bufferView"]),
                )
                np.testing.assert_array_equal(
                    out.get(out.skin["inverseBindMatrices"])[0], np.eye(4).ravel()
                )
                clip = out.doc["animations"][0]
                self.assertEqual(clip["extras"], src.doc["animations"][0]["extras"])
                self.assertEqual(clip["channels"], src.doc["animations"][0]["channels"])
                a, b = clip["samplers"]
                self.assertEqual(a["output"], b["output"])
                self.assertEqual(b["interpolation"], "STEP")
                np.testing.assert_array_equal(
                    out.get(a["output"]), self.pts[[0, 2, 5, 7]] if native else self.pts
                )
                self.assertEqual(
                    "playbackSubdivisions" in out.doc["asset"]["extras"], not native
                )
                self.assertEqual(
                    out.doc["asset"]["extras"]["spriteReferenceHeight"], 1.8
                )

    def test_missing_ambiguous_or_repeated_time(self):
        for times in (
            [0, 0.06, 0.12, 0.2],
            [0, 0.04, 0.04, 0.12, 0.2],
            [0, 0.04, 0.04001, 0.12, 0.2],
            [0, 0.04, 0.12, 0.19],
            [0.0, 0.04],
        ):
            with self.assertRaises(ValueError):
                game_keys(Model(self.src).doc["animations"][0]["extras"], times)

    def test_protect_source(self):
        self.dst.hardlink_to(self.src)
        for out in (self.src, self.dst):
            with self.assertRaises(ValueError):
                export(self.src, out)

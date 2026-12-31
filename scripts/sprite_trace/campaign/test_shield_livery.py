"""Check the material boundaries and byte identity of untouched GLB data."""

import os
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

import shield_livery as sl


class Surfaces(unittest.TestCase):
    def test_skirt_and_greave_can_share_the_same_height(self):
        faces = np.array([[0, 1, 2], [2, 3, 4], [5, 6, 7]])
        heights = np.array([14, 17, 22, 23, 24, 22, 23, 24])
        np.testing.assert_array_equal(sl.greaves(faces, heights), [True, True, False])
        xyz = np.array([[[3, 23, 4], [3, 23, 4]]], dtype="f")
        skirt, plate = sl.zones(xyz, np.array([[False, True]]), (2, 1))[0]
        self.assertEqual(skirt[1], 255)
        self.assertEqual(plate[1], 0)
        self.assertGreater(plate[2], skirt[2])

    def test_dark_green_and_protected_areas(self):
        # Even a loose armor mask must leave fingers and bright cloth alone.
        old = np.array(
            [
                [204, 196, 182],
                [215, 182, 155],
                [53, 55, 47],
                [176, 88, 45],
                [166, 202, 15],
                [10, 25, 30],
            ],
            "u1",
        )
        bands = np.array(
            [
                [255, 0, 0],
                [0, 255, 0],
                [0, 0, 255],
                [0, 0, 255],
                [0, 0, 255],
                [0, 0, 0],
            ],
            "u1",
        )
        field = np.tile([172, 196, 20, 206], (len(old), 1))
        green = sl.finish(old, old, bands, field, 5)
        self.assertGreater(int(green[0, 1]) - int(green[0, 2]), 140)
        self.assertGreater(green[1, 2], green[1, 0])
        self.assertGreater(green[2, 0], green[2, 2])
        np.testing.assert_array_equal(green[3:], old[3:])
        field[:, :3] = [35, 30, 29]
        black = sl.finish(old, old, bands, field, 4)
        self.assertLess(black[:2].max(), 58)
        np.testing.assert_array_equal(black[2:], old[2:])
        with self.assertRaises(ValueError):
            sl.finish(old, old, bands, field, 2)

    def test_shield_keeps_dark_field_and_rim(self):
        ref = Image.fromarray(
            np.array([[[155, 12, 8], [50, 41, 38], [185, 165, 147]]], "u1")
        )
        old = np.array([[[190, 203, 220], [20, 15, 12], [185, 165, 147]]], "u1")
        now = np.asarray(sl.lion(Image.fromarray(old), ref))
        self.assertLess(now[0, 0].max(), 115)
        np.testing.assert_array_equal(now[0, 1:], old[0, 1:])

    @unittest.skipUnless(
        os.getenv("SHIELD_SOURCE") and os.getenv("SHIELD_LIVERY"),
        "set SHIELD_SOURCE and SHIELD_LIVERY to compare Soldier A exports",
    )
    def test_material_files_only(self):
        before, after = [
            sl.Model(Path(os.environ[key]))
            for key in ("SHIELD_SOURCE", "SHIELD_LIVERY")
        ]
        self.assertEqual(before.doc.keys(), after.doc.keys())
        for key in before.doc:
            if key not in ("bufferViews", "buffers"):
                self.assertEqual(before.doc[key], after.doc[key], key)
        slots = sl.slots(before)
        edits = {
            slots[k]["bufferView"] for k in [("coat", 4), ("coat", 5), ("shield", 4)]
        }
        diff = set()
        for i, (old, new) in enumerate(
            zip(before.doc["bufferViews"], after.doc["bufferViews"], strict=True)
        ):
            self.assertEqual(
                dict(old, byteLength=0, byteOffset=0),
                dict(new, byteLength=0, byteOffset=0),
            )
            if before.view(i) != after.view(i):
                diff.add(i)
        self.assertEqual(diff, edits)
        # Check actual atlas samples across both thighs. A gold highlight
        # and a pale hem overlap here in the bind pose.
        attr = sl.body(after)["attributes"]
        xyz = after.get(attr["POSITION"]) * 58 / 1.8
        tris = after.get(sl.body(after)["indices"]).reshape(-1, 3)
        plates = np.unique(tris[sl.greaves(tris, xyz[:, 1])])
        upper = plates[xyz[plates, 1] > 21]
        self.assertGreater(len(upper), 100)
        with Image.open(BytesIO(after.view(slots["coat", 5]["bufferView"]))) as atlas:
            x, y = (after.get(attr["TEXCOORD_0"])[upper] * atlas.size).astype(int).T
            colors = np.asarray(atlas)[y % atlas.height, x % atlas.width].astype(int)
            self.assertFalse(np.any(colors[:, 2] > colors[:, :2].max(1) + 14))

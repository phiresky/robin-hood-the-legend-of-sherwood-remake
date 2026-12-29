"""The optional distance palette must never contaminate the close-up model."""

import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image

from batches import height
from officer_surface import (
    BANKS,
    REGIONS,
    labels,
    masks,
    palette,
    sprite_atlas,
    uv_labels,
)


def swatches(bank):
    """Three separate triangles for a face, a thumb and a boot."""
    nodes = [SimpleNamespace(name=s) for s in ("Head", "LeftCurlThumb2", "LeftFoot")]
    return SimpleNamespace(
        a=SimpleNamespace(
            asset=SimpleNamespace(extras={"spriteReferenceHeight": height(bank)})
        ),
        ids=list(range(3)),
        nodes=nodes,
        j=np.repeat(np.arange(3)[:, None], 3, axis=0),
        w=np.ones((9, 1)),
        v=np.repeat([[1.0, 54.0, 5.0], [13.0, 31.0, 2.0], [7.0, 5.0, 4.0]], 3, axis=0),
        uv=np.array(
            [
                [0.03, 0.1],
                [0.28, 0.1],
                [0.15, 0.85],
                [0.37, 0.1],
                [0.60, 0.1],
                [0.49, 0.85],
                [0.72, 0.1],
                [0.96, 0.1],
                [0.84, 0.85],
            ]
        ),
        faces=np.arange(9).reshape(3, 3),
        pic=Image.new("RGB", (96, 32), (128, 74, 43)),
    )


class OfficerSurfaceTest(unittest.TestCase):
    def test_partition(self):
        for bank in sorted(BANKS):
            with self.subTest(bank=bank):
                a = swatches(bank)
                ids = labels(a, bank)
                self.assertEqual(
                    [REGIONS[i] for i in ids[::3]], ["head", "gauntlets", "boots"]
                )
                np.testing.assert_array_equal(
                    sum(masks(a, bank).values()), np.ones(len(ids), int)
                )
                self.assertNotIn("head", palette(bank))
                self.assertEqual("cloak" in palette(bank), bank.startswith("Officer"))

    def test_no_source_edits_or_face_tint(self):
        for bank in ("Officer02", "Officier B01"):
            a = swatches(bank)
            raw = a.pic.tobytes()
            uv = a.uv.copy()
            painted = sprite_atlas(a, bank)
            lookup = uv_labels(a, bank)
            self.assertEqual(lookup.getpixel((47, 9)), REGIONS.index("gauntlets"))
            self.assertEqual(lookup.getpixel((0, 31)), 255)
            self.assertEqual(painted.getpixel((14, 9)), a.pic.getpixel((14, 9)))
            self.assertNotEqual(painted.getpixel((47, 9)), a.pic.getpixel((47, 9)))
            self.assertEqual(sprite_atlas(a, bank, strength=0).tobytes(), raw)
            self.assertEqual(a.pic.tobytes(), raw)
            np.testing.assert_array_equal(a.uv, uv)

    def test_wrong_bank_rejected(self):
        with self.assertRaises(ValueError):
            labels(swatches("Officer03"), "Officer01")

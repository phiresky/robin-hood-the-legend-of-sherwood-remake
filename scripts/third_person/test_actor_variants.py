"""Small KHR_materials_variants fixtures and optional native release checks."""

import json
import os
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from .actors import VARIANTS, material_for, variant_names


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "extensions": {
                VARIANTS: {"variants": [{"name": "Officer02"}, {"name": "Officer05"}]}
            },
            "materials": [
                {"pbrMetallicRoughness": {"baseColorTexture": {"index": i}}}
                for i in range(5)
            ],
        }

    def test_explicit_nonzero_ids_and_default(self):
        self.assertEqual(variant_names(self.doc, "Officer"), ["Officer02", "Officer05"])
        body = {
            "material": 1,
            "extensions": {VARIANTS: {"mappings": [{"material": 3, "variants": [1]}]}},
        }
        prop = {
            "material": 0,
            "extensions": {
                VARIANTS: {"mappings": [{"material": 4, "variants": [1, 0]}]}
            },
        }
        for prim, expected in [
            (body, [1, 1, 3]),
            (prop, [0, 4, 4]),
            ({"material": 2}, [2] * 3),
        ]:
            indices = [
                material_for(self.doc, prim, opt)["baseColorTexture"]["index"]
                for opt in (None, 0, 1)
            ]
            self.assertEqual(indices, expected)

    def test_invalid_families(self):
        for name in ("Officer02", "Officer5", "Knight01", "../Officer02"):
            self.doc["extensions"][VARIANTS]["variants"][1]["name"] = name
            with self.assertRaises(ValueError):
                variant_names(self.doc, "Officer")

    def test_invalid_material_mapping(self):
        for material, variants in [
            (8, [0]),
            (-1, [0]),
            (1, [-1]),
            (2, [0, 0]),
            (1, [2]),
        ]:
            primitive = {
                "material": 0,
                "extensions": {
                    VARIANTS: {
                        "mappings": [{"material": material, "variants": variants}]
                    }
                },
            }
            with self.assertRaises(ValueError):
                material_for(self.doc, primitive, 0)


@unittest.skipUnless(
    os.environ.get("SHARED_CAST") and os.environ.get("REFERENCE_CAST"),
    "Set SHARED_CAST and REFERENCE_CAST to compare native cast directories",
)
class NativeReleaseTests(unittest.TestCase):
    def test_shared_release(self):
        shared = Path(os.environ["SHARED_CAST"])
        reference = Path(os.environ["REFERENCE_CAST"])
        aliases = json.loads((shared / "variants.json").read_bytes())
        banks = {p.stem for p in reference.glob("*.png")}
        self.assertEqual({p.stem for p in shared.glob("*.png")}, banks)
        self.assertTrue(aliases and aliases.keys() <= banks)
        rigs = {}
        for bank in sorted(banks):
            rigs.setdefault(aliases.get(bank, bank), bank)
            with (
                Image.open(reference / (bank + ".png")) as a,
                Image.open(shared / (bank + ".png")) as b,
            ):
                self.assertEqual((a.size, a.mode), (b.size, b.mode), bank)
                self.assertTrue(a.tobytes() == b.tobytes(), bank)
        self.assertEqual({p.stem for p in shared.glob("*.bin")}, rigs.keys())
        for bank in sorted(banks):
            family = aliases.get(bank, bank)
            master = rigs[family] == bank
            first = (reference / (bank + ".bin")).read_bytes()
            second = (shared / (family + ".bin")).read_bytes()
            # Each atlas must still map to the same triangles and UVs. The
            # master's deformation and animation replace independent fits.
            self.assertEqual(first[:16], second[:16], bank)
            n, indices, bones, clips = np.frombuffer(first[:16], "<u4").tolist()
            a = np.frombuffer(first, "<f4", n * 9, 16).reshape(n, 9)
            b = np.frombuffer(second, "<f4", n * 9, 16).reshape(n, 9)
            np.testing.assert_array_equal(a[:, 6:], b[:, 6:], err_msg=bank)
            start = 16 + n * 9 * 4
            end = start + indices * 4
            self.assertTrue(first[start:end] == second[start:end], bank)
            pos = end + n * 8 * 4
            if master:
                self.assertTrue(first[:pos] == second[:pos], bank)
            for _ in range(clips):
                self.assertEqual(first[pos : pos + 8], second[pos : pos + 8], bank)
                action, frames = np.frombuffer(first[pos : pos + 8], "<u4").tolist()
                pos += 8
                count = frames * bones * 16
                if master:
                    # BLAS implementations can round matrix products differently.
                    np.testing.assert_allclose(
                        np.frombuffer(first, "<f4", count, pos),
                        np.frombuffer(second, "<f4", count, pos),
                        atol=1e-10,
                        rtol=0,
                        err_msg=f"{bank}/{action}",
                    )
                pos += count * 4
            self.assertEqual((len(first), len(second)), (pos, pos))

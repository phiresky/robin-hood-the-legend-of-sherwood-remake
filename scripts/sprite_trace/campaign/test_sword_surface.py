"""Verify the blade, case, and strap UVs and exported glTF materials."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from mesh_contacts import first_pair
from reconstruct_sheath_mesh import hanger, scabbard, sword
from sword_surface import BLADE, CASE, HEIGHT, REGIONS, WIDTH, textures, unwrap


def check_uv(uv, faces):
    xy = uv * [WIDTH, HEIGHT]
    chart = np.full(len(xy), -1)
    for i, (l, t, r, b) in enumerate(REGIONS):
        inside = np.all((xy > [l, t]) & (xy < [r, b]), axis=1)
        chart[inside] = i
    if np.any(chart < 0) or np.any(np.ptp(chart[faces], axis=1)):
        raise AssertionError("A face extends outside its material region")
    a, b, c = xy[faces].transpose(1, 0, 2)
    u, v = b - a, c - a
    if np.any(abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) < 1e-5):
        raise AssertionError("A UV triangle has collapsed to a line")


class Surfaces(unittest.TestCase):
    def test_lofts_and_caps(self):
        for name, (xyz, n, rgb, faces) in (
            ("Sword", sword(1.8, False)),
            ("Sword", sword(1.78, True)),
            ("Scabbard", scabbard(1.85)),
            ("Scabbard", scabbard(1.79, full_depth=True)),
            ("Scabbard hanger", hanger(32.22)),
        ):
            with self.subTest(name=name, count=len(xyz)):
                uv, nn = unwrap(name, xyz, n, rgb)
                check_uv(uv, faces.reshape(-1, 3))
                np.testing.assert_allclose(np.linalg.norm(nn, axis=1), 1, atol=2e-6)
                self.assertGreater((nn * n).sum(1).min(), 0.7)
                if name == "Scabbard":
                    # No triangle along the leather shaft wraps back across
                    # the whole circumference at the angular seam.
                    y = uv[: 11 * 48, 1].reshape(-1, 4)
                    self.assertLess(float(np.ptp(y, axis=1).max()), 0.055)

    def test_sword_passes_through_the_mouth_and_stays_inside_the_chape(self):
        blade, _, _, triangles = sword(1.79, False)
        case, _, _, faces = scabbard(1.79, full_depth=True)
        blade = blade * [-1, -1, 1]
        self.assertGreater(blade[:, 1].min() + 0.1181, case[:, 1].min())
        for hilt in np.linspace(0.1181, 0.84, 121):
            crossing = first_pair(
                blade + [0, hilt, 0],
                triangles.reshape(-1, 3),
                np.eye(3),
                case,
                faces.reshape(-1, 3),
            )
            self.assertIsNone(crossing, (hilt, crossing))

    def test_unsupported_layout(self):
        p, n, c, _ = sword(1.8, False)
        p[7] += [0.1, 0.2, 0.0]
        with self.assertRaises(ValueError):
            unwrap("Sword", p, n, c)

    def test_color_and_roughness_regions(self):
        albedo, metal = textures()
        self.assertEqual(albedo.size, (WIDTH, HEIGHT))
        self.assertEqual(metal.size, (WIDTH // 2, HEIGHT // 2))

        def middle(region):
            l, t, r, b = REGIONS[region]
            return np.array(metal)[(t + b) // 4, (l + r) // 4]

        self.assertLess(middle(CASE)[2], 25)
        self.assertGreater(middle(BLADE)[2], 125)
        self.assertLess(middle(BLADE)[1], middle(CASE)[1])


def audit(src, dst):
    a, b = Model(src), Model(dst)

    def identical(x, y, what):
        if x != y:
            raise AssertionError(f"{src.name} changed {what}")

    def unchanged(first, last, what):
        # Repacking can renumber views. Preserve the encoding as well as
        # the bytes, including normalized signed tangents on town outfits.
        old = a.doc["accessors"][first].copy()
        new = b.doc["accessors"][last].copy()
        left, right = old.pop("bufferView"), new.pop("bufferView")
        identical(old, new, what + " encoding")
        identical(a.view(left), b.view(right), what)

    identical(a.nodes, b.nodes, "hierarchy")
    for x, y in zip(
        a.doc["images"], b.doc["images"][: len(a.doc["images"])], strict=True
    ):
        identical(a.view(x["bufferView"]), b.view(y["bufferView"]), "existing texture")
    identical(a.doc.get("extensions"), b.doc.get("extensions"), "variant table")
    identical(a.doc.get("skins"), b.doc.get("skins"), "skin")
    unchanged(a.skin["inverseBindMatrices"], b.skin["inverseBindMatrices"], "bind pose")
    for x, y in zip(a.doc["animations"], b.doc["animations"], strict=True):
        for k in ("name", "extras", "channels"):
            identical(x[k], y[k], x["name"] + " " + k)
        for t, u in zip(x["samplers"], y["samplers"], strict=True):
            identical(t.get("interpolation"), u.get("interpolation"), "timing")
            for key in ("input", "output"):
                unchanged(t[key], u[key], "animation data")
    marked = set()
    for node in b.nodes:
        if "mesh" not in node:
            continue
        name = node["name"]
        target = name in ("Scabbard", "Sword", "Scabbard hanger")
        old, new = [m.doc["meshes"][node["mesh"]]["primitives"] for m in (a, b)]
        for x, y in zip(old, new, strict=True):
            identical(x.get("extensions"), y.get("extensions"), name + " variants")
            unchanged(x["indices"], y["indices"], "triangles")
            for key, source in x["attributes"].items():
                if target and key in ("NORMAL", "COLOR_0"):
                    continue
                unchanged(source, y["attributes"][key], name + " " + key)
            mat = b.doc["materials"][y["material"]]
            if not target:
                identical(a.doc["materials"][x["material"]], mat, name + " material")
                continue
            pbr = mat["pbrMetallicRoughness"]
            check_uv(
                b.get(y["attributes"]["TEXCOORD_0"]), b.get(y["indices"]).reshape(-1, 3)
            )
            if "COLOR_0" in y["attributes"]:
                raise AssertionError("The old solid color would tint the leather")
            for slot in ("baseColorTexture", "metallicRoughnessTexture"):
                image = b.doc["textures"][pbr[slot]["index"]]["source"]
                if image < len(a.doc["images"]):
                    raise AssertionError(f"Unexpected {slot} on {name}")
            marked.add(name)
    if "Sword" not in marked:
        raise AssertionError("Missing sword")
    return marked


@unittest.skipUnless(
    os.getenv("SWORD_SOURCE") and os.getenv("SWORD_FINISH"),
    "Set SWORD_SOURCE and SWORD_FINISH for the GLB comparison",
)
class Export(unittest.TestCase):
    def test_geometry_and_motion(self):
        audit(Path(os.environ["SWORD_SOURCE"]), Path(os.environ["SWORD_FINISH"]))

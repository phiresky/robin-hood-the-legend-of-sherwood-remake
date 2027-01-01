"""Check the grip, point, bevels and retained rig of the two-handed fighter."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

import greatsword_hilt as hilt
from reconstruct_sheath_mesh import sword


class Grip(unittest.TestCase):
    def test_fittings_and_point(self):
        points, normals, _, indices = sword(1.78, True)
        out, adjusted = hilt.fit(points, normals, indices)
        px = 35 / float(points[:, 1].max())
        tip = points[:, 1] == points[:, 1].max()
        np.testing.assert_array_equal(out[tip], points[tip])
        self.assertAlmostEqual(float(np.ptp(out[:, 0])), float(np.ptp(points[:, 0])))
        pommel = out[(points[:, 1] * px) < -4.9]
        guard = out[hilt.GUARD : hilt.BLADE]
        self.assertLess(float(pommel[:, 1].max() * px), -6.4)
        self.assertGreater(float(guard[:, 1].min() * px), 5.7)
        handle = out[(abs(points[:, 1] * px) < 4.5)]
        r = np.linalg.norm(handle[:, [0, 2]], axis=1) * px
        self.assertGreater(float(r.min()), 0.41)
        self.assertLess(float(r.max()), 0.5)
        np.testing.assert_allclose(np.linalg.norm(adjusted, axis=1), 1.0, atol=2e-6)
        faces = indices.reshape(-1, 3)
        new = hilt.geometric_normals(out.astype(float), faces)
        old = hilt.geometric_normals(points.astype(float), faces)
        np.testing.assert_allclose(
            (new * adjusted).sum(1), (old * normals).sum(1), atol=2e-5
        )

    def test_reject_other_blades_and_repeated_passes(self):
        for great in (False, True):
            points, normals, _, indices = sword(1.78, great)
            if great:
                points, normals = hilt.fit(points, normals, indices)
            with self.assertRaises(ValueError):
                hilt.fit(points, normals, indices)


def check_grip_edits(test, a, b, expected):
    """Require every other primitive, bank, clock and texture to survive intact."""
    test.assertEqual(a.nodes, b.nodes)
    for key in ("materials", "extensions", "skins"):
        test.assertEqual(a.doc.get(key), b.doc.get(key))

    def same(i, j):
        np.testing.assert_array_equal(a.get(i), b.get(j))

    same(a.skin["inverseBindMatrices"], b.skin["inverseBindMatrices"])
    for x, y in zip(a.doc["images"], b.doc["images"], strict=True):
        test.assertEqual(a.view(x["bufferView"]), b.view(y["bufferView"]))
    for x, y in zip(a.doc["animations"], b.doc["animations"], strict=True):
        for key in ("name", "extras", "channels"):
            test.assertEqual(x[key], y[key])
        for s, t in zip(x["samplers"], y["samplers"], strict=True):
            test.assertEqual(s.get("interpolation"), t.get("interpolation"))
            for key in ("input", "output"):
                same(s[key], t[key])
    modified = set()
    for node in b.nodes:
        if "mesh" not in node:
            continue
        i = node["mesh"]
        for part, (x, y) in enumerate(
            zip(
                a.doc["meshes"][i]["primitives"],
                b.doc["meshes"][i]["primitives"],
                strict=True,
            )
        ):
            test.assertEqual(x.get("extensions"), y.get("extensions"))
            same(x["indices"], y["indices"])
            test.assertEqual(x["attributes"].keys(), y["attributes"].keys())
            for k, v in x["attributes"].items():
                key = node["name"], part, k
                if key in expected:
                    modified.add(key)
                    test.assertFalse(
                        np.array_equal(a.get(v), b.get(y["attributes"][k]))
                    )
                else:
                    same(v, y["attributes"][k])
    test.assertEqual(modified, expected)


@unittest.skipUnless(
    os.getenv("GREAT_SOURCE") and os.getenv("GREAT_HILT"),
    "Set GREAT_SOURCE and GREAT_HILT for the two-handed sword comparison",
)
class Export(unittest.TestCase):
    def test_only_hilt_changes(self):
        a, b = [Model(Path(os.environ[key])) for key in ("GREAT_SOURCE", "GREAT_HILT")]
        check_grip_edits(self, a, b, {("Sword", 0, "POSITION"), ("Sword", 0, "NORMAL")})


if __name__ == "__main__":
    unittest.main()

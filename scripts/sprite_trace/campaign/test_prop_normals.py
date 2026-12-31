"""Exercise hard cap boundaries and compare every triangle of a packed rig."""

import os
import unittest
from pathlib import Path

import numpy as np
import trimesh
from scripts.third_person.actors import Model

import prop_normals as props


def rod(n=16):
    return trimesh.creation.cylinder(
        0.02, segment=[[-0.7, 0.1, 0.2], [0.2, 0.5, 1.1]], sections=n
    )


class HardCorners(unittest.TestCase):
    def test_smooth_sides_and_two_flat_caps(self):
        for sections in (6, 8, 10, 16, 24):
            with self.subTest(n=sections):
                mesh = rod(sections)
                pos = mesh.vertices.astype("f")
                faces = mesh.faces[::-1].copy()
                ids, normal, new, n = props.split(pos, mesh.vertex_normals, faces)
                self.assertEqual(n, 1)
                self.assertEqual(len(ids), 4 * sections + 2)
                np.testing.assert_array_equal(pos[ids][new], pos[faces])
                np.testing.assert_allclose(np.linalg.norm(normal, axis=1), 1, atol=1e-6)
                axis = np.array([0.9, 0.4, 0.9])
                axis /= np.linalg.norm(axis)
                dots = np.abs(normal[new] @ axis)
                caps = dots[:, 0] > 0.9
                self.assertEqual(int(caps.sum()), 2 * sections)
                np.testing.assert_allclose(dots[caps], 1, atol=1e-6)
                np.testing.assert_allclose(dots[~caps], 0, atol=1e-5)
                for k, triangle in enumerate(new):
                    projected = normal[triangle] @ mesh.face_normals[::-1][k]
                    self.assertGreater(projected.min(), 0.85)
                self.assertEqual(props.split(pos[ids], normal, new)[-1], 0)

    def test_keep_unrelated_solids_and_original_vertices(self):
        box = trimesh.creation.box()
        both = trimesh.util.concatenate([rod(10), box, rod(16)])
        pos, normal = both.vertices.copy(), both.vertex_normals.copy()
        ids, shading, new, n = props.split(pos, normal, both.faces)
        self.assertEqual(n, 2)
        np.testing.assert_array_equal(ids[: len(pos)], np.arange(len(pos)))
        np.testing.assert_array_equal(pos[ids][new], pos[both.faces])
        np.testing.assert_array_equal(shading[22:30], normal[22:30])
        np.testing.assert_array_equal(normal, both.vertex_normals)

    def test_reject_taper_and_bad_winding(self):
        mesh = rod()
        p, f, n = mesh.vertices.copy(), mesh.faces.copy(), mesh.vertex_normals
        f[0] = f[0, ::-1]
        self.assertEqual(props.split(p, n, f)[-1], 0)
        p[1, 1] += 0.012
        self.assertEqual(props.split(p, n, mesh.faces)[-1], 0)


@unittest.skipUnless(
    os.getenv("PROP_INPUT") and os.getenv("PROP_OUTPUT"),
    "Set PROP_INPUT and PROP_OUTPUT to a matching pair",
)
class RoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = Model(Path(os.environ["PROP_INPUT"]))
        cls.after = Model(Path(os.environ["PROP_OUTPUT"]))

    def test_same_mesh_except_normals(self):
        a, b = self.before, self.after
        self.assertTrue(list(props.rigid(a)))
        self.assertFalse(list(props.rigid(b)))
        for key in ("asset", "nodes", "materials", "extensions"):
            self.assertEqual(a.doc.get(key), b.doc.get(key))
        for x, y in zip(a.doc["images"], b.doc["images"], strict=True):
            self.assertEqual(a.view(x["bufferView"]), b.view(y["bufferView"]))
        for old, new in zip(a.doc["meshes"], b.doc["meshes"], strict=True):
            for src, dst in zip(old["primitives"], new["primitives"], strict=True):
                ix, jx = a.get(src["indices"]).ravel(), b.get(dst["indices"]).ravel()
                for key in ("material", "mode", "extensions"):
                    self.assertEqual(src.get(key), dst.get(key))
                x, y = src["attributes"], dst["attributes"]
                self.assertEqual(x.keys(), y.keys())
                for key in x:
                    v, w = a.get(x[key]), b.get(y[key])
                    if len(v) == len(w):
                        np.testing.assert_array_equal(v, w)
                        np.testing.assert_array_equal(ix, jx)
                    elif key == "NORMAL":
                        np.testing.assert_allclose(
                            np.linalg.norm(w, axis=1), 1.0, atol=1.0e-5
                        )
                    else:
                        np.testing.assert_array_equal(v[ix], w[jx])

    def test_same_animations(self):
        a, b = self.before, self.after
        for x, y in zip(a.doc["animations"], b.doc["animations"], strict=True):
            self.assertEqual(x["name"], y["name"])
            self.assertEqual(x["extras"], y["extras"])
            self.assertEqual(x["channels"], y["channels"])
            for p, q in zip(x["samplers"], y["samplers"], strict=True):
                self.assertEqual(p.get("interpolation"), q.get("interpolation"))
                for key in ("input", "output"):
                    if a.get(p[key]).tobytes() != b.get(q[key]).tobytes():
                        self.fail((x["name"], key))


if __name__ == "__main__":
    unittest.main()

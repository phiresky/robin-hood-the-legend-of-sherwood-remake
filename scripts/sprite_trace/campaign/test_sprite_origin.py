"""Projection must move the whole actor without modifying the physical pose."""

import unittest
from types import SimpleNamespace

import numpy as np

from fastbake import Fast
from sprite_origin import add_map_origin, add_origin, origin_index, relative


class OriginTests(unittest.TestCase):
    def test_smooth_clip_uses_native_sprite_keys(self):
        clock = np.array([0, 0.04, 0.08, 0.10, 0.12, 0.2], dtype="<f4")
        # A hold of one tick on the first frame means the next key is at .08.
        extras = {"frames": [[1], [0], [1]], "loop": False}
        data = [clock, np.column_stack((clock, clock, clock))]
        channel = SimpleNamespace(
            sampler=0, target=SimpleNamespace(node=0, path="translation")
        )
        sampler = SimpleNamespace(input=0, output=1)
        clip = SimpleNamespace(extras=extras, samplers=[sampler], channels=[channel])

        def transforms(values):
            m = np.eye(4)[None]
            m[0, :3, 3] = values["Hips", "translation"]
            return m

        model = SimpleNamespace(
            nodes=[SimpleNamespace(name="Hips")],
            ids=[0],
            inv=np.eye(4)[None],
            get=data.__getitem__,
            transforms=transforms,
        )
        f = SimpleNamespace(m=model, clips={"Walk": clip})
        frames = list(Fast.matrices(f, "Walk", 3))
        np.testing.assert_allclose(np.array(frames)[:, 0, 0, 3], [0, 0.08, 0.12])
        prefix = list(Fast.matrices(f, "Walk", 2))
        np.testing.assert_array_equal(frames[:2], prefix)
        with self.assertRaises(ValueError):
            list(Fast.matrices(f, "Walk", 4))

    def test_map_and_sprite_markers_are_nested(self):
        doc = {"nodes": [{"name": "Hips"}], "scenes": [{"nodes": [0]}]}
        sprite = add_origin(doc)
        with self.assertRaises(ValueError):
            add_map_origin(doc, 0)
        root = add_map_origin(doc, sprite)
        self.assertEqual(doc["scenes"][0]["nodes"], [0, root])
        self.assertEqual(doc["nodes"][root]["children"], [sprite])
        self.assertTrue(doc["nodes"][root]["extras"]["mapOrigin"])
        with self.assertRaises(ValueError):
            add_map_origin(doc, sprite)

    def test_registration_is_separate_from_bones(self):
        doc = {
            "nodes": [{"name": "Hips"}],
            "scene": 1,
            "scenes": [{"nodes": []}, {"nodes": [0]}],
        }
        index = add_origin(doc)
        self.assertEqual(index, 1)
        self.assertEqual(doc["scenes"][1]["nodes"], [0, 1])
        self.assertEqual(doc["scenes"][0]["nodes"], [])
        with self.assertRaises(ValueError):
            add_origin(doc)
        root = SimpleNamespace(extras={}, mesh=None)
        empty = SimpleNamespace(extras=doc["nodes"][index]["extras"], mesh=None)
        actor = SimpleNamespace(nodes=[root, empty], ids=[0])
        self.assertEqual(origin_index(actor), 2)
        actor.nodes.append(empty)
        with self.assertRaises(ValueError):
            origin_index(actor)
        actor.nodes = [root]
        self.assertIsNone(origin_index(actor))
        empty.mesh = 0
        actor.nodes.append(empty)
        with self.assertRaises(ValueError):
            origin_index(actor)

    def test_relative_matrices(self):
        # A skinned body, a rigid staff and the empty scene root.
        m = np.tile(np.eye(4, dtype="<f4"), (3, 1, 1))
        m[0, :3, 3] = [1, 2, 3]
        m[1, :3, 3] = [2, 3, 4]
        self.assertIs(relative(m, None), m)
        self.assertIs(relative(m, 2), m)
        m[2, 1, 3] = 0.125
        before = m.copy()
        result = relative(m, 2)
        np.testing.assert_array_equal(m, before)
        np.testing.assert_array_equal(result[:, 1, 3], [1.875, 2.875, 0])
        np.testing.assert_array_equal(result[:, :, :3], m[:, :, :3])
        self.assertEqual(result.dtype, m.dtype)

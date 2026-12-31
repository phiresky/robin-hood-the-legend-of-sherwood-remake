"""Exercise the fall audit with subframe keys, a hidden weapon and a moving root."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from fall_joins import compare, endpoints, originals


def example():
    # The last visible key is at t = 0.08. The separate closing key
    # changes translation and hides the sword.
    buffers = {
        0: np.array([0, 0.04, 0.08, 0.10, 0.12]),
        1: np.column_stack((np.arange(5), np.zeros((5, 2)))),
        2: np.array([[1.0, 1.0, 1.0]] * 4 + [[0.0, 0.0, 0.0]]),
        3: np.array([[0.0, 0.0, 0.0], [0.0, 3.0, 0.0]]),
    }
    nodes = [
        {"name": "Hips", "children": [1]},
        {"name": "Sword", "scale": [0, 0, 0], "mesh": 0},
        {"name": "Anchor", "extras": {"spriteOrigin": True}},
        {"name": "Map", "extras": {"mapOrigin": True}},
    ]
    doc = {
        "scenes": [{"nodes": [0, 2, 3]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 3}}]}],
    }
    model = SimpleNamespace(
        nodes=nodes, doc=doc, get=buffers.__getitem__, props=[1], skin={"joints": [0]}
    )
    fall = {
        "name": "DyingSword",
        "extras": {"frames": [[1, 0, 0], [0, 0, 0]]},
        "channels": [
            {"target": {"node": 0, "path": "translation"}, "sampler": 0},
            {"target": {"node": 1, "path": "scale"}, "sampler": 1},
        ],
        "samplers": [{"input": 0, "output": 1}, {"input": 0, "output": 2}],
    }
    hold = {**fall, "name": "BeingDeadSword", "channels": fall["channels"][:1]}
    return model, {105: fall, 106: hold}


class Joins(unittest.TestCase):
    def setUp(self):
        self.model, self.clips = example()
        self.world = endpoints(self.model, self.clips)
        self.a = self.world[105][1]

    def test_subframes_and_nodes_reset(self):
        np.testing.assert_array_equal(self.world[105][:, 1, 0, 3], [0, 2, 4])
        np.testing.assert_array_equal(self.world[105][:, 1, 0, 0], [1, 1, 0])
        np.testing.assert_array_equal(self.world[106][:, 1, 0, 0], [0, 0, 0])
        b = self.world[106][0]
        self.assertEqual(compare(self.model, self.a, b, 10)["disappears"], "Sword")
        self.assertEqual(compare(self.model, b, self.a, 10)["appears"], "Sword")
        close = compare(self.model, self.world[105][2], b, 10)
        self.assertEqual(close["disappears"], "")
        self.assertEqual(close["prop_px"], 0.0)

    def test_visible_tip_and_hidden_weapon(self):
        b = self.a.copy()
        b[1, :2, :2] *= -1.0
        stats = compare(self.model, self.a, b, 10)
        self.assertEqual(stats["joint_px"], 0.0)
        self.assertEqual(stats["prop_px"], 60.0)
        self.assertEqual(stats["prop"], "Sword")

    def test_registration_is_independent_of_ground_placement(self):
        b = self.a.copy()
        b[:3, 0, 3] += 3.0
        b[3, 0, 3] -= 4.0
        stats = compare(self.model, self.a, b, 10)
        self.assertEqual(stats["joint_px"], 0.0)
        self.assertEqual(stats["prop_px"], 0.0)
        self.assertEqual(stats["world_joint_px"], 30.0)
        self.assertEqual(stats["origin_px"], 30.0)
        b[2, 0, 3] += 1.0
        self.assertEqual(compare(self.model, self.a, b, 10)["joint_px"], 10.0)

    def test_all_facings_and_offsets_must_agree(self):
        def view(_root, _name, i):
            frames = [[[3, 4, "abc"], [3, 4, "abc"]] for _ in range(16)]
            if i == 106:
                frames[-1][0][0] += 1
            return frames

        with patch("fall_joins.embedded_frames", side_effect=view):
            frames = originals(None, "Hero", self.clips)
        self.assertNotEqual(frames[105][-1], frames[106][0])
        self.assertEqual(frames[105][-1], frames[106][-1])

    def test_malformed_tracks_do_not_pass(self):
        self.clips[105]["samplers"][0]["interpolation"] = "CUBICSPLINE"
        with self.assertRaisesRegex(ValueError, "unsupported sampling"):
            endpoints(self.model, self.clips)
        self.clips[105]["samplers"][0]["interpolation"] = "LINEAR"
        self.clips[105]["channels"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate translation"):
            endpoints(self.model, self.clips)


if __name__ == "__main__":
    unittest.main()

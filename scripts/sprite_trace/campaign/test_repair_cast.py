"""Regression checks for per-frame measurement and sparse GLB track edits."""

import unittest

import numpy as np
from frame_audit import compare
from repair_cast import append_track, validate


class RepairTests(unittest.TestCase):
    def test_terminal_hold_and_loop(self):
        track = np.arange(9).reshape(3, 3)
        for loop, last in ((True, 0), (False, 1)):
            np.testing.assert_array_equal(
                validate(track, "translation", 2, loop)[-1], track[last]
            )

    def test_rotation_sign_and_invalid_input(self):
        q = np.array([[0, 0, 0, 1], [0, 0, 0, -1], [0, 0, 0, 1]])
        self.assertTrue((validate(q, "rotation", 2, True)[:, 3] == 1).all())
        with self.assertRaises(ValueError):
            validate(q * 0, "rotation", 2, False)
        with self.assertRaises(ValueError):
            validate(q, "rotation", 1, False)

    def test_repair_does_not_mutate_shared_accessors(self):
        binary = bytearray(b"abcd")
        doc = {"accessors": [{"count": 2}, {"count": 2}], "bufferViews": []}
        clip = {
            "samplers": [{"input": 0, "output": 1}],
            "channels": [{"sampler": 0, "target": {"node": 0, "path": "scale"}}],
        }
        values = np.ones((2, 3), "<f4")
        append_track(doc, binary, clip, (0, "scale"), values)
        append_track(doc, binary, clip, (1, "translation"), values)
        self.assertEqual(binary[:4], b"abcd")
        self.assertEqual(doc["accessors"][1], {"count": 2})
        self.assertEqual([s["output"] for s in clip["samplers"]], [2, 3])
        self.assertEqual([v["byteOffset"] for v in doc["bufferViews"]], [4, 28])

    def test_thin_extension_and_offset(self):
        a = np.ones((20, 20), bool)
        b = np.pad(a, ((0, 0), (2, 4)))
        b[8, 22:] = True
        old = a, 400, np.array([0, 19, 0, 19, 0, 38, -19, 19])
        new = b, 404, np.array([2, 25, 0, 19, 2, 40, -17, 21])
        iou, _, edge, *_ = compare(old, new, -2, 0)
        self.assertGreater(iou, 0.99)
        self.assertEqual(edge, 4)


if __name__ == "__main__":
    unittest.main()

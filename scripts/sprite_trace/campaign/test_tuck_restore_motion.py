"""Motion regressions for Tuck’s strike, eating and robe clearance passes."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

import tuck_restore_clearance as clearance
import tuck_restore_motion as motion
from tuck_restore_guides import guides


class MotionTests(unittest.TestCase):
    @staticmethod
    def spans():
        lengths = {
            "ExecutingSword": 31,
            "TransitionRaisingSword": 10,
            "StrikingLeftSmalltalk": 6,
            "Eating": 18,
            "DroppingAle": 11,
        }
        for side in ("Left", "Right"):
            for prefix in ("", "Round", "Semiround"):
                lengths[f"Striking{prefix}{side}Sword"] = 10 if prefix else 6
        spans = {}
        start = 0
        for name, count in lengths.items():
            spans[name] = slice(start, start + count)
            start += count
        return spans

    def test_distinct_clips_guide_the_same_shared_frames(self):
        spans = self.spans()
        indexes, angles, hands = guides(spans)
        self.assertTrue((np.diff(indexes) > 0).all())

        def get(name, key):
            row = np.flatnonzero(indexes == spans[name].start + key).item()
            return np.concatenate([angles[row], hands[row].ravel()])

        for k in (1, 2, 3):
            direct = get("StrikingLeftSword", k)
            for name in ("StrikingRoundLeftSword", "StrikingSemiroundLeftSword"):
                np.testing.assert_array_equal(get(name, k + 1), direct)
            np.testing.assert_array_equal(get("ExecutingSword", 11 + k), direct)
        for k in range(4, 10):
            np.testing.assert_array_equal(
                get("TransitionRaisingSword", k), get("ExecutingSword", 21 + k)
            )
        for k in range(12):
            app = get("Eating", k)
            np.testing.assert_array_equal(app[:3], 0)
            self.assertLess(app[3], app[6])

    def test_rejects_missing_frame_before_overwriting_neighbor(self):
        spans = self.spans()
        spans["ExecutingSword"] = slice(0, 30)
        with self.assertRaisesRegex(ValueError, "ExecutingSword 30"):
            guides(spans)

    def test_vector_alignment_is_proper_for_opposing_targets(self):
        initial = np.eye(3)
        targets = np.array([[0, 1, 0], [0, -1, 0], [0, 0, 1]])
        rot = motion.align(initial, targets)
        np.testing.assert_allclose(np.linalg.det(rot), 1)
        np.testing.assert_allclose(
            (rot @ initial[:, :, None])[:, :, 0], targets, atol=1.0e-8
        )

    def test_chest_turn_is_shared_and_keeps_the_hips_still(self):
        names = (
            "Hips",
            "Spine02",
            "Spine01",
            "Spine",
            "neck",
            "Head",
            "RightShoulder",
            "LeftShoulder",
            "RightArm",
            "LeftArm",
        )
        bind = np.tile(np.eye(4), (len(names), 1, 1))
        bind[:6, 1, 3] = [0, 2, 4, 6, 7, 9]
        bind[6:, :3, 3] = [[-1, 7, 0], [1, 7, 0], [-6, 7, 0], [6, 7, 0]]
        children = ([1], [2], [3], [4, 6, 7], [5], [], [8], [9], [], [])
        actor = SimpleNamespace(
            names={name: i for i, name in enumerate(names)},
            nodes=[SimpleNamespace(children=c) for c in children],
            transforms=lambda: bind,
        )
        w = np.tile(bind, (2, 1, 1, 1))
        out = motion.body(actor, w, np.array([[72, 8, 2], [0, 0, 0]]))
        np.testing.assert_array_equal(out[:, 0], w[:, 0])
        np.testing.assert_array_equal(out[1], w[1])
        self.assertGreater(out[0, 8, 2, 3], out[0, 9, 2, 3])
        for i, kids in enumerate(children):
            for j in kids:
                delta = lambda arr, i=i, j=j: np.linalg.norm(
                    arr[0, i, :3, 3] - arr[0, j, :3, 3]
                )
                self.assertAlmostEqual(delta(out), delta(w))

    def test_swivel_keeps_the_grip_and_arm_lengths(self):
        w = np.tile(np.eye(4), (3, 1, 1))
        w[:, :3, 3] = [[0, 0, 0], [0, -5, 0], [1, -10, 5]]
        initial = w.copy()
        clearance.swivel(w, [0, 1, 2], -16, -44)
        np.testing.assert_array_equal(w[2], initial[2])
        for start, end in ((0, 1), (1, 2)):
            origin = initial[end, :3, 3] - initial[start, :3, 3]
            np.testing.assert_allclose(
                w[start, :3, 3] + w[start, :3, :3] @ origin, w[end, :3, 3], atol=1.0e-9
            )

    def test_plane_separation_releases_fingertips(self):
        fingers = [[0, -9, -0.35], [0.2, -9, -0.25], [-0.2, -9, 0.1]]
        body = [[x, y, 0] for x in (-2, 2) for y in (-10, -8)] + [[0, -9, -2]]
        verts = np.array(fingers + body)
        mask = np.arange(len(verts)) < 3
        axis, gap = clearance.correction(
            verts, mask, ~mask, np.zeros(3), clearance.planes()
        )
        self.assertLess(gap, 0)
        self.assertGreater(
            Rotation.from_rotvec(axis).apply(verts[mask])[:, 2].min(), 0.14
        )
        verts[mask, 2] += 1
        axis, gap = clearance.correction(
            verts, mask, ~mask, np.zeros(3), clearance.planes()
        )
        np.testing.assert_array_equal(axis, 0)

    def test_rejects_an_in_place_fit(self):
        src = Path("Friar Tuck.glb")
        with self.assertRaisesRegex(ValueError, "separate"):
            motion.build(src, src)


if __name__ == "__main__":
    unittest.main()

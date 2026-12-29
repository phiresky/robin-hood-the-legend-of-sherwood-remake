import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_hand import LAYOUTS, influences, palm_frame, smooth_sleeves
from guard_restore_ik import below_collar, coupled_solve, exp, fit, turn
from guard_restore_playback import midpoint, refine
from stock_playback import world_matrices


class RestoredGrip(unittest.TestCase):
    @staticmethod
    def hand():
        # Two strips joined at the palm. Their tips are spatially close but
        # separated by a long path along the mesh.
        local = np.array(
            [
                [x, -1.0 - row * 0.25, z]
                for x in (-0.12, 0.12)
                for row in range(25)
                for z in (0.0, 0.11)
            ]
        )
        faces = []
        for offset in (0, 50):
            for i in range(offset, offset + 48, 2):
                faces += [[i, i + 1, i + 2], [i + 1, i + 2, i + 3]]
        faces += [[0, 1, 50], [1, 50, 51]]
        return local, np.asarray(faces)

    def test_thumb_is_independent_and_weights_sum_to_one(self):
        local, faces = self.hand()
        for key, layout in LAYOUTS.items():
            with self.subTest(key=key):
                weights = influences(layout, local, faces)
                self.assertGreaterEqual(weights.min(), 0)
                np.testing.assert_allclose(weights.sum(1), 1)
                np.testing.assert_array_equal(weights[0], [1, 0, 0, 0, 0, 0])
                np.testing.assert_array_equal(weights[49, 4:], 0)
                np.testing.assert_array_equal(weights[99, 1:4], 0)
                self.assertGreater(weights[49, 3], 0.96)
                self.assertEqual(weights[99, 5], 1)

    def test_rejects_an_unrecognized_hand(self):
        local, faces = self.hand()
        with self.assertRaisesRegex(ValueError, "distinct thumb"):
            influences(LAYOUTS["Guard A", "Right"], local, faces[:48])

    def test_sleeve_removes_hip_influence_and_preserves_unrelated_skin(self):
        names = ["Hips", "Spine02"] + [
            side + name
            for side in ("Right", "Left")
            for name in ("Shoulder", "Arm", "ForeArm", "Hand")
        ]
        actor = SimpleNamespace(
            nodes=[SimpleNamespace(name=name) for name in names],
            ids=list(range(len(names))),
            faces=np.array([[0, 1, 2], [3, 4, 5]]),
            j=np.asarray([[0, 3, 4, 0]] * 3 + [[0, 7, 8, 0]] * 3 + [[0, 0, 0, 0]]),
            w=np.asarray([[0.15, 0.65, 0.2, 0]] * 6 + [[1.0, 0, 0, 0]]),
        )
        xyz = np.asarray(
            [
                [-3.0, 5, 0],
                [-4, 6, 0],
                [-3, 5, 1],
                [3, 5, 0],
                [4, 6, 0],
                [3, 5, 1],
                [0, 5, 0],
            ]
        )
        bind = np.tile(np.eye(4), (len(names), 1, 1))
        bind[[3, 7], 1, 3] = 10
        joints, weights = actor.j.copy(), actor.w.copy()
        smooth_sleeves(actor, bind, xyz, 1.0, joints, weights)
        np.testing.assert_array_equal(joints[-1], actor.j[-1])
        np.testing.assert_array_equal(weights[-1], actor.w[-1])
        np.testing.assert_allclose(weights.sum(1), 1)
        self.assertFalse(np.any((joints[:6] == 0) & (weights[:6] > 0)))
        self.assertTrue(((joints[:6] == 1) & (weights[:6] > 0)).any(1).all())

    def test_index_finger_stops_short_of_moving_spear_collar(self):
        stations = np.array([-8.0, 12.0, 23.9, 24.25, 24.6, 26.8])
        pole = np.tile(np.eye(4), (len(stations), 1, 1))
        pole[:, :3, 3] = [1.0, 2.0, 3.0]
        direction = np.tile([-1.0, 0.0, 0.0], (len(stations), 1))
        pole[:, :3, 1] = direction * 0.922
        origin = pole[:, :3, 3] * 32
        targets = origin + direction * (stations[:, None] * 0.922)
        result = below_collar(pole, direction, targets, 32)
        new = ((result - origin) * direction).sum(1) / 0.922
        np.testing.assert_allclose(new[:3], stations[:3])
        self.assertTrue((np.diff(new) >= -1e-10).all())
        self.assertLess(float(new.max()) + 2.33, 26.79)
        np.testing.assert_array_equal(result[:, 1:], targets[:, 1:])

    def test_banded_solver_preserves_interrupted_grip(self):
        blocks = np.array([[[6.0, 1], [1, 7]], [[5, 2], [2, 6]], [[4, 1], [1, 8]]])
        coupling = np.array([[2.0, 3], [0, 0]])
        rhs = np.arange(6.0).reshape(3, 2)
        dense = np.zeros((6, 6))
        for i in range(3):
            dense[2 * i : 2 * i + 2, 2 * i : 2 * i + 2] = blocks[i]
        dense[:2, 2:4] = dense[2:4, :2] = -np.diag(coupling[0])
        actual = coupled_solve(blocks, rhs, coupling)
        np.testing.assert_allclose(actual.ravel(), np.linalg.solve(dense, rhs.ravel()))
        np.testing.assert_allclose(actual[-1], np.linalg.solve(blocks[-1], rhs[-1]))

    def test_opposite_directions_have_a_finite_turn(self):
        vector = np.array([[0.0, 0.0, 1.0]])
        np.testing.assert_allclose(
            exp(turn(vector, -vector))[0] @ vector[0], -vector[0], atol=1e-10
        )

    def test_fit_keeps_segment_lengths_and_matches_shaft(self):
        anchors = np.tile([[0.0, 0, 0], [1, 0, 0], [2, -8, 0], [5, -14, 0]], (5, 1, 1))
        bases = np.tile(np.eye(3), (5, 4, 1, 1))
        center = np.array([0.0, -4, 0])
        axis = np.array([0.0, 0.0, 1])
        targets = np.tile([5.0, -17, 0], (5, 1))
        targets[:, 0] += np.linspace(-0.2, 0.2, 5)
        directions = np.tile([0.0, 0.6, 0.8], (5, 1))
        pose = fit(
            anchors, bases, center, axis, targets, directions, np.eye(3), np.arange(5)
        )
        segments = np.vstack([np.diff(anchors[0], axis=0), center])
        position = (pose @ segments[..., None]).sum(1)[..., 0]
        np.testing.assert_allclose(position, targets, atol=1e-4)
        np.testing.assert_allclose(pose[:, 3] @ axis, directions, atol=1e-5)
        np.testing.assert_allclose(np.linalg.det(pose), 1)


class RestoredPlayback(unittest.TestCase):
    def test_midpoints_follow_step_and_shortest_quaternion_arc(self):
        values = np.array([[0.0, 0, 0, 1], [0, 0, 0, -1]])
        np.testing.assert_array_equal(midpoint(values, True, "LINEAR"), values[:1])
        values = np.array([[1.0, 1, 1], [0, 0, 0]])
        np.testing.assert_array_equal(midpoint(values, False, "STEP"), values[:1])

    @staticmethod
    def actor():
        nodes = [
            SimpleNamespace(
                name=name,
                translation=offset,
                rotation=None,
                scale=None,
                children=[i + 1] if i < 4 else [],
            )
            for i, (name, offset) in enumerate(
                (
                    ("RightShoulder", [0, 0, 0]),
                    ("RightArm", [1, 0, 0]),
                    ("RightForeArm", [1, -8, 0]),
                    ("RightHand", [3, -6, 0]),
                    ("RightGrasp", [0, -4, 0]),
                    ("Pole", [0, 0, 0]),
                )
            )
        ]
        nodes[-1].rotation = (
            Rotation.from_rotvec(
                turn(np.array([[0.0, 1.0, 0.0]]), palm_frame("Right")[None, :, 2])[0]
            )
            .as_quat()
            .tolist()
        )
        return SimpleNamespace(
            names={node.name: i for i, node in enumerate(nodes)},
            nodes=nodes,
            a=SimpleNamespace(scenes=[SimpleNamespace(nodes=[0, 5])]),
            transforms=lambda: np.tile(np.eye(4), (len(nodes), 1, 1)),
        )

    def test_midpoint_drift_is_corrected_without_moving_old_poses_or_pole(self):
        actor = self.actor()
        tracks = {
            (node.name, "rotation"): np.tile([0.0, 0.0, 0.0, 1.0], (2, 1))
            for node in actor.nodes[:4]
        }
        axis = palm_frame("Right")[:, 2]
        tracks["RightForeArm", "rotation"] = Rotation.from_rotvec(
            np.array([-0.31, 0.31])[:, None] * axis
        ).as_quat()
        tracks["RightCurl1", "rotation"] = Rotation.from_rotvec(
            np.tile([0.83073, 0.0, 0.0], (2, 1))
        ).as_quat()
        tracks["Pole", "translation"] = world_matrices(actor, tracks)[
            :, 4, :3, 3
        ].copy()
        clock = np.array([0.0, 1.0], dtype=np.float32)
        modes = dict.fromkeys(tracks, "LINEAR")
        times, result = refine(actor, "Guard A", 1.0, tracks, modes, clock)
        self.assertGreater(len(times), 2)
        for key, original in tracks.items():
            np.testing.assert_array_equal(result[key][[0, -1]], original)
        start, end = tracks["Pole", "translation"]
        np.testing.assert_allclose(
            result["Pole", "translation"], start + (end - start) * times[:, None]
        )
        world = world_matrices(actor, result)
        np.testing.assert_allclose(
            np.cross(world[:, 4, :3, 3] - world[:, 5, :3, 3], axis), 0, atol=0.001
        )

        tracks["RightCurl1", "rotation"] = np.tile([0.0, 0.0, 0.0, 1.0], (2, 1))
        times, _ = refine(actor, "Guard A", 1.0, tracks, modes, clock)
        np.testing.assert_array_equal(times, clock)


if __name__ == "__main__":
    unittest.main()

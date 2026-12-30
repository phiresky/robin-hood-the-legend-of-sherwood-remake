"""Checks for hem motion and sample preservation without the campaign assets."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from officer_cloak import positions
from officer_mantle import enforce, flight, samples


class MantleTests(unittest.TestCase):
    def test_running_lift_lands_on_measured_side_view_positions(self):
        panels = list(range(len(positions)))
        poses = np.tile(np.eye(4), (33, len(panels), 1, 1))
        out = flight(poses, poses, "RunningUpright", 32.0, panels)
        # Each pair of game keys uses one pose. A distinct delivery sample
        # closes the cycle on the first pose.
        np.testing.assert_allclose(out[0::2][:-1], out[1::2])
        np.testing.assert_allclose(out[0], out[-1])
        edge = out[:, -1]
        point = edge[:, :3, 3] * 32.0 + edge[:, :3, :3] @ [0.22, positions[-1], -6.0]
        np.testing.assert_allclose(point[[0, 12], 1:], [[22.0, -32.0], [31.0, -34.0]])
        np.testing.assert_allclose(np.linalg.det(out[:, :, :3, :3]), 1.0, atol=1e-6)
        np.testing.assert_allclose(poses[:, :, :3, 3], 0.0)

    def test_neutral_pose_keeps_existing_drape(self):
        poses = np.tile(np.eye(4), (3, len(positions), 1, 1))
        self.assertIs(flight(poses, poses, "WaitingUpright", 32.0, positions), poses)

    def test_intermediate_samples_respect_original_nonuniform_clock(self):
        m = np.tile(np.eye(4), (3, 1, 1))
        m[:, :3, :3] = Rotation.from_euler(
            "Z", [[0.0], [90.0], [150.0]], degrees=True
        ).as_matrix()
        m[:, 0, 3] = [0.0, 5.0, 11.0]
        clock = np.array([0.0, 0.1, 0.2, 0.4, 0.8])
        native = np.array([0, 2, 4])
        q, p = samples(m, clock, native)
        np.testing.assert_allclose(p[:, 0], [0.0, 2.5, 5.0, 7.0, 11.0])
        np.testing.assert_allclose(
            Rotation.from_quat(q).as_rotvec(degrees=True)[:, 2],
            [0.0, 45.0, 90.0, 110.0, 150.0],
        )
        np.testing.assert_allclose(p[native], m[:, :3, 3])

    def test_floor_clearance_gathers_the_hem_without_lifting_the_collar(self):
        actor = SimpleNamespace(names={"Scabbard": 0})
        world = np.zeros((3, 1, 4, 4))
        cloth = np.tile(np.eye(4), (3, len(positions), 1, 1))
        ground = np.zeros((3, 1, 3))
        clip = {"extras": {"loop": False}}

        def sample(w, matrix):
            points = matrix[:, :, :3, 3].copy() * 32.0
            points[:, :, 1] += positions - 7.0
            return points

        project = sample, np.arange(len(positions))
        result = enforce(actor, world, cloth, 32.0, clip, ground, project)
        self.assertGreaterEqual(sample(world, result)[:, :, 1].min(), 0.0)
        np.testing.assert_allclose(result[:, 0, :3, 3], 0.0)
        np.testing.assert_allclose(result[:, :, 0, 3], 0.0)
        np.testing.assert_allclose(result[:, :, 2, 3], 0.0)


if __name__ == "__main__":
    unittest.main()

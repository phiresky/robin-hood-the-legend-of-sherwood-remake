"""Exercise the moving costume without a campaign install or sprite cache."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import marian_cloak as cloak
import marian_cloak_fit as ref
import marian_cloak_mesh as mesh
import numpy as np
from scipy.spatial.transform import Rotation


def shell(parts):
    """Build a test shell from its front and reverse panels, preserving UV splits."""
    points = []
    faces = []
    for _, vertices, triangles, uv in parts:
        normals, tangents = mesh.frame(vertices, triangles, uv)
        np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1)
        np.testing.assert_allclose(np.linalg.norm(tangents[:, :3], axis=1), 1)
        np.testing.assert_allclose((normals * tangents[:, :3]).sum(1), 0, atol=1.0e-6)
        np.testing.assert_array_equal(np.abs(tangents[:, 3]), 1)
        faces.extend(triangles + len(points))
        points.extend(vertices)
    attrs = {
        "POSITION": np.asarray(points),
        "JOINTS_0": np.zeros((len(points), 4), int),
        "WEIGHTS_0": np.tile([1.0, 0.0, 0.0, 0.0], (len(points), 1)),
    }
    return attrs, np.asarray(faces)


class Seams(unittest.TestCase):
    def test_oriented_cycles_only(self):
        edges = [(1, 2), (2, 0), (3, 4), (5, 3), (4, 5), (0, 1)]
        got = mesh.trails(edges)
        self.assertEqual(
            {frozenset(c) for c in got}, {frozenset([0, 1, 2]), frozenset([3, 4, 5])}
        )
        for bad in [edges[:-1], edges + [(0, 1)]]:
            with self.assertRaises(ValueError):
                mesh.trails(bad)

    def test_dress_and_cloak_share_a_waist_edge(self):
        rim = np.array(
            [
                [0.09, 1.12, -0.02],
                [0.16, 0.85, -0.03],
                [0.21, 0.17, -0.05],
                [0.08, 0.12, 0.00049],
                [-0.12, 0.13, -0.06],
                [-0.21, 0.17, -0.06],
                [-0.18, 0.71, -0.01],
                [-0.09, 1.12, -0.02],
            ]
        )
        panels = list(mesh.patch(rim))
        for _, p, _, _ in panels:
            np.testing.assert_array_equal(p[: len(rim)], rim)
        attrs, faces = shell(panels)
        mesh.check_closed(attrs, faces)
        with self.assertRaises(ValueError):
            mesh.check_closed(attrs, faces[:-1])
        with self.assertRaises(ValueError):
            mesh.check_closed(attrs, np.concatenate([faces, faces]))
        faces[1] = faces[1, ::-1]
        with self.assertRaises(ValueError):
            mesh.check_closed(attrs, faces)

    def test_watertight_at_rest_is_insufficient(self):
        elbow = np.array(
            [
                [0.20, 1.27, 0.03],
                [0.22, 1.22, 0.04],
                [0.23, 1.14, 0.02],
                [0.24, 1.12, 0],
                [0.23, 1.17, -0.03],
                [0.21, 1.23, -0.025],
                [0.2, 1.27, -0.01],
            ]
        )
        attrs, faces = shell(mesh.sleeve(elbow))
        mesh.check_closed(attrs, faces)
        # A UV split that follows a different joint opens a gap as soon as the elbow bends.
        attrs["JOINTS_0"][2, 0] = 1
        with self.assertRaises(ValueError):
            mesh.check_closed(attrs, faces)


class Drape(unittest.TestCase):
    def setUp(self):
        self.actor = SimpleNamespace(
            names={
                "Hips": 0,
                "LeftLeg": 1,
                "RightLeg": 2,
                "LeftFoot": 3,
                "RightFoot": 4,
                "Spine02": 5,
            }
        )
        self.base = np.tile(np.eye(4), (6, 1, 1))
        self.base[:, :3, 3] = [
            [0, 0.96, 0.08],
            [0.1, 0.50, 0.07],
            [-0.1, 0.50, 0.07],
            [0.1, 0.12, 0.05],
            [-0.1, 0.12, 0.05],
            [0, 1.17, 0.07],
        ]

    def test_whole_body_roll_does_not_invert_the_skirt(self):
        # The feet pass above the waist while remaining below it in hip space.
        turns = np.tile(np.eye(4), (9, 1, 1))
        turns[:, :3, :3] = Rotation.from_euler(
            "z", np.arange(9)[:, None] * 45, degrees=True
        ).as_matrix()
        poses = turns[:, None] @ self.base[None, :]
        rings = dict(cloak.dress_turns(self.actor, poses, self.base))
        self.assertEqual(set(rings), set(cloak.dress_names))
        for pose in rings.values():
            local = np.linalg.solve(turns, pose)
            np.testing.assert_allclose(
                local, np.broadcast_to(local[0], local.shape), atol=1.0e-6
            )

    def test_crossed_feet_keep_a_right_handed_basis(self):
        poses = np.tile(self.base, (7, 1, 1, 1))
        poses[:, 3, 0, 3] = np.linspace(0.2, -0.18, 7)
        poses[:, 4, 0, 3] = -poses[:, 3, 0, 3]
        for _, pose in cloak.dress_turns(self.actor, poses, self.base):
            np.testing.assert_allclose(np.linalg.det(pose[:, :3, :3]), 1)
            self.assertTrue(np.all(pose[:, 0, 0] > 0))

    def test_wrap_and_repeat_endpoints(self):
        poses = np.tile(self.base, (6, 1, 1, 1))
        pose = SimpleNamespace(name="WalkingUpright", extras={"actionId": 1})
        swing = Rotation.from_euler(
            "x", np.array([8, 20, 12, -7, 4])[:, None], degrees=True
        ).as_matrix()
        sample = np.tile([[0, 0.12, 0.03], [0, 0.65, 0.02], [0, 1.0, 0.04]], (6, 1, 1))
        with patch.object(ref, "fit", return_value=swing):
            for loop in [True, False]:
                pose.extras["loop"] = loop
                keys = dict(
                    cloak.cape_turns(self.actor, pose, poses, self.base, sample, None)
                )
                self.assertEqual(set(keys), set(cloak.cape_names))
                for transforms in keys.values():
                    np.testing.assert_allclose(
                        transforms[-1], transforms[0 if loop else -2]
                    )
                    np.testing.assert_allclose(np.linalg.det(transforms[:, :3, :3]), 1)

    def test_fit_restores_multiview_hem_direction(self):
        verts = np.array(
            [
                [x, y, z]
                for x in [-0.24, 0, 0.24]
                for y in [-0.90, -0.35]
                for z in [-0.06, 0.02]
            ]
        )
        target = Rotation.from_euler("x", 34, degrees=True)
        world = (target.apply(verts) + ref.PIN) * ref.PIXELS_PER_METRE
        projected = world @ ref.PROJECTIONS.transpose(0, 2, 1) + ref.ORIGIN
        before = Rotation.from_euler("x", 13, degrees=True)
        after = ref.optimize(
            before.as_matrix(), ref.PIN, [(p, p) for p in projected], np.eye(3), verts
        )
        distance = (target.inv() * Rotation.from_matrix(after)).magnitude()
        self.assertLess(distance, 0.5 * (target.inv() * before).magnitude())

    def test_refuse_source_as_output(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "LadyMarian.glb"
            path.write_bytes(b"untouched")
            link = path.with_name("alias.glb")
            link.hardlink_to(path)
            for output in (path, link):
                with self.assertRaisesRegex(ValueError, "separate output"):
                    cloak.build(path, output)
            self.assertEqual(path.read_bytes(), b"untouched")


if __name__ == "__main__":
    unittest.main()

"""Animated rigid props must inherit parent pose and visibility in every renderer."""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
from pygltflib import GLTF2, Node, Scene
from scipy.spatial.transform import Rotation

from fastbake import Fast
from pixel_pose import MARKERS, _attachments, _follow_roots, _world
from sequence_fit import _rigid_props
from skin import File


def fixture():
    # A rotated, non-uniformly scaled hand carries a normally hidden mace.
    # An attached metal ring remains locally visible in both frames.
    nodes = [
        Node(
            name="Hand",
            translation=[3, 0, 1],
            rotation=Rotation.from_euler("z", 90, degrees=True).as_quat().tolist(),
            scale=[2, 3, 4],
            children=[1],
        ),
        Node(
            name="Mace",
            mesh=1,
            rotation=Rotation.from_euler("x", 90, degrees=True).as_quat().tolist(),
            scale=[0, 0, 0],
            children=[2],
        ),
        Node(name="Ring", mesh=1, translation=[0, 1, 1]),
        Node(name="Staff", mesh=1),
    ]
    nodes.extend(Node(name=name) for name in (*MARKERS, "LeftForeArm", "RightForeArm"))
    scene = Scene(nodes=[0, *range(3, len(nodes))])
    model = File(GLTF2(nodes=nodes, scenes=[scene]))
    model.ids = [0, 2]
    model.inv = np.tile(np.eye(4), (2, 1, 1))
    model.get = lambda data: data
    tracks = {
        ("Mace", "translation"): np.array([[1.0, 0, 0], [1.0, 0, 0]]),
        ("Mace", "scale"): np.array([[1.0, 2, 3], [0.0, 0, 0]]),
        ("Ring", "scale"): np.ones((2, 3)),
        ("Staff", "translation"): np.array([[2.0, 2, 2], [800.0, -900, 700]]),
        ("Staff", "scale"): np.array([[2.0, 3, 4], [0.0, 0, 0]]),
    }
    channels = [
        SimpleNamespace(
            sampler=i, target=SimpleNamespace(node=model.names[name], path=path)
        )
        for i, (name, path) in enumerate(tracks)
    ]
    clip = SimpleNamespace(
        channels=channels,
        samplers=[SimpleNamespace(output=data) for data in tracks.values()],
    )
    return model, tracks, SimpleNamespace(m=model, clips={"demo": clip})


class AttachmentTests(unittest.TestCase):
    def test_scale_is_local_and_visibility_propagates_through_a_subtree(self):
        actor, tr, _ = fixture()
        np.testing.assert_array_equal(actor.transforms()[1, :3, :3], 0)
        shown, hidden = _world(actor, tr, 2)
        np.testing.assert_allclose(shown[1, :3, 3], [3, 2, 1])
        np.testing.assert_allclose(
            shown[1, :3, :3], [[0, 0, 9], [2, 0, 0], [0, 8, 0]], atol=1.0e-7
        )
        np.testing.assert_allclose(shown[2, :3, 3], [12, 2, 9])
        np.testing.assert_array_equal(hidden[1:3, :3, :3], 0)
        np.testing.assert_allclose(hidden[2, :3, 3], [3, 2, 1])
        np.testing.assert_array_equal(actor.transforms()[1, :3, :3], 0)

    def test_bake_keeps_skin_matrices_and_excludes_hidden_geometry_from_bounds(self):
        actor, tr, fixture_fast = fixture()
        shown, hidden = Fast.matrices(fixture_fast, "demo", 2)
        raw = _world(actor, tr, 2)
        np.testing.assert_allclose(shown[2:], raw[0], atol=1.0e-7)
        np.testing.assert_allclose(hidden[:2], raw[1, actor.ids], atol=1.0e-7)
        np.testing.assert_array_equal(hidden[3:6, :3], 0)
        tr["Staff", "scale"][1] = [-1, 0, 1]
        _, partly_flat = Fast.matrices(fixture_fast, "demo", 2)
        np.testing.assert_allclose(partly_flat[5, :3, 3], [800, -900, 700])

    def test_egl_pose_uses_the_same_animated_world_transform_without_a_rotation_track(
        self,
    ):
        # Exercise only CPU vertex preparation, without opening a graphics context.
        spec = importlib.util.spec_from_file_location(
            "test_egl_pose", Path(__file__).with_name("render.py")
        )
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"moderngl": MagicMock()}):
            spec.loader.exec_module(module)
        _, _, model = fixture()
        vb, nb = MagicMock(), MagicMock()
        v = np.array([[0, 1, 1.0]])
        model.parts = [(1, SimpleNamespace(JOINTS_0=None), v, v, vb, nb, None)]
        module.Model.pose(model, "demo", 0)
        np.testing.assert_allclose(
            np.frombuffer(vb.write.call_args.args[0], "f"), [12, 2, 9]
        )
        np.testing.assert_allclose(
            np.frombuffer(nb.write.call_args.args[0], "f"), [9, 0, 8], atol=1.0e-7
        )

    def test_pixel_fit_uses_world_points_without_moving_an_attached_item_twice(self):
        actor, tr, _ = fixture()
        world = _world(actor, tr, 2)
        props = {
            "Mace": np.array([[0, 1, 1.0]]),
            "Staff": np.array([[1.0, 0, 0]]),
            "Ring": np.array([[0.0, 0, 0]]),
        }
        markers = np.zeros((2, len(MARKERS), 3))
        points, anchors, _, _, visible = _attachments(
            actor, world, tr, props, 1.0, markers
        )
        np.testing.assert_array_equal(visible["Mace"], [True, False])
        np.testing.assert_array_equal(visible["Ring"], [True, False])
        np.testing.assert_array_equal(points["Ring"], points["Mace"])
        np.testing.assert_allclose(points["Mace"][0, 0], [12, 2, 9])
        np.testing.assert_allclose(points["Staff"][0, 0], [4, 2, 2])
        moved = world.copy()
        moved[:, :, 0, 3] += 1.0
        _follow_roots(actor, tr, world, moved, anchors, visible)
        self.assertNotIn(("Ring", "translation"), tr)
        np.testing.assert_allclose(tr["Mace", "translation"], [[1, 0, 0], [1, 0, 0]])
        np.testing.assert_allclose(
            tr["Staff", "translation"], [[3, 2, 2], [800, -900, 700]]
        )

    def test_sequence_fit_applies_root_scale_once_and_keeps_mounted_props_fixed(self):
        actor, tr, _ = fixture()
        poses = _world(actor, tr, 1)
        vertices = np.array([[1.0, 0, 0], [1.0, 1, 0], [1.0, 0, 1]])
        prim = SimpleNamespace(
            attributes=SimpleNamespace(POSITION=vertices), indices=np.arange(3)
        )
        actor.a.meshes = [None, SimpleNamespace(primitives=[prim])]
        roots = set(actor.a.scenes[0].nodes)
        props = list(
            _rigid_props(actor, roots, poses, tr, 1.0, np.random.default_rng(42))
        )
        self.assertEqual([x[0] for x in props], ["Staff"])
        _, origin, offsets = props[0]
        np.testing.assert_allclose(origin, [[2, 2, 2]])
        np.testing.assert_allclose(offsets[0, :, 0], 2.0)


if __name__ == "__main__":
    unittest.main()

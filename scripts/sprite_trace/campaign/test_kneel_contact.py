"""Exercise kneeling on a small, mixed-weight biped rig without campaign data."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import kneel_contact as kc
import numpy as np
from scipy.spatial.transform import Rotation


def actor():
    names = [
        "Hips",
        "LeftUpLeg",
        "LeftLeg",
        "LeftFoot",
        "LeftToeBase",
        "LeftHand",
        "RightHand",
    ]
    joints = [
        [0, 24, 0],
        [0, 0, 0],
        [0, -10, 0],
        [0, -10, 0],
        [0, -3, 3],
        [15, 0, 0],
        [-15, 0, 0],
    ]
    children = [[1, 5, 6], [2], [3], [4], [], [], []]
    nodes = [
        SimpleNamespace(name=name, children=c, translation=t, scale=None, rotation=None)
        for name, c, t in zip(names, children, joints, strict=True)
    ]
    # Include mixed ankle and kneecap weights, plus palms clear of the legs.
    points = []
    links = []
    weights = []

    def add(xyz, first, second, amount):
        points.append(xyz)
        links.append([first, second])
        weights.append([amount, 1 - amount])

    for sign in (-1, 1):
        for z in (-2, 1):
            add([sign, 0, z], 3, 2, 0.95)
        for z in (4, 6):
            add([sign, 0, z], 4, 3, 0.97)
        add([sign, 7, 0], 2, 3, 0.85)
        add([sign, 13, 1], 1, 2, 0.45)
        for k in range(9):
            add([15 * sign, 24 + k * 0.2, 0.2 * (k % 2)], 5 if sign > 0 else 6, 0, 1.0)
    a = SimpleNamespace(
        nodes=nodes,
        a=SimpleNamespace(scenes=[SimpleNamespace(nodes=[0])]),
        names={n: i for i, n in enumerate(names)},
        ids=list(range(len(names))),
        v=np.asarray(points),
        coords=np.column_stack([points, np.ones(len(points))]),
        w=np.asarray(weights),
        j=np.asarray(links),
    )
    bind = kc.world_matrices(a, {("Hips", "translation"): np.array([[0, 24, 0]])})[0]
    a.inv = np.linalg.inv(bind)
    return a, bind


def crouched(times):
    tracks = {("Hips", "translation"): np.tile([0.0, 8.6, 0.0], (len(times), 1))}
    for part, angle in zip(
        ("UpLeg", "Leg", "Foot", "ToeBase"), (-0.48, 2.4, -1.05, 0.0), strict=True
    ):
        tracks["Left" + part, "rotation"] = Rotation.from_euler(
            "x", np.full((len(times), 1), angle)
        ).as_quat()
    return tracks


class KneelContact(unittest.TestCase):
    def setUp(self):
        self.a, self.bind = actor()
        self.limb = kc.leg(self.a, self.bind, "Left")
        self.patches = list(kc.hand_patches(self.a))

    def solve(self, tracks, times, keys, name="WaitingCrouched"):
        return kc.solve(
            self.a,
            self.bind,
            {"Left": self.limb},
            self.patches,
            tracks,
            name,
            1.0,
            times,
            keys,
            True,
        )

    def test_blended_vertex_levers_match_full_skinning(self):
        tr = crouched([0])
        world = kc.world_matrices(self.a, tr)
        segments, arms, y, points = kc.levers(
            world, world[:, self.a.ids] @ self.a.inv, self.limb, 1.0
        )
        np.testing.assert_allclose(
            segments[0, 0], world[0, 2, :3, 3] - world[0, 1, :3, 3]
        )
        turn = kc.rotations(np.array([[-0.1, 0.2, 0.3, -0.05, -0.2, 0.09]]))
        pose = turn @ kc.orientation(world[:, self.limb.joints[:3]])
        parent = kc.orientation(world[:, 0])
        for i, joint in enumerate(self.limb.joints[:3]):
            tr[self.a.nodes[joint].name, "rotation"] = Rotation.from_matrix(
                kc.transpose(parent) @ pose[:, i]
            ).as_quat()
            parent = pose[:, i]
        moved = kc.world_matrices(self.a, tr)
        actual = kc.skin(self.limb.rows, moved[:, self.a.ids] @ self.a.inv)
        predicted = points + np.einsum("tiab,tkib->tka", turn - np.eye(3), arms[:, :-1])
        np.testing.assert_allclose(predicted, actual, atol=1e-8)
        np.testing.assert_allclose(
            y[:, -1] + np.einsum("tij,tij->t", arms[:, -1], turn[:, :, 1] - [0, 1, 0]),
            moved[:, 2, 1, 3],
        )

    def test_folded_leg_uses_existing_toe_and_preserves_length(self):
        times = np.array([0.0, 0.08, 0.24])
        tr = crouched(times)
        before = kc.world_matrices(self.a, tr)
        report = self.solve(tr, times, np.arange(3))
        self.assertLess(report["boot_min_px"][0], -3)
        self.assertGreater(report["boot_min_px"][1], -0.55)
        self.assertGreater(report["shin_min_px"][1], -0.55)
        angle = Rotation.from_quat(tr["LeftToeBase", "rotation"]).magnitude()
        self.assertTrue(((angle > 0.35) & (angle < 0.65)).all())
        after = kc.world_matrices(self.a, tr)
        np.testing.assert_allclose(before[:, [0, 5, 6]], after[:, [0, 5, 6]])

        def lengths(w):
            return np.linalg.norm(np.diff(w[:, 1:5, :3, 3], axis=1), axis=2)

        np.testing.assert_allclose(lengths(before), lengths(after))
        for key in tr:
            if key[1] == "rotation":
                np.testing.assert_allclose(np.linalg.norm(tr[key], axis=1), 1)
                np.testing.assert_allclose(tr[key][0], tr[key][-1])

    def test_dense_preserves_keys_and_source_motion(self):
        times = np.array([0, 0.04, 0.08, 0.20, 0.24, 0.28, 0.40])
        keys = np.array([0, 2, 4, 6])
        dense = crouched(times)
        dense["Hips", "translation"][:, 1] += [0, 0.4, 0.6, 0.4, 0.2, 0.3, 0]
        native = {key: value[keys].copy() for key, value in dense.items()}
        root = dense["Hips", "translation"].copy()
        self.solve(dense, times, keys)
        self.solve(native, times[keys], np.arange(len(keys)))
        np.testing.assert_array_equal(dense["Hips", "translation"], root)
        for key, values in native.items():
            np.testing.assert_allclose(dense[key][keys], values, atol=1e-9)

    def test_long_wall_entry_keeps_toe_reach(self):
        times = np.array([0.0, 0.08, 0.24])
        tr = crouched(times)
        old = kc.world_matrices(self.a, tr)
        offset = np.array([0.0, 1.0, 16.0])
        reach = np.linalg.norm(offset)
        limits = {4: [(offset, reach, np.eye(3), 113.0)]}
        report = kc.solve(
            self.a,
            self.bind,
            {"Left": self.limb},
            self.patches,
            tr,
            "WaitingCrouched",
            1.0,
            times,
            np.arange(3),
            True,
            limits,
        )
        new = kc.world_matrices(self.a, tr)
        drift = new[-2, 4, :3, 3] - old[-2, 4, :3, 3]
        self.assertLess(np.linalg.norm(offset + drift), reach + 0.1)
        self.assertGreater(report["boot_min_px"][1], -0.6)

    def test_nonloop_closing_sample_holds_final_pose(self):
        correction = np.array([[0.0], [1.0], [2.0]])
        times = np.array([0.0, 0.03, 0.12, 0.2, 0.31, 0.4])
        result = kc.expand(correction, times, np.array([0, 2, 3, 5]), False)
        np.testing.assert_allclose(result[:, 0], [0.0, 0.25, 1.0, 2.0, 2.0, 2.0])

    def test_walk_does_not_drag_lifted_boot_down(self):
        times = np.array([0.0, 0.1, 0.2])
        tr = {("Hips", "translation"): np.tile([0.0, 26.0, 0.0], (3, 1))}
        report = self.solve(tr, times, np.arange(3), "WalkingCrouched")
        self.assertEqual(len(tr), 1)
        np.testing.assert_allclose(report["boot_min_px"], [2, 2])

    def test_playback_repair_locks_game_poses_and_respects_step_tracks(self):
        # Both endpoints have a flat, planted shoe. Interpolating the hip
        # height and leg rotations independently sinks it about one pixel.
        finish = 4 + 10 * np.cos(0.68) + 10 * np.cos(0.62)
        for count in (2, 3, 5):
            with self.subTest(count=count):
                times = np.linspace(0.0, 0.12, count, dtype="f")
                u = times / 0.12
                game = np.array([0, count - 1])
                tracks = {
                    ("Hips", "translation"): np.column_stack(
                        [u * 0, 24 + (finish - 24) * u, u * 0]
                    ),
                    ("LeftHand", "translation"): np.tile([15.0, 0.0, 0.0], (count, 1)),
                }
                tracks["LeftHand", "translation"][-1, 0] = 20.0
                for part, angle in zip(
                    ("UpLeg", "Leg", "Foot", "ToeBase"),
                    (-0.68, 1.30, -0.62, 0.0),
                    strict=True,
                ):
                    tracks["Left" + part, "rotation"] = (
                        Rotation.from_euler("x", (u * angle)[:, None])
                        .as_quat()
                        .astype("f")
                    )
                interpolation = {
                    key: "STEP" if key[0] == "LeftHand" else "LINEAR" for key in tracks
                }
                original = {key: value.copy() for key, value in tracks.items()}
                limbs = {"Left": self.limb}
                clock, result = kc.refine(
                    self.a,
                    self.bind,
                    limbs,
                    self.patches,
                    tracks,
                    1.0,
                    interpolation,
                    times,
                    game,
                )
                self.assertEqual(len(clock), 5 if count == 2 else count)
                np.testing.assert_array_equal(
                    clock[np.searchsorted(clock, times)], times
                )
                for key, value in original.items():
                    np.testing.assert_array_equal(tracks[key], value)
                    np.testing.assert_array_equal(result[key][[0, -1]], value[game])
                np.testing.assert_array_equal(
                    result["LeftHand", "translation"][:-1, 0],
                    np.full(len(clock) - 1, 15.0),
                )
                world = kc.world_matrices(self.a, result)
                self.assertGreater(
                    kc.contacts(self.a, world, limbs, 1.0)[:, 0, 0].min(), -0.4
                )

    def test_filter_and_source_safety(self):
        for name in (
            "WaitingCrouched",
            "ExtractingArrowCrouched",
            "TransitionCrouchingDown",
        ):
            self.assertTrue(kc.eligible(name))
        for name in (
            "WaitingUpright",
            "DyingCrouched",
            "TransitionWaitingCrouchedClimbingWallDownCrenel",
        ):
            self.assertFalse(kc.eligible(name))
        with self.assertRaisesRegex(ValueError, "intact"):
            kc.build(Path("source.glb"), Path("source.glb"))


if __name__ == "__main__":
    unittest.main()

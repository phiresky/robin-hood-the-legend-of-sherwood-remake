"""Crossbow rig, arm reach and playback regressions independent of campaign data."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from batches import height, reference_height
from carryfit import subset
from hand_intersections import HandSurfaces, contacts, regions
from repair_cast import tracks_for
from scipy.spatial.transform import Rotation
from stock_playback import grip_gaps, sample_tracks, sampled_distances, world_matrices
from stock_restore import (
    ALERT,
    BANK,
    CARRY,
    GAIT,
    PARTS,
    STOCK,
    aliases,
    clock,
    interpolate,
    reach,
)
from stock_restore_melee import FIGHT, MATCHED, elbow_offset, join_poses
from stock_restore_rig import (
    RELIEF,
    bevel,
    finger_weights,
    sleeve_tracks,
    split,
    stock_shapes,
)


class GripTests(unittest.TestCase):
    def test_finger_weights_keep_the_wrist_and_cover_the_whole_palm(self):
        for side in ("Right", "Left"):
            d = np.linspace(-2, 9, 1024)
            weights = finger_weights(side, d)
            self.assertTrue((weights >= 0).all())
            np.testing.assert_allclose(weights.sum(1), 1)
            self.assertLessEqual(np.count_nonzero(weights, axis=1).max(), 4)
            np.testing.assert_array_equal(weights[0], [1, 0, 0, 0, 0, 0])
            np.testing.assert_array_equal(weights[-1], [0, 0, 0, 0, 0, 1])
            self.assertTrue((np.diff(weights @ np.arange(6)) >= -1e-12).all())

    def test_split_preserves_other_joint_influences(self):
        weights = np.array([[0.75, 0.25, 0.0, 0.0]])
        joints = np.array([[8, 5, 0, 0]])
        split(weights, joints, 8, 20, np.array([[0.5, 0.4, 0.1]]))
        lookup = dict(zip(joints[0], weights[0], strict=True))
        self.assertAlmostEqual(lookup[5], 0.25)
        self.assertAlmostEqual(lookup[8], 0.375)
        self.assertAlmostEqual(lookup[20], 0.3)
        self.assertAlmostEqual(lookup[21], 0.075)

    def test_sleeve_roll_does_not_change_elbow_flexion(self):
        a = SimpleNamespace(names={"LeftArm": 0, "LeftForeArm": 1, "LeftHand": 2})
        bind = np.tile(np.eye(4), (3, 1, 1))
        bind[2, 1, 3] = 1
        poses = np.tile(bind, (3, 1, 1, 1))
        bend = Rotation.from_euler("x", [[-45], [42], [110]], degrees=True)
        twist = Rotation.from_euler("y", [[110], [0], [-88]], degrees=True)
        poses[:, 1, :3, :3] = (bend * twist).as_matrix()
        helpers = list(sleeve_tracks(a, bind, poses, "Left", [7, 8]))
        for (node, q), fraction in zip(helpers, RELIEF, strict=True):
            self.assertIn(node, (7, 8))
            rot = Rotation.from_quat(q)
            np.testing.assert_allclose(
                rot.as_rotvec(), -twist.as_rotvec() * fraction, atol=1e-8
            )
            np.testing.assert_allclose(rot.apply([0, 1, 0]), np.tile([0, 1, 0], (3, 1)))

    def test_bevel_faces_are_outward_and_wound_like_their_normals(self):
        v, n, faces = bevel(0, 0, 0.8, 0.9, 0.20, -7, 7)
        a, b, c = v[faces].transpose(1, 0, 2)
        normals = np.cross(b - a, c - a)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        np.testing.assert_allclose(normals, n[faces[:, 0]], atol=1e-10)
        self.assertTrue(((a * normals).sum(1) > 0).all())

    def test_intermediate_reach_lands_on_stock_without_scaling(self):
        names = ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
        a = SimpleNamespace(names={name: i for i, name in enumerate(names)})
        w = np.tile(np.eye(4), (4, 1, 1))
        w[2, :3, 3] = [1, 0, 0]
        w[3, :3, 3] = [1, 1, 0]
        target = np.array([0.88, 1.15, 0.42])
        hand = Rotation.from_euler("x", 0.34).as_matrix()
        q = np.stack(
            [r for _, r in reach(a, w, "Right", target, hand, np.array([0, 0.15, 0]))]
        )
        arm, fore, wrist = Rotation.from_quat(q).as_matrix()
        elbow = arm @ np.array([1.0, 0.0, 0.0])
        tip = elbow + arm @ fore @ np.array([0.0, 1.0, 0.0])
        np.testing.assert_allclose(tip, target, atol=1e-8)
        np.testing.assert_allclose(arm @ fore @ wrist, hand, atol=1e-8)
        with self.assertRaises(ValueError):
            list(reach(a, w, "Right", target * 4, hand, 0))


class TimingTests(unittest.TestCase):
    def test_load_and_unload_share_the_held_pose(self):
        table = {
            "WaitingAlerted": np.array([3, 5, 8]),
            "ShootingWithBow": np.array([80, 81]),
            "TransitionLoadingBow": np.arange(16),
        }
        data = aliases(table)
        self.assertEqual(data["TransitionLoadingBow"][-1], data["AimingWithBow"][0])
        np.testing.assert_array_equal(
            data["TransitionUnloadBow"], [80, 14, 13, 12, 11, 10, 2, 1, 0]
        )
        self.assertEqual(table["TransitionLoadingBow"][-1], 15)

    def test_shared_hold_preserves_transition_stride_keys(self):
        table = {
            "WaitingUpright": np.array([3, 5, 8]),
            "TransitionWaitingUprightWalkingUpright": np.array([9, 7]),
            "TransitionRunningUprightWalkingUpright": np.array([7, 6, 9]),
            "TransitionRunningUprightWaitingUpright": np.arange(10, 17),
            "TransitionWaitingUprightRunningUpright": np.array([8, 7]),
        }
        data = aliases(table)
        np.testing.assert_array_equal(
            data["TransitionWaitingUprightWalkingUpright"], [3, 7]
        )
        np.testing.assert_array_equal(
            data["TransitionRunningUprightWalkingUpright"], [7, 6, 3]
        )
        np.testing.assert_array_equal(
            data["TransitionWaitingUprightRunningUpright"], [8, 7]
        )
        np.testing.assert_array_equal(
            table["TransitionWaitingUprightWalkingUpright"], [9, 7]
        )
        np.testing.assert_array_equal(data["FallingInHole"], np.arange(10, 15))

    def test_shared_hold_includes_release_event(self):
        table = {
            "WaitingAlerted": np.array([3, 5, 8]),
            "ShootingWithBow": np.array([11, 12]),
        }
        data = aliases(table)
        for suffix in ("", "Up"):
            np.testing.assert_array_equal(
                data["ShootingWithBow" + suffix], [11, 11, 12, 3]
            )
            np.testing.assert_array_equal(data["AimingWithBow" + suffix], [11])
        self.assertEqual(len(table), 2)

    def test_downward_shot_reuses_both_aim_poses(self):
        table = {
            "WaitingAlerted": np.array([3]),
            "ShootingWithBow": np.array([11, 12]),
            "AimingWithBowLeaningOut": np.array([21]),
            "ShootingWithBowLeaningOut": np.array([41, 42, 43, 44]),
            "TransitionLoweringBowLeaningOut": np.array([51, 52, 53]),
        }
        data = aliases(table)
        np.testing.assert_array_equal(
            data["TransitionLoweringBowLeaningOut"], [11, 52, 21]
        )
        np.testing.assert_array_equal(
            data["TransitionRaisingBowLeaningOut"], [21, 52, 11]
        )
        np.testing.assert_array_equal(
            data["ShootingWithBowLeaningOut"], [21, 21, 43, 11]
        )

    def test_combat_poses_keep_distinct_threat_and_recovery_paths(self):
        table = {
            "WaitingAlerted": np.array([3]),
            "WalkingSword": np.array([5]),
            "StrikingLowRightSmalltalk": np.arange(10, 16),
            "TransitionWaitingSwordParryingSword": np.arange(20, 23),
            "ParryingLowSword": np.arange(30, 37),
            "StrikingRoundRightSword": np.arange(40, 50),
            "StrikingRoundLeftSword": np.arange(50, 60),
        }
        data = join_poses(table)
        np.testing.assert_array_equal(
            data["TransitionWaitingSwordMenacing"], [5, 12, 13]
        )
        np.testing.assert_array_equal(
            data["TransitionMenacingWaitingSword"], [13, 15, 5]
        )
        np.testing.assert_array_equal(
            data["TransitionParryingSwordWaitingSword"], [22, 21, 20]
        )
        np.testing.assert_array_equal(data["ParryingLowSword"][[0, -1]], [22, 3])
        for side in ("Left", "Right"):
            np.testing.assert_array_equal(
                data[f"StrikingSemiround{side}Sword"],
                table[f"StrikingRound{side}Sword"],
            )
        self.assertEqual(table["ParryingLowSword"][0], 30)

    def test_support_arm_retains_a_bend_through_a_reversing_swing(self):
        a = SimpleNamespace(names={"LeftArm": 0, "LeftForeArm": 1, "LeftHand": 2})
        w = np.zeros((17, 3, 4, 4))
        w[:, 2, 2, 3] = 1.8
        w[:, 1, 2, 3] = 0.9
        w[:, 1, 0, 3] = np.linspace(-0.4, 0.4, len(w))
        poles = []
        for k in range(len(w)):
            offset = elbow_offset(
                a,
                "StrikingRightSmalltalk",
                "Left",
                w,
                lambda v, k=k: v[k],
                None,
                k,
                0,
                16,
                k / 16,
                1,
            )
            poles.append(w[k, 1, :2, 3] + offset[:2])
        np.testing.assert_allclose(np.linalg.norm(poles, axis=1), 1)
        self.assertLess(np.linalg.norm(np.diff(poles, axis=0), axis=1).max(), 0.2)

    def test_irregular_clock_and_shortest_rotation(self):
        times = np.array([0.0, 0.04, 0.08, 0.10, 0.12])
        a = SimpleNamespace(get=lambda _: times)
        c = SimpleNamespace(
            name="sample",
            samplers=[SimpleNamespace(input=0)],
            extras={"frames": [[1], [0]]},
        )
        t, idx = clock(a, c)
        np.testing.assert_array_equal(idx, [0, 2, 4])
        q = Rotation.from_euler("y", [[0], [10], [20]], degrees=True).as_quat()
        q[1] *= -1
        motion = Rotation.from_quat(interpolate(q, "rotation", t, idx))
        np.testing.assert_allclose(np.degrees(motion.magnitude()), [0, 5, 10, 15, 20])
        times[2] = 0.07
        with self.assertRaises(ValueError):
            clock(a, c)


@unittest.skipUnless(
    os.environ.get("STOCK_RESTORE_INPUT") and os.environ.get("STOCK_RESTORE_OUTPUT"),
    "Set STOCK_RESTORE_INPUT and STOCK_RESTORE_OUTPUT for a playback bank check",
)
class PlaybackTests(unittest.TestCase):
    """Check exported GLB data, including the samples between stored poses."""

    @classmethod
    def setUpClass(cls):
        cls.before, cls.old = subset(Path(os.environ["STOCK_RESTORE_INPUT"]), ())
        cls.after, cls.new = subset(Path(os.environ["STOCK_RESTORE_OUTPUT"]), ("",))
        cls.px = height(BANK) / reference_height(
            cls.after.a.asset.extras, np.ptp(cls.after.v[:, 1])
        )

    def test_bind_mesh_and_texture(self):
        a, b = self.before, self.after
        for key in ("v", "faces", "uv"):
            np.testing.assert_array_equal(getattr(a, key), getattr(b, key))
        self.assertEqual(a.pic.tobytes(), b.pic.tobytes())
        np.testing.assert_allclose(
            a.skin(a.transforms()), b.skin(b.transforms()), atol=1e-6
        )
        np.testing.assert_allclose(b.w.sum(1), 1, atol=2e-6)
        self.assertTrue((b.w >= 0).all())
        self.assertTrue((b.j < len(b.ids)).all())

    def test_sleeves_clear_the_wood_and_the_moving_strings(self):
        """Check skinned vertices between keys, not only the grip markers."""
        a = self.after
        # A dense skin matrix lets a small batch of samples share one BLAS call.
        h = np.zeros((len(a.v), len(a.ids), 4), dtype=np.float32)
        i, k = np.where(a.w > 0)
        h[i, a.j[i, k]] = a.coords[i] * a.w[i, k, None]
        h = h.reshape(len(a.v), -1)
        use, hands = regions(a)
        left = np.zeros(len(a.v), dtype=bool)
        left[use[hands[0]]] = True
        pr = a.a.meshes[a.nodes[a.names[STOCK]].mesh].primitives[0]
        weapon = a.get(pr.attributes.POSITION) * self.px
        triangles = weapon[a.get(pr.indices).reshape(-1, 3)]
        bow = triangles[triangles[:, :, 2].min(1) > 8]
        for c in a.a.animations:
            if c.name not in (
                *CARRY,
                *GAIT,
                *ALERT,
                *FIGHT,
                *MATCHED,
                "FallingInHole",
                "AimingWithBow",
                "ShootingWithBow",
                "TransitionUnloadBow",
                "TransitionRaisingBowLeaningOut",
            ):
                continue
            with self.subTest(clip=c.name):
                samples = sample_tracks(a, c, tracks_for(a, c), 4)
                w = world_matrices(a, samples)
                _, idx = clock(a, c)
                stock = np.linalg.inv(w[:, a.names[STOCK]])
                local = stock[:, None] @ w[:, a.ids] @ a.inv
                cords = stock[:, None] @ w[:, [a.names[s] for s in PARTS[1:]]]
                for start in range(0, len(w), 12):
                    poses = local[start : start + 12, :, :3, :] * self.px
                    batch = poses.transpose(1, 3, 0, 2).reshape(h.shape[1], -1)
                    vertices = (h @ batch.astype(np.float32)).reshape(len(a.v), -1, 3)
                    for j, v in enumerate(vertices.transpose(1, 0, 2)):
                        key = (c.name, (start + j) / 4)
                        # The broad bow limbs and stirrup can clip a boot
                        # even when all hands and sleeves clear the rail.
                        near = (
                            (abs(v[:, 0]) < 16)
                            & (abs(v[:, 1]) < 2)
                            & (v[:, 2] > 7.5)
                            & (v[:, 2] < 20.2)
                        )
                        if near.any():
                            faces = a.faces[near[a.faces].any(1)]
                            self.assertEqual(contacts(v[faces], bow), 0, key)
                        # The shaft and its two rails fit in this narrow box.
                        x, y, z = v[(abs(v[:, 0]) < 1.1) & (abs(v[:, 1]) < 1.5)].T
                        for u, t, rx, ry, cut, lo, hi in stock_shapes():
                            dx, dy = abs(x - u) - rx, abs(y - t) - ry
                            gap = np.maximum.reduce(
                                (dx, dy, (dx + dy + cut) / np.sqrt(2), lo - z, z - hi)
                            )
                            self.assertGreater(gap.min(initial=1.0), -0.045, key)
                        mask = (abs(v[:, 1]) < 2.1) & (v[:, 2] > -6) & (v[:, 2] < 10)
                        nearby = v[mask]
                        for side, cord in enumerate(cords[start + j]):
                            origin, delta = cord[:3, 3] * self.px, cord[:3, 1] * self.px
                            q = nearby - origin
                            f = np.clip((q @ delta) / (delta @ delta), 0, 1)
                            radial = np.linalg.norm(q - f[:, None] * delta, axis=1)
                            self.assertGreater(
                                radial.min(initial=1.0) - 0.0055 * self.px, -0.045, key
                            )
                            if (
                                c.name == "TransitionLoadingBow"
                                and side == 0
                                and idx[4] <= key[1] <= idx[9]
                            ):
                                # During the draw it is the moving string,
                                # not the rail, which supports the fingers.
                                grip = radial[left[mask]].min(initial=1.0)
                                self.assertLess(grip - 0.0055 * self.px, 0.10, key)

    def test_native_keys_and_grips(self):
        a, b = self.before, self.after
        hands = HandSurfaces(b)
        for old, c in zip(self.old["animations"], b.a.animations, strict=True):
            with self.subTest(clip=c.name):
                self.assertEqual(c.name, old["name"])
                self.assertEqual(c.extras, old["extras"])
                if c.name in (*FIGHT, *MATCHED):
                    # Check all generated keys. Grip markers can hug the
                    # wood even while a forearm or a sleeve flips halfway.
                    motion = tracks_for(b, c)
                    for side in ("Left", "Right"):
                        fore, hand = (
                            b.names[side + part] for part in ("ForeArm", "Hand")
                        )
                        bind = b.transforms()
                        neutral = Rotation.from_matrix(
                            np.linalg.solve(bind[fore, :3, :3], bind[hand, :3, :3])
                        )
                        wrist = Rotation.from_quat(motion[side + "Hand", "rotation"])
                        angle = np.degrees((neutral.inv() * wrist).magnitude())
                        self.assertLess(angle.max(), 75, (c.name, side))
                        for part in ("Arm", "ForeArm", "Hand", "Sleeve1", "Sleeve2"):
                            q = Rotation.from_quat(motion[side + part, "rotation"])
                            turns = np.degrees((q[1:] * q[:-1].inv()).magnitude())
                            self.assertLess(turns.max(), 35, (c.name, side, part))
                t, idx = clock(b, c)
                raw = a.get(old["samplers"][0]["input"]).ravel()
                np.testing.assert_array_equal(t[np.searchsorted(t, raw)], raw)
                data = sample_tracks(b, c, tracks_for(b, c), 8)
                world = world_matrices(b, data)
                intersection = next(hands.intersections(world, self.px), None)
                self.assertIsNone(intersection, (c.name, intersection))
                if (STOCK, "rotation") not in data:
                    continue
                basis = Rotation.from_quat(data[STOCK, "rotation"]).as_matrix()
                if c.name in ("AimingWithBowLeaningOut", "ShootingWithBowLeaningOut"):
                    self.assertLess(basis[0, 1, 2], -0.24)
                if c.name == "TransitionLoweringBowLeaningOut":
                    self.assertTrue((np.diff(basis[idx[:-1] * 8, 1, 2]) < -0.08).all())
                distance = sampled_distances(b, world, data, basis, self.px)
                for k, side, d in grip_gaps(distance, idx * 8):
                    self.assertLessEqual(d, 2.0, (c.name, k, side))
                if c.name in (
                    *CARRY,
                    *GAIT,
                    *ALERT,
                    *FIGHT,
                    *MATCHED,
                    "FallingInHole",
                    "TransitionUnloadBow",
                    "TransitionRaisingBowLeaningOut",
                    "ShootingWithBow",
                    "ShootingWithBowUp",
                    "AimingWithBow",
                    "AimingWithBowUp",
                ):
                    if c.name == "TransitionLoadingBow":
                        self.assertLess(distance[:, 0].max(), 1.0)
                        self.assertLess(distance[: idx[2] * 8 + 1, 1].max(), 1.0)
                        self.assertLess(distance[idx[11] * 8 :, 1].max(), 1.0)
                    else:
                        self.assertLess(distance.max(), 1.0)
                    strings = world[:, [b.names[p] for p in PARTS[1:]]]
                    ends = strings[:, :, :3, 3] + strings[:, :, :3, 1]
                    drift = np.linalg.norm(ends[:, 0] - ends[:, 1], axis=1) * self.px
                    self.assertLess(drift.max(), 0.06)
                    if c.name in ("TransitionLoadingBow", "TransitionUnloadBow"):
                        alive = data["Crossbow bolt", "scale"].any(1)
                        shaft = data["Crossbow bolt", "translation"]
                        gap = np.linalg.norm(shaft[alive] - ends[alive, 0], axis=1)
                        self.assertLess(gap.max() * self.px, 0.06)
                if c.name.startswith("ShootingWithBow"):
                    # Remain seated through the held key, fly clear during
                    # the event, and disappear at the first discharged key.
                    start, end = idx[[1, 2]] * 8
                    alive = data["Crossbow bolt", "scale"].any(1)
                    self.assertTrue(alive[:end].all())
                    self.assertFalse(alive[end:].any())
                    bolt = data["Crossbow bolt", "translation"][start : end + 1]
                    travel = (bolt - bolt[0]) @ basis[start, :, 2]
                    self.assertTrue((np.diff(travel) > 0).all())
                    self.assertAlmostEqual(travel[-1], 0.95, places=4)


if __name__ == "__main__":
    unittest.main()

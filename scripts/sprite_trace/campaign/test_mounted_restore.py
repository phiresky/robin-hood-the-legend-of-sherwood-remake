"""Exercise mounted reconstruction with and without local GLB banks.

Set MOUNTED_REFERENCE to a directory of native source banks and MOUNTED_RESULT
to the corresponding rebuilt directory to additionally check every native key.
"""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import exp, norm, transpose, unit
from leg_posture import leg_tracks
from mounted_restore import restore
from mounted_restore_mount import rear_targets
from mounted_restore_playback import DISCS, POMMEL, points, release, transfer
from mounted_restore_pose import evidence, segment_frame, table
from mounted_restore_tack import CHAIN, SHAFT, Tack, oval_link, sweep
from mounted_restore_weapon import chain_frames, joint_jacobian, palm
from stock_playback import world_matrices


class MountedLandmarks(unittest.TestCase):
    def test_all_actions_reference_the_intended_frames(self):
        data = table()
        actions = data["actions"]
        rows = [(name, k) for name, ids in actions.items() for k in range(len(ids))]
        self.assertEqual((len(actions), len(rows)), (87, 624))
        used = {i for ids in actions.values() for i in ids}
        self.assertEqual(used, set(range(len(data["targets"]))))
        targets = evidence(rows)
        self.assertEqual(set(targets.sides), {"Left", "Right", "released"})
        for values in targets[1:]:
            self.assertTrue(np.all(np.isfinite(values)))
        # Forehooves outside the gait volume have an independent high-kick curve.
        rears, _ = rear_targets(rows)
        missing = np.flatnonzero((targets.hooves[:, :2] == 0).all(axis=(1, 2)))
        np.testing.assert_array_equal(missing, rears)
        np.testing.assert_array_equal(targets.hooves[rears, 2:, 1], 0)
        self.assertTrue((targets.hooves[:, :, 1] >= 0).all())
        self.assertEqual(
            actions["WalkingSword"][::-1], actions["WalkingBackwardsSword"]
        )

    def test_dismount_releases_reins_and_flail_separately(self):
        for name in ("DyingUpright", "DyingSword"):
            rows = [(name, k) for k in range(17)]
            hands = evidence(rows).sides
            reins = release(name, np.arange(17))
            self.assertTrue(np.all(np.diff(reins) >= 0))
            np.testing.assert_array_equal(reins[:8], 0)
            np.testing.assert_array_equal(reins[11:], 1)
            np.testing.assert_array_equal(hands == "released", np.arange(17) >= 12)
            np.testing.assert_array_equal(release("BeingDead", np.arange(8)), 1)

    def test_source_is_never_an_output(self):
        name = Path("Knight03.glb")
        with self.assertRaises(ValueError):
            restore(name, name)
        with self.assertRaises(ValueError):
            restore(Path("Unrelated.glb"), name)
        with self.assertRaises(ValueError):
            restore(name, Path("other.glb"), steps=0)


class MountedMotion(unittest.TestCase):
    def test_forelimb_frame_stays_rigid_through_rear(self):
        angle = np.linspace(0, np.pi, 17)
        directions = np.column_stack(
            [np.zeros_like(angle), -np.cos(angle), np.sin(angle)]
        )
        frame = segment_frame(directions, [1.0, 0.0, 0.0])
        np.testing.assert_allclose(frame[:, :, 1], -directions, atol=1e-8)
        np.testing.assert_allclose(np.linalg.det(frame), 1.0)
        self.assertLess(np.abs(np.diff(frame, axis=0)).max(), 0.21)

    def test_handle_transfer_touches_both_palms(self):
        t = np.linspace(0, 1, 17)[:, None]
        left = np.tile([0.06, 1.13, 0.16], (len(t), 1))
        right = np.tile([-0.08, 1.08, 0.11], (len(t), 1))
        rotation = np.broadcast_to(np.eye(3), (len(t), 3, 3))
        center, shaft = transfer(left, right, rotation, t)
        np.testing.assert_allclose(center[0], right[0])
        np.testing.assert_allclose(center[-1], left[-1])
        np.testing.assert_allclose(np.linalg.det(shaft), 1.0)
        for hand, selected in ((left, t[:, 0] >= 0.5), (right, t[:, 0] <= 0.5)):
            relative = hand[selected] - center[selected]
            axis = shaft[selected, :, 2]
            distance = (axis * relative).sum(1, keepdims=True)
            np.testing.assert_allclose(relative, distance * axis, atol=1e-8)
            self.assertLessEqual(distance.max(), SHAFT)
            self.assertGreaterEqual(distance.min(), -1e-8)

    def test_chain_transport_restarts_at_action_boundaries(self):
        arc = unit(np.array([[0.08, 0, -1.0], [0, 0, -1.0], [-0.08, 0, -1.0]]))
        rows = [("Swing", k) for k in range(len(arc))]
        alone = chain_frames(rows, arc)
        both = chain_frames([*rows, *rows], np.vstack([arc, arc]))
        np.testing.assert_allclose(both[3:], alone, atol=1e-7)
        np.testing.assert_allclose(alone[:, :, 2], arc, atol=1e-7)
        # No half-turn around the chain at the antipode.
        relative = transpose(alone[:-1]) @ alone[1:]
        self.assertLess(Rotation.from_matrix(relative).magnitude().max(), 0.1)

    def test_arm_jacobian_uses_local_axes(self):
        rng = np.random.default_rng(82)
        pose = exp(rng.normal(size=(1, 4, 3)))
        origins = rng.normal(size=(1, 4, 3))
        point = rng.normal(size=(1, 3))
        jacobian = joint_jacobian(pose, origins, point, 3)
        epsilon = 1e-6
        for i in range(9):
            segment, axis = divmod(i, 3)
            center = origins[:, segment]
            rotation = exp(epsilon * pose[:, segment, :, axis])
            offset = (rotation @ (point - center)[..., None])[..., 0]
            slope = (center + offset - point) / epsilon
            np.testing.assert_allclose(jacobian[:, :, i], slope, atol=3e-6)
        np.testing.assert_array_equal(jacobian[:, :, 9:], 0)

    def test_stirrup_and_link_triangle_winding_matches_normals(self):
        arc = np.linspace(0, np.pi, 17)
        path = np.column_stack([np.cos(arc), np.sin(arc), np.zeros_like(arc)])
        phase = np.arange(12) * np.pi / 6.0
        ring = path[:, None] * np.cos(phase)[:, None]
        ring[:, :, 2] = np.sin(phase)
        bracket = sweep(path[:, None] + 0.1 * ring, ring)
        for v, n, f in (bracket, oval_link(np.pi / 2)):
            i, j, k = v[f].transpose(1, 0, 2)
            dot = (np.cross(j - i, k - i) * n[f].mean(axis=1)).sum(axis=1)
            self.assertTrue((dot > 0).all())

    def test_ribbon_reins_are_weighted_to_their_own_joints(self):
        for side in (-1, 1):
            tack = Tack({f"Rein{side}_0": 7})
            tack.strap(side)
            _, _, _, indices, weights, _ = tack.blocks[0]
            np.testing.assert_allclose(weights.sum(1), 1)
            self.assertEqual(set(indices[weights > 0]), set(range(7, 13)))
            self.assertEqual(indices[0, 0], 7)
            self.assertEqual(indices[-1, 0], 12)


@unittest.skipUnless(
    os.environ.get("MOUNTED_REFERENCE") and os.environ.get("MOUNTED_RESULT"),
    "Set MOUNTED_REFERENCE and MOUNTED_RESULT to compare real mounted banks",
)
class MountedBanks(unittest.TestCase):
    def test_all_native_keys(self):
        for name in ("Knight01", "Knight02", "Knight03"):
            with self.subTest(name=name):
                self.check_bank(name)

    def check_bank(self, name):
        source, before = subset(
            Path(os.environ["MOUNTED_REFERENCE"]) / f"{name}.glb", ()
        )
        actor, after = subset(Path(os.environ["MOUNTED_RESULT"]) / f"{name}.glb", ())
        self.assertEqual(source.names, actor.names)
        one = source.a.meshes[0].primitives[0]
        body, _, _ = actor.a.meshes[0].primitives
        for key in ("POSITION", "NORMAL", "TEXCOORD_0"):
            original = source.get(getattr(one.attributes, key))
            result = actor.get(getattr(body.attributes, key))
            np.testing.assert_array_equal(original[: len(result)], result)
        for old, new in zip(source.a.images, actor.a.images, strict=True):
            self.assertEqual(
                bytes(source.view(old.bufferView)), bytes(actor.view(new.bufferView))
            )
        source_height = reference_height(
            source.a.asset.extras, np.ptp(source.skin(source.transforms())[:, 1])
        )
        self.assertAlmostEqual(
            source_height, actor.a.asset.extras["spriteReferenceHeight"]
        )
        px = height(name) / source_height
        rows, poses, releases = [], [], []
        for src, dst in zip(before["animations"], after["animations"], strict=True):
            self.assertEqual((src["name"], src["extras"]), (dst["name"], dst["extras"]))
            old = source.get(src["samplers"][0]["input"]).ravel()
            times = actor.get(dst["samplers"][0]["input"]).ravel()
            idx = game_keys(dst["extras"], times)
            np.testing.assert_array_equal(old, times[idx])
            clip = leg_tracks(actor, dst)
            tracks = {key: values[idx[:-1]] for key, values in clip.items()}
            poses.append(world_matrices(actor, tracks))
            if src["name"] == "WaitingUpright":
                default = world_matrices(actor, {("", ""): np.zeros(1)})
                np.testing.assert_allclose(default[0], poses[-1][0], atol=1e-6)
            n = len(idx) - 1
            rows.extend((src["name"], k) for k in range(n))
            releases.append(release(src["name"], np.arange(n)))
        self.assertEqual(len(rows), 624)
        world = np.concatenate(poses)
        self.assertTrue(np.all(np.isfinite(world)))
        goals = evidence(rows)

        def at(node, offset=(0.0, 0.0, 0.0)):
            return world[:, actor.names[node], :3] @ [*offset, 1.0]

        left = at("LeftHand", palm("Left"))
        right = at("RightHand", palm("Right"))
        grip = np.where((goals.sides == "Left")[:, None], left, right)
        held = goals.sides != "released"
        np.testing.assert_allclose(at("Handle")[held], grip[held], atol=1e-6)
        np.testing.assert_allclose(at("Chain"), at("Handle", (0, 0, SHAFT)), atol=1e-6)
        ball = at("Chain", (0, 0, CHAIN)) * px
        error = norm(ball[held] - goals.flail[held, 0])
        self.assertLess(float(np.median(error)), 0.5)
        self.assertLess(float(error.max()), 8.5)
        contacts = points(actor, world, [*DISCS, POMMEL])
        other = left + right - grip
        endpoint = other + np.concatenate(releases)[:, None] * (contacts[:, 2] - other)
        for i, side in enumerate((-1, 1)):
            np.testing.assert_allclose(at(f"Rein{side}_0"), contacts[:, i], atol=1e-6)
            np.testing.assert_allclose(at(f"Rein{side}_5"), endpoint, atol=1e-6)


if __name__ == "__main__":
    unittest.main()

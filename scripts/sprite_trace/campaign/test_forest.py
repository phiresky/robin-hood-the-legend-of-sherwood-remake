"""Ground and equipment constraints for forest Robin."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

import forest_carry
import forest_equip
import forest_pull
from forest_archery import FLIGHT, HIGH, LEVEL, LOWER, RAISE, SHOT, release, source
from forest_balance import anchor_idle, balance
from forest_contacts import forward_motion, loading_state, withdrawal
from forest_finish import reshape
from forest_load import LOAD, ORDER, UNLOAD, verify
from forest_playback import run, separation
from forest_recovery import blend, limit
from forest_sling import DEPTH, HALF, STRINGS, follow, surface
from forest_staff import PALMS, contacts, offsets
from halberd_hands import weights
from halberd_playback import scale_bank, weapon
from pixel_guard import _contact, forest_bow_grip
from sling_clearance import intersects
from town_color import fit_texture


class ForestArchery(unittest.TestCase):
    def test_bow_return_reverses_the_middle_eight_poses(self):
        order = forest_equip.ORDER[forest_equip.STOW]
        t = {"pose": np.arange(433)}
        dense = forest_equip.segment(t, order, 1)["pose"]
        native = forest_equip.segment(t, order, 48)["pose"]
        np.testing.assert_array_equal(
            native, [384, 336, 288, 240, 192, 144, 96, 48, 48]
        )
        np.testing.assert_array_equal(dense[::48], native)
        np.testing.assert_array_equal(dense[:337], np.arange(384, 47, -1))
        self.assertTrue(np.all(dense[337:] == 48))

    def test_bow_curves_preserve_native_keys_and_normalize(self):
        points = [
            [0, 0, 0, 0, 1],
            [24, 0, 0.7, 0, 0.7],
            [48, 0, 1, 0, 0],
            [96, 0, 0.7, 0, -0.7],
        ]
        q = forest_equip.curve(points, np.linspace(0, 1, 49) ** 2 * 48, True)
        np.testing.assert_allclose(np.linalg.norm(q, axis=1), 1)
        np.testing.assert_allclose(q[48], [0, 1, 0, 0], atol=1e-8)
        with self.assertRaises(ValueError):
            forest_equip.curve(points[:2] + points[3:], np.arange(49), True)

    def test_slide_grip_checks_the_limb_and_release(self):
        bow = np.tile(np.eye(4), (10, 1, 1))
        bow[:, 1, 3] = 2
        closed = np.arange(10) >= 2
        hand = np.tile([0.0, 68.0, 0.0], (10, 1))
        for i, t in enumerate((0.77, 0.68, 0.38, 0.16), 2):
            hand[i] += [0.0, 21.42 * t, -8.19 * t * t]
        held, gap = forest_bow_grip("TransitionEquipBow", bow, hand, closed, 34)
        np.testing.assert_array_equal(held, closed)
        np.testing.assert_allclose(gap, 0, atol=1e-8)
        hand[3, 0] += 7
        rev = slice(8, 0, -1)
        held, gap = forest_bow_grip(
            "TransitionUnequipBow", bow[rev], hand[rev], closed[rev], 34
        )
        self.assertAlmostEqual(gap[5], 7)
        self.assertFalse(held[-1])

    def test_loading_visibility_and_nock(self):
        for k in range(7):
            self.assertEqual(loading_state(LOAD, k * 48, 48), (k >= 2, k >= 4))
        for k in range(5):
            self.assertEqual(loading_state(UNLOAD, k * 48, 48), (k < 3, k == 0))
        self.assertEqual(loading_state(UNLOAD, 143, 48), (True, False))
        self.assertEqual(loading_state(LOAD, 191, 48), (True, False))

    def test_unload_skips_intermediate_nock_pose(self):
        self.assertEqual(ORDER[UNLOAD], (5, 3, 2, 1, 0))
        from unittest.mock import patch

        clips = {
            n: SimpleNamespace(extras={"actionId": n, "frames": list(order)})
            for n, order in {**ORDER, LEVEL: (6,), SHOT: (7, 8, 9, 0)}.items()
        }
        with patch(
            "forest_load.embedded_frames",
            side_effect=lambda path, bank, name: clips[name].extras["frames"],
        ), patch("forest_load.signature", side_effect=lambda frames, k: frames[k]):
            verify("RobinHood", clips)
            clips[UNLOAD].extras["frames"][1] = 4
            with self.assertRaisesRegex(ValueError, "key 1"):
                verify("RobinHood", clips)

    def test_raise_lower_and_release_share_the_draw(self):
        self.assertEqual(source(SHOT, 0), (LEVEL, 0))
        self.assertEqual(source(SHOT + "Up", 0), (HIGH, 0))
        for k in range(3):
            self.assertEqual(source(RAISE, k), source(LOWER, 2 - k))
        self.assertEqual(source(SHOT + "Up", 1), (SHOT + "Up", 1))

    def test_release_moves_hidden_endpoint_forward(self):
        rot = Rotation.from_euler("x", [[90.0], [0.0], [0.0]], degrees=True).as_quat()
        pos = np.array([[1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
        tr = {
            ("ExtractionArrow", "translation"): pos,
            ("ExtractionArrow", "rotation"): rot,
        }
        release(tr, 2.0)
        np.testing.assert_allclose(pos[1], [1.0, 2.0, 3.0 + FLIGHT / 2])
        np.testing.assert_array_equal(pos[1], pos[2])
        np.testing.assert_array_equal(rot[0], rot[1])

    def test_reject_backtracking_before_hiding(self):
        axis = np.array([0.0, 0.0, 1.0])
        shown = np.array([True, True, True, False])
        forward_motion(np.outer([0, 5, 10, 0], axis), axis, shown)
        with self.assertRaisesRegex(ValueError, "reversed"):
            forward_motion(np.outer([0, 5, 4, 0], axis), axis, shown)


class ForestSling(unittest.TestCase):
    def test_intersection_with_both_endpoints_outside(self):
        blade = np.array([[-1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
        body = np.array([[0.0, 0.3, -1.0], [0.0, 0.3, 1.0], [0.0, 2.0, 0.0]])
        faces = np.array([[0, 1, 2]])
        self.assertTrue(intersects(blade, faces, np.eye(3), body, faces))
        self.assertFalse(intersects(blade, faces, np.eye(3), body + 3, faces))

    def test_follow_joins_string_and_preserves_native_endpoints(self):
        tracks = {}
        for node in ("Bow", "Top string", "Bottom string"):
            tracks[node, "rotation"] = Rotation.identity(3).as_quat()
            tracks[node, "translation"] = np.zeros((3, 3))
            tracks[node, "scale"] = np.ones((3, 3))
        tracks["Bow", "rotation"][1] = Rotation.from_euler("x", 0.3).as_quat()
        original = {key: v.copy() for key, v in tracks.items()}
        follow(tracks, "StrafingRightSword", 2, 1.0)
        for key in tracks:
            np.testing.assert_array_equal(tracks[key][::2], original[key][::2])
        bow = Rotation.from_quat(tracks["Bow", "rotation"][1])
        for sign, node in STRINGS:
            tip = tracks[node, "translation"][1]
            np.testing.assert_allclose(
                tip,
                tracks["Bow", "translation"][1] + bow.apply([0, sign * HALF, -DEPTH]),
            )
            delta = Rotation.from_quat(tracks[node, "rotation"][1]).apply(
                [0, 63 * tracks[node, "scale"][1, 1], 0]
            )
            np.testing.assert_allclose(tip + delta, [0, 63, 0], atol=1.0e-10)

    def test_sample_across_long_quiver_faces(self):
        vertices = np.array([[0.0, 0.0, 0.0], [8.0, 0.0, 0.0], [0.0, 2.0, 0.0]])
        samples = surface(vertices, np.array([[0, 1, 2]]))
        self.assertLess(np.linalg.norm(samples - [4, 0.5, 0], axis=1).min(), 0.4)


class ForestFinish(unittest.TestCase):
    def test_quiver_principal_axis_and_normals(self):
        points = np.array(
            [[0.0, 0.0, -8.0], [0.0, 0.0, 8.0], [-1.0, 0.0, 0.0], [1.0, 0.0, 0.0]]
        )
        normals = np.tile([1.0, 0.0, 1.0], (4, 1))
        v, n = reshape(points, normals, 2.0)
        np.testing.assert_allclose(v.mean(0), [0.15, -0.45, 0.375])
        np.testing.assert_allclose(np.ptp(v, axis=0), [0.94, 0.0, 14.56])
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1.0)
        np.testing.assert_allclose(n @ [0.47, 0.0, -0.91], 0.0, atol=1e-8)

    def test_keep_reserved_actions_out_of_texture_fit(self):
        with self.assertRaisesRegex(ValueError, "held-out"):
            fit_texture(None, None, None, None, ["ParryingSword"], 4)


class ForestRecovery(unittest.TestCase):
    def test_partial_turn_follows_short_arc(self):
        key = ("LeftArm", "rotation")
        original = {key: Rotation.from_euler("x", [[175]], degrees=True).as_quat()}
        trial = {key: Rotation.from_euler("x", [[-175]], degrees=True).as_quat()}
        blend(trial, original, 0.5)
        self.assertAlmostEqual(abs(trial[key][0, 0]), 1.0)

    def test_reduce_abrupt_turn_without_changing_equipment(self):
        arm, staff = ("LeftArm", "rotation"), ("Staff", "rotation")
        q = Rotation.from_euler("y", [[0], [178], [178]], degrees=True).as_quat()
        trial = {arm: q.copy(), staff: q.copy()}
        original = {arm: Rotation.identity(3).as_quat()}
        limit(trial, original)
        np.testing.assert_array_equal(trial[staff], q)
        self.assertLess(np.degrees(Rotation.from_quat(trial[arm][1]).magnitude()), 147)


class ForestPlayback(unittest.TestCase):
    def test_staff_and_existing_weapon_profiles(self):
        for node in ("Staff", "Sword", "Pole"):
            self.assertEqual(weapon(SimpleNamespace(names={node: 0})), node)
        self.assertEqual(scale_bank(Path("RobinHood.glb")), "RobinHood")
        self.assertEqual(scale_bank(Path("Guard B.glb")), "Guard B00")

    def test_signed_glove_gap(self):
        h = SimpleNamespace(
            nodes=[0],
            inv=np.eye(4)[None],
            weights=np.array([[3, 0, 0, 1], [5, 0, 0, 1], [1, 0, 0, 1], [2, 0, 0, 1]]),
            vertices=([0, 1], [2, 3]),
        )
        dirs = np.array([[1.0, -1.0], [0, 0], [0, 0]])
        np.testing.assert_array_equal(separation(np.eye(4)[None], h, 2, dirs), [2, -8])

    def test_cannot_overwrite_native_with_playback(self):
        with self.assertRaises(ValueError):
            run(
                Path("RobinHood.glb"),
                Path("out.glb"),
                Path("out.glb"),
                Path("base.glb"),
            )


class ForestStaff(unittest.TestCase):
    def test_strike_spacing_and_midpoint(self):
        right = np.array([-15.0, 3.0, 20.0])
        left = np.array([5.0, -8.0, -18.0])
        r, l = offsets(right, left)
        np.testing.assert_allclose(r + l, right + left)
        np.testing.assert_allclose(r - l, [6.8, 11.0, 22.0])

    def test_jump_and_transfer(self):
        for side in ("Right", "Left"):
            held = contacts("TransitionWaitingSwordJumpingLongSword", side, 4)
            self.assertTrue(np.all(held == (side == "Right")))
        np.testing.assert_array_equal(
            contacts("TransitionLoweringSword", "Left", 5), [1, 0, 1, 1, 0]
        )
        np.testing.assert_array_equal(
            contacts("TransitionRaisingSword", "Right", 7), [0, 1, 1, 1, 1, 1, 1]
        )

    def test_glove_weights_are_a_partition(self):
        points = np.zeros((101, 3))
        points[:, 1] = np.linspace(-7, 0, len(points))
        for side, sign in (("Right", 1), ("Left", -1)):
            w = weights(points, sign, PALMS[side].bends)
            self.assertGreaterEqual(w.min(), 0)
            np.testing.assert_allclose(w.sum(1), 1)
            np.testing.assert_array_equal(w[[0, -1]], [[0, 0, 0, 1], [1, 0, 0, 0]])


class ForestBalance(unittest.TestCase):
    def test_idle_contacts_and_loop_boundary(self):
        names = ["Hips", "LeftUpLeg", "RightLeg", "RightFoot", "RightToeBase", "Head"]
        orig = {(name, "rotation"): np.arange(24).reshape(6, 4) for name in names}
        tr = {key: value + 100 for key, value in orig.items()}
        anchor_idle(tr, orig)
        for key, original in orig.items():
            expected = original.copy()
            if key[0] == "Head":
                expected[1:4] += 100
            np.testing.assert_array_equal(tr[key], expected)

    def test_preserve_source_and_reject_other_rig(self):
        src = Path("RobinHood.glb")
        with self.assertRaises(ValueError):
            balance(src, src)
        with self.assertRaises(ValueError):
            balance(Path("RobinTown.glb"), src)


class StowedStaff(unittest.TestCase):
    def test_shared_poses(self):
        for name, order in forest_equip.ORDER.items():
            for i, k in enumerate(order):
                self.assertEqual(
                    forest_carry.source(name, i),
                    forest_carry.source(forest_equip.EQUIP, k),
                )
        for name, order in ORDER.items():
            for i, k in enumerate(order):
                self.assertEqual(
                    forest_carry.source(name, i), forest_carry.source(LOAD, k)
                )
        self.assertEqual(
            forest_carry.source(LOAD, 0), forest_carry.source(forest_equip.EQUIP, 9)
        )
        self.assertEqual(forest_carry.source(LOAD, 6), forest_carry.source(SHOT, 0))

    def test_staff_curves(self):
        data = json.loads(Path(forest_carry.__file__).with_suffix(".json").read_text())
        paths = {}
        for name, n in [
            (SHOT, 4),
            (SHOT + "Up", 4),
            (RAISE, 3),
            (LOWER, 3),
            (LOAD, 7),
            (UNLOAD, 5),
            (forest_equip.EQUIP, 10),
        ]:
            tr = {
                ("Staff", k): np.zeros((n * 48 + 1, size))
                for k, size in [("rotation", 4), ("translation", 3)]
            }
            forest_carry.staff_curve(data, name, tr)
            np.testing.assert_allclose(
                np.linalg.norm(tr["Staff", "rotation"], axis=1), 1
            )
            for values in tr.values():
                np.testing.assert_array_equal(np.diff(values[-49:], axis=0), 0)
            paths[name] = np.column_stack(list(tr.values()))[:-48]
        np.testing.assert_allclose(paths[LOWER], paths[RAISE][::-1])
        np.testing.assert_allclose(
            paths[LOAD][0], paths[forest_equip.EQUIP][-1], atol=1e-5
        )


class ForestWithdrawal(unittest.TestCase):
    def test_arrow_scale_and_slide(self):
        names = {"ExtractionArrow": 0, "RightGrasp": 1}
        m = np.stack([np.eye(4)] * 2)
        for k, pos in ((5, 0.24), (7, 0.24), (7.5, 0.14), (8, 0.04)):
            m[0, 1, 3] = pos
            self.assertAlmostEqual(withdrawal(m, names, 34, k), 0)
        self.assertGreater(withdrawal(m, names, 34, 5), 6)
        with self.assertRaises(ValueError):
            withdrawal(m, names, 34, 9)
        m[0, :3, :3] *= 0.5
        with self.assertRaises(ValueError):
            withdrawal(m, names, 34, 8.5)
        m[0, :3, :3] = 0
        self.assertEqual(withdrawal(m, names, 34, 9), 0)

    def test_recoil_staff_must_be_stowed(self):
        live = np.ones(10, bool)
        packed = live.copy()
        tips = np.zeros((10, 2, 3))
        old = (live, np.ones((10, 2)), live, tips)
        new = (live, np.full((10, 2), 8.0), packed, tips)

        def failure(name):
            return _contact("RobinHood", "Staff", old, new, [], [], [], action=name)

        self.assertIsNone(failure(forest_pull.ACTION))
        self.assertIsNotNone(failure("WalkingSword"))
        packed[2] = False
        self.assertIsNotNone(failure(forest_pull.ACTION))

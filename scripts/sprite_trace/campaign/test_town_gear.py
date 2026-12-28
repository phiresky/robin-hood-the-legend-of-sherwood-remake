"""RobinTown sword, belt and archery contact checks."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from pixel_guard import _contact, town_reference, town_sheathed
from town_climb import CRENEL, DESCENT, constrain, limit
from town_contacts import REST, contacts, limb_offset
from town_execution import aim
from town_jump import join_arm
from town_melee import anchor
from town_outline import basis, bounded, lined, sleeve
from town_playback import fold_tracks, held_intervals


class VerticalJump(unittest.TestCase):
    def test_correct_half_turn_without_moving_wrist(self):
        names = ["RightShoulder", "RightArm", "RightForeArm", "RightHand", "Hips"]
        a = SimpleNamespace(names={name: i for i, name in enumerate(names)})
        M = np.tile(np.eye(4), (5, 1, 1))
        M[:4, 1, 3] = [0, 2, 6, 9]
        tr = {(n, "rotation"): np.array([[0.0, 0.0, 0.0, 1.0]]) for n in names}
        ref = {k: v.copy() for k, v in tr.items()}
        ref["RightArm", "rotation"][0] = Rotation.from_euler("y", 3.1).as_quat()
        join_arm(a, tr, ref, 0, M, M, 4, (1.0, 1.0), 1.0, "Right")
        self.assertGreater(
            Rotation.from_quat(tr["RightArm", "rotation"][0]).magnitude(), 1.4
        )
        for name in names:
            np.testing.assert_allclose(
                Rotation.from_quat(tr[name, "rotation"][0]).apply([0, 1, 0]),
                [0, 1, 0],
                atol=1e-5,
            )


class ExecutionArc(unittest.TestCase):
    def test_sword_follows_grasp_and_preserves_terminal_sample(self):
        world = np.zeros((4, 1, 4, 4))
        world[:, 0, :3, 3] = np.arange(12).reshape(4, 3)
        blade = np.ones((4, 3))
        with patch("town_melee.world_matrices", return_value=world):
            anchor(
                SimpleNamespace(names={"RightGrasp": 0}),
                {("Sword", "translation"): blade},
            )
        np.testing.assert_array_equal(blade[:3], world[:3, 0, :3, 3])
        np.testing.assert_array_equal(blade[3], 1.0)

    def test_sweep_and_windup(self):
        grip = np.array([-2.0, 34.0, 12.0])
        axis = np.array([0.0, 0.0, 1.0])
        arc = [aim(k, grip, axis) for k in range(2, 8)]
        np.testing.assert_allclose([np.linalg.norm(d) for _, d in arc], 1.0)
        self.assertLess(arc[1][1][1], -0.6)
        self.assertLess(arc[2][1][2], -0.8)
        self.assertGreater(arc[-1][1][1], 0.9)
        for k in (0, 1, 8, 9, 10, 11, 12):
            np.testing.assert_array_equal(aim(k, grip, axis), (grip, axis))


class TownOutline(unittest.TestCase):
    def test_fold_is_closed_and_follows_drawing_arm(self):
        v, n, color, f = sleeve()
        self.assertTrue(np.all((color >= 0) & (color <= 1)))
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1)
        edges = np.vstack([f[:, [i, (i + 1) % 3]] for i in range(3)])
        self.assertEqual(len(np.unique(edges, axis=0)), len(edges))
        self.assertEqual(set(map(tuple, edges)), set(map(tuple, edges[:, ::-1])))
        A, B, C = v[f].transpose(1, 0, 2)
        self.assertGreater((A * np.cross(B, C)).sum(), 0)
        M = np.tile(np.eye(4), (2, 1, 1, 1))
        M[1, 0, :3, :3] = Rotation.from_euler("z", 1.3).as_matrix() * 0.01
        M[1, 0, :3, 3] = [1, 2, 3]
        with patch("town_playback.world_matrices", return_value=M):
            tracks = fold_tracks(
                SimpleNamespace(names={"RightArm": 0}),
                {("Open cape", "scale"): np.array([[0, 0, 0], [1, 1, 1]])},
            )
        np.testing.assert_array_equal(tracks["scale"][0], 0)
        np.testing.assert_allclose(tracks["translation"][1], [1, 2, 3])
        np.testing.assert_allclose(
            Rotation.from_quat(tracks["rotation"][1]).as_matrix() * tracks["scale"][1],
            M[1, 0, :3, :3],
            atol=1e-8,
        )

    def test_lining_closes_only_exposed_edges(self):
        v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
        n = np.tile([0.0, 0.0, 1.0], (4, 1))
        f = np.array([[0, 1, 2], [0, 2, 3]])
        pos, norm, color, tri = lined(v, n, np.ones_like(n), f)
        self.assertEqual(len(tri), 12)
        np.testing.assert_allclose(pos[4:], v - 0.004 * n)
        np.testing.assert_allclose(norm[4:], -n)
        self.assertTrue(np.all(color[4:, 1] > color[4:, 0]))
        edges = np.vstack([tri[:, [i, (i + 1) % 3]] for i in range(3)])
        self.assertEqual(len(np.unique(edges, axis=0)), len(edges))
        self.assertEqual(set(map(tuple, edges)), set(map(tuple, edges[:, ::-1])))

    def test_lock_neck_and_reject_inverted_faces(self):
        v = np.array([[0.0, 5, 0], [0, 15, 0], [3, 28, 0]])
        self.assertFalse(basis("Town hood", v)[0].any())
        self.assertFalse(basis("Open cape", v)[2].any())
        trial = v.copy()
        trial[2, 0] = -3
        safe = bounded(v, trial, np.array([[0, 1, 2]]))
        self.assertGreaterEqual(safe[2, 0], 1.47)
        self.assertLess(safe[2, 0], 3)


class TownClimb(unittest.TestCase):
    def test_limit_preserves_boundary_and_reduces_spike(self):
        track = Rotation.from_rotvec(
            np.array([[0, 0, 0], [0, 2.5, 0], [0, 0.1, 0], [0, 0, 0]])
        ).as_quat()
        ends = track[[0, -1]].copy()
        limit(track, 0, 3, 1.65)
        np.testing.assert_allclose(track[[0, -1]], ends)
        self.assertLessEqual(Rotation.from_quat(track).magnitude().max(), 1.65001)

    def test_keep_map_offset_and_pin_adjoining_pose(self):
        key = ("Hips", "translation")
        for action, last in ((CRENEL, 10), (DESCENT, 0)):
            old = np.zeros((3, 3))
            fit = np.array([[0, 40, 0], [0, -26, 0], [0, 10, 0]])
            constrain(action, 3, {key: fit}, {key: old})
            np.testing.assert_array_equal(fit[:, 1], [0, -26, last])


class TownSword(unittest.TestCase):
    def test_interpolation_stops_on_release_and_keeps_native_keys(self):
        closed = np.array([False, True, True, False, True, True])
        np.testing.assert_array_equal(held_intervals(closed, 3), [4, 5, 13, 14])
        self.assertEqual(len(held_intervals(closed, 1)), 0)

    def test_only_discount_a_passing_sword_hand(self):
        gap = np.ones((4, 2))
        old = (None, gap, None, None)
        new = (None, gap * 6, None, None)
        bow = np.tile(np.eye(4), (4, 1, 1))
        before = {"seated": np.array([False, True, False, False]), "bow": bow}
        after = {"sword_grip": np.array([True, True, False, True]), "bow": bow.copy()}
        after["bow"][3, 0, 3] += 0.1
        _, adjusted, _, _ = town_reference("Bow", old, new, before, after)
        np.testing.assert_array_equal(adjusted[:, 0], [6, 1, 1, 1])
        np.testing.assert_array_equal(adjusted[:, 1], 1)
        np.testing.assert_array_equal(gap, 1)

    def test_belt_correction_requires_seated_blade_at_both_ends(self):
        old = (None, None, np.zeros(3, bool), None)
        new = (None, None, np.array([True, False, True]), None)
        before = {"seated": np.array([True, True, False])}
        _, _, stored, _ = town_reference("Sword", old, new, before, {})
        np.testing.assert_array_equal(stored, [True, False, False])

    def test_only_exactly_seated_swords(self):
        hips = np.tile(np.eye(4), (5, 1, 1))
        sheath = hips.copy()
        sheath[:, 0, 3] = 0.2264
        sheath[3, 0, 3] = 0.4
        sword = sheath.copy()
        sword[:, :2, :2] *= -1
        sword[:, 1, 3] += 0.1181
        sword[1, 2, 3] += 0.01
        sword[2, :2, :2] *= -1
        sheath[4, :3, :3] = 0
        np.testing.assert_array_equal(
            town_sheathed(sword, sheath, hips), [True, False, False, False, False]
        )

    def test_nearby_glove_can_only_leave_sheathed_blade(self):
        def props(stored, gap):
            return (
                np.array([True]),
                np.array([[11.0, gap]]),
                np.array([stored]),
                np.zeros((1, 2, 3)),
            )

        def check(before, after):
            empty = np.array([], int)
            return _contact("RobinTown", "Sword", before, after, empty, empty, empty)

        self.assertIsNone(check(props(True, 3), props(True, 10)))
        self.assertIn("grip", check(props(False, 3), props(False, 10)))
        self.assertIn("sheath", check(props(True, 3), props(False, 3)))
        self.assertIn("sheath", check(props(False, 3), props(True, 3)))


class TownArcher(unittest.TestCase):
    def test_slide_follows_curved_upper_limb_in_both_directions(self):
        axes = np.tile(np.eye(4), (3, 1, 1))
        equip = limb_offset(axes, "TransitionEquipBow", np.array([3, 3.5, 4]))
        reverse = limb_offset(axes, "TransitionUnequipBow", np.array([6, 5.5, 5]))
        np.testing.assert_allclose(equip, reverse)
        np.testing.assert_allclose(equip[:, 1], [0.54, 0.27, 0.0])
        self.assertAlmostEqual(equip[0, 2], 4 * equip[1, 2])
        self.assertLess(equip[0, 2], -0.15)
        np.testing.assert_allclose(equip[2], 0)

    def setUp(self):
        names = (
            "LeftHand",
            "LeftForeArm",
            "RightHand",
            "RightForeArm",
            "Bow",
            "Upper string",
            "Lower string",
            "Arrow",
        )
        self.ids = {name: i for i, name in enumerate(names)}
        w = self.w = np.tile(np.eye(4), (5, len(names), 1, 1))
        w[:, 0, 0, 3] = -0.05
        w[:, 1, 0, 3] = -0.25
        w[:, 2, 2, 3] = -0.75
        w[:, 3, 2, 3] = -0.95
        w[:, 7, 2, 3] = -0.70
        shaft = REST / 32 - w[0, 7, :3, 3]
        w[0, 7, :3, 1] = 0.44 * shaft / np.linalg.norm(shaft)
        w[1:, 7, :3, :3] = 0
        for i, sign in ((5, 1), (6, -1)):
            w[:, i, 1, 3] = sign * 0.356 * 1.78
            w[:, i, 2, 3] = -0.129 * 1.78
            w[:, i, 1, 1] = -sign * 0.356 * 1.78 / 1.79
            w[0, i, 2, 1] = (-0.70 + 0.129 * 1.78) / 1.79

    def reason(self, event=1):
        return contacts("ShootingWithBowAnonymous", event, self.w, self.ids, 32)

    def test_release(self):
        self.assertIsNone(self.reason())
        self.assertIn("release", self.reason(2))
        self.w[1, 7] = self.w[0, 7]
        self.assertIn("visibility", self.reason())

    def test_plain_shot_has_one_less_recovery_pose(self):
        self.assertIsNone(contacts("ShootingWithBow", 1, self.w[:4], self.ids, 32))
        self.assertIn("count", contacts("ShootingWithBow", 1, self.w, self.ids, 32))

    def test_moving_rest(self):
        self.w[0, 7, 0, 1] *= -1
        self.assertIn("rest", self.reason())

    def test_draw_hand_and_string(self):
        self.w[0, 5, 2, 1] += 0.04
        self.assertIn("nock", self.reason())
        self.w[0, 2, 2, 3] += 0.06
        self.assertIn("Right grip", self.reason())

import itertools
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from arsenal import ash, crossbow
from crown_fit import crown
from prod_fit import thicken
from sequence_fit import cameras
from stock_fit import lookup, rigid


class StockTests(unittest.TestCase):
    def test_slide_preserves_attachments_and_contacts(self):
        from stock_seat import PARTS, seat

        tr = {
            ("Crossbow", "rotation"): Rotation.from_euler(
                "y", 90, degrees=True
            ).as_quat()[None]
        }
        for i, part in enumerate(PARTS):
            tr[part, "scale"] = np.full((1, 3), float(i != 3))
            tr[part, "translation"] = np.full((1, 3), float(i))
        local = np.array([[0, 0, -7], [0, 0, 1]])
        seat(tr, 0, 2, local, 4)
        for i, part in enumerate(PARTS):
            np.testing.assert_allclose(
                tr[part, "translation"][0], [i - 2 if i != 3 else i, i, i], atol=1e-10
            )
        for z in (7, -10):
            local[1, 2] = z
            with self.assertRaisesRegex(ValueError, "Unsafe grip"):
                seat(tr, 0, 2, local, 4)

    def test_finish_preserves_nocks_and_stock_and_rejects_reapplication(self):
        from stock_finish import shape

        meshes = crossbow()
        v = np.vstack([m.vertices for m, _ in meshes])
        colors = np.vstack([np.tile(c, (len(m.vertices), 1)) for m, c in meshes])
        out, rgb = shape(v, colors)
        np.testing.assert_array_equal(out[:24], v[:24])
        for sl, scale in ((slice(24, 420), 0.8), (slice(464, 530), 1.75)):
            before, after = [data[sl].reshape(-1, 22, 3) for data in (v, out)]
            np.testing.assert_array_equal(before[:, [0, 3]], after[:, [0, 3]])
            np.testing.assert_allclose(
                after[:, 1] - after[:, 0],
                scale * (before[:, 1] - before[:, 0]),
                atol=1e-7,
            )
        with self.assertRaises(ValueError):
            shape(out, rgb)

    def test_swing_pairs_keep_common_poses_and_support(self):
        from stock_swing import RR, RL, SOURCES, STEPS

        for name in (RR, RL):
            self.assertEqual(SOURCES[name], SOURCES[name.replace("Round", "Semiround")])
        self.assertEqual(SOURCES[RR][0], SOURCES[RR][-1])
        for table in SOURCES.values():
            self.assertEqual(table[0], (RR, 0))
            for name, index in table:
                self.assertIn(index, range(len(STEPS[name])))

    def test_grip_moves_both_palms_to_separate_stock_positions(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from stock_swing import grip

        names = {"Spine": 0}
        for side in ("Right", "Left"):
            for part in ("Shoulder", "Arm", "ForeArm", "Hand", "Grasp"):
                names[side + part] = len(names)
        actor = SimpleNamespace(names=names)
        tr = {
            (key, "rotation"): np.array([[0.0, 0.0, 0.0, 1.0]])
            for key in [*names, "Crossbow"]
        }
        tr["Crossbow", "translation"] = np.zeros((1, 3))

        def forward(actor, tr, index):
            w = np.tile(np.eye(4), (len(names), 1, 1))
            for side, z in (("Right", -7.5), ("Left", 0.4)):
                rot = Rotation.from_quat(tr["Spine", "rotation"][index])
                for part in ("Shoulder", "Arm", "ForeArm", "Hand", "Grasp"):
                    key = side + part
                    rot *= Rotation.from_quat(tr[key, "rotation"][index])
                    w[names[key], :3, :3] = rot.as_matrix()
                w[names[key], :3, 3] = rot.apply([0.3, 0.1, z])
            return w

        with patch("stock_swing.world", forward):
            grip(actor, tr, 0, 1.0)
        w = forward(actor, tr, 0)
        rot = Rotation.from_quat(tr["Crossbow", "rotation"][0])
        for side, z in (("Right", -7.5), ("Left", 0.4)):
            p = w[names[side + "Grasp"], :3, 3] - tr["Crossbow", "translation"][0]
            self.assertLess(np.linalg.norm(rot.inv().apply(p) - [0, 0, z]), 0.1)

    def test_stair_support_tracks_motion_and_releases_at_push_off(self):
        from stock_stride import support

        for advance, side in itertools.product((3, 4), (0, 1)):
            path = np.array([support(k, side, (1, 0, 2), advance) for k in range(12)])
            np.testing.assert_allclose(np.diff(path[6:11, 2]), -advance)
            np.testing.assert_allclose(path[6:11, 0], (-3.65, 3.65)[side])
            self.assertTrue((path[6:11, 1] < 1).all())
            self.assertTrue((path[[5, 11], 1] > 2).all())

    def test_side_steps_alternate_support_without_sliding(self):
        from stock_stance import LEFT, RIGHT, support
        from scripts.sprite_trace.campaign.temporal_audit import travel

        for action, distances in (
            (LEFT, [3, 3, 3, 3, 3, 0]),
            (RIGHT, [0, 3, 3, 3, 3, 3]),
        ):
            toes = np.array([support(action, i) for i in range(6)])
            for i, distance in enumerate(distances):
                before, after = toes[i - 1], toes[i]
                stance = (before[:, 1] == 1) & (after[:, 1] == 1)
                self.assertEqual(stance.sum(), 1)
                delta = (after - before)[stance][0, [0, 2]]
                np.testing.assert_array_equal(
                    delta + np.array(travel(action)) * distance, [0, 0]
                )

    def test_palm_closure_preserves_releases_and_loading(self):
        from stock_kick import STRONG, close_grip
        from stock_ladder import LANDING

        self.assertTrue(close_grip(STRONG, 2, "Left", 1.4))
        self.assertFalse(close_grip(STRONG, 2, "Left", 3.2))
        self.assertFalse(close_grip("TransitionLoadingBow", 8, "Right", 1.6))
        self.assertTrue(close_grip(LANDING, 1, "Left", 2.1))
        self.assertFalse(close_grip(LANDING, 0, "Left", 2.1))
        self.assertFalse(close_grip(LANDING, 1, "Right", 2.1))

    def test_little_john_release_requires_traced_weapon_and_trigger_grip(self):
        from pixel_guard import CARRY_ENDS, CARRY_POSES, _contact

        for action, indices in CARRY_POSES.items():
            n = len(indices)
            active = np.ones(n, bool)
            neutral = np.zeros((n, 2))
            released = np.array([[0, 0], [0, 0], [0, 0], [0, 8], [0, 14]], float)[
                list(indices)
            ]
            tips = CARRY_ENDS[list(indices)].copy()
            before = (active, neutral, ~active, tips)
            fitted = (active, released, ~active, tips)
            step = np.arange(n - 1)
            args = ("Crossbowman00", "Crossbow")
            times = (step, step + 1, np.ones(n - 1))
            self.assertIsNone(_contact(*args, before, fitted, *times, action=action))
            self.assertTrue(_contact(*args, fitted, before, *times, action=action))
            for bad in (0, 1):
                wrong = tips.copy()
                wrong[0, bad, 0] += 4
                self.assertTrue(
                    _contact(
                        *args,
                        before,
                        (active, released, ~active, wrong),
                        *times,
                        action=action
                    )
                )
            lost = released.copy()
            lost[0, 0] = 3
            self.assertTrue(
                _contact(
                    *args, before, (active, lost, ~active, tips), *times, action=action
                )
            )

    def test_rising_sweep_requires_both_ends_and_full_contact_sequence(self):
        from pixel_guard import RISE_ENDS, _contact

        live = np.ones(9, bool)
        start = np.arange(8)
        gap = np.ones((9, 2))
        released = gap.copy()
        released[:5, 1] = [18, 26, 25, 23, 10]
        ends = np.stack([*RISE_ENDS, *([RISE_ENDS[-1]] * 6)])

        def check(path, hands):
            return _contact(
                "Crossbowman00",
                "Crossbow",
                (live, gap, ~live, np.zeros_like(ends)),
                (live, hands, ~live, path),
                start,
                start + 1,
                np.ones(len(start)),
                action="StandingUpSword",
            )

        self.assertIsNone(check(ends, released))
        self.assertTrue(check(ends, gap))
        for key in (0, 1, 2, 6):
            for end in (0, 1):
                wrong = ends.copy()
                wrong[key, end, 2] += 30
                self.assertTrue(check(wrong, released))

    def test_extra_turn_checks_the_entire_interpolated_path(self):
        from stock_playback import excess_turn

        axis = Rotation.from_euler(
            "y", np.array([0, 15, 35, 135, 235, 335])[:, None], degrees=True
        ).as_matrix()
        turns = excess_turn(axis, np.array([0, 2, 5]))
        np.testing.assert_allclose(np.degrees(turns), [0, 240], atol=1e-6)

    def test_playback_checks_each_hand_across_unequal_intervals(self):
        from stock_playback import grip_gaps

        gap = np.array([[0, 4], [3, 5], [1, 0], [1, 1], [4, 3], [4, 2]])
        self.assertEqual(list(grip_gaps(gap, [0, 2, 5])), [(0, 0, 3), (1, 1, 3)])

    def test_glove_center_excludes_sleeve_and_weak_hand_weights(self):
        from types import SimpleNamespace

        from stock_lean import glove

        a = SimpleNamespace(
            ids=[4, 7],
            names={"LeftHand": 7},
            w=np.array([[0.7, 0.3], [0.51, 0.49], [0.1, 0.9]]),
            j=np.array([[0, 1], [1, 0], [0, 1]]),
        )
        np.testing.assert_array_equal(glove(a), [False, False, True])
        a.w[-1] = [1, 0]
        with self.assertRaises(ValueError):
            glove(a)

    def test_arrow_extraction_needs_a_free_left_hand_until_discard(self):
        from pixel_guard import _contact
        from stock_extract import LENGTHS

        for action, n in LENGTHS.items():
            live = np.ones(n, bool)
            tips = np.zeros((n, 2, 3))
            start = np.arange(n - 1)

            def check(before, after, name=action):
                return _contact(
                    "Crossbowman00",
                    "Crossbow",
                    (live, before, ~live, tips),
                    (live, after, ~live, tips),
                    start,
                    start + 1,
                    np.ones(len(start)),
                    action=name,
                )

            old = np.ones((n, 2))
            new = old.copy()
            new[:9, 1] = 12
            self.assertIsNone(check(old, new))
            self.assertTrue(check(old, new, "WalkingUpright"))
            for i, j, error in [(8, 1, 1), (9, 1, 5), (0, 0, 3)]:
                gap = new.copy()
                gap[i, j] = error
                self.assertTrue(check(new, gap))

    def test_punch_keeps_the_stirrup_up_and_the_limb_axis_continuous(self):
        from stock_fall import pose
        from stock_punch import PATH

        centers, axes = zip(*(pose(i, PATH) for i in range(len(PATH))))
        np.testing.assert_array_equal(centers[2], centers[3])
        np.testing.assert_array_equal(axes[2], axes[3])
        for rot in axes:
            np.testing.assert_allclose(rot.T @ rot, np.eye(3), atol=1e-8)
            self.assertGreater(rot[1, 2], 0.65)
        for a, b in itertools.pairwise(axes):
            self.assertGreater(a[:, 0] @ b[:, 0], 0)

    def test_ground_support_before_crossbow_regrip(self):
        from pixel_guard import _contact
        from stock_rise import LENGTHS

        for action, n in LENGTHS.items():
            live = np.ones(n, bool)
            tips = np.zeros((n, 2, 3))
            start = np.arange(n - 1)

            def check(before, after, name=action):
                return _contact(
                    "Crossbowman00",
                    "Crossbow",
                    (live, before, ~live, tips),
                    (live, after, ~live, tips),
                    start,
                    start + 1,
                    np.ones(len(start)),
                    action=name,
                )

            old = np.ones((n, 2))
            new = old.copy()
            new[:5, 1] = [20, 26, 25, 23, 10]
            self.assertIsNone(check(old, new))
            self.assertTrue(check(old, new, "WalkingUpright"))
            for i, j, error in [(3, 1, 1), (4, 1, 20), (5, 1, 4), (0, 0, 3)]:
                gap = new.copy()
                gap[i, j] = error
                self.assertTrue(check(new, gap))

    def test_curl_jacobian_and_wrist_tangent(self):
        from stock_hands import START, curl

        p = np.array(
            [[START, 0.6, 1.0], [START + 0.7, -0.3, 1.0], [START + 2.9, 0.45, -1.0]]
        )
        bent, jac = curl(p)
        np.testing.assert_allclose(bent[0], p[0])
        self.assertTrue(np.all(np.linalg.det(jac) > 0))
        for axis in range(3):
            offset = np.eye(3)[axis] * 1e-6
            delta = (curl(p + offset)[0] - curl(p - offset)[0]) / 2e-6
            np.testing.assert_allclose(delta, jac[:, :, axis], atol=1e-8)
        np.testing.assert_allclose(curl(np.array([[START, 0.0, 0.0]]))[1][0], np.eye(3))

    def test_palm_contact_rotation(self):
        from stock_hands import center, solve_rotation

        rot = Rotation.from_rotvec([0.2, -0.4, 0.1]).as_matrix()
        goal = rot[:, 2] * -4.0
        for sign in (-1, 1):
            pivot = center(sign)
            wrist = goal - rot @ pivot
            basis = Rotation.from_rotvec([0.1, 0.2, -0.2]).as_matrix() @ rot
            solved = solve_rotation(basis, pivot, wrist, rot, -4.0, 0.7, 12.0)
            self.assertLess(
                np.linalg.norm(wrist + solved @ pivot - goal),
                np.linalg.norm(wrist + basis @ pivot - goal) * 0.25,
            )
            np.testing.assert_allclose(solved.T @ solved, np.eye(3), atol=1e-10)
            self.assertAlmostEqual(np.linalg.det(solved), 1.0)

    def test_derivative_in_all_views(self):
        rng = np.random.default_rng(42)
        points = rng.uniform(-3, 3, (2, 6, 3))
        cost = rng.random((2, 16, 14, 14))
        axes = cameras().reshape(-1, 3)
        _, grad = lookup(points, cost, axes)
        delta = rng.normal(size=points.shape)
        h = 1e-6
        hi = lookup(points + h * delta, cost, axes)[0]
        lo = lookup(points - h * delta, cost, axes)[0]
        self.assertAlmostEqual((hi - lo) / (2 * h), np.sum(grad * delta), places=5)

    def test_twist_jacobian(self):
        points = np.array([[[1.0, -2.0, 4.0], [-3.0, 0.0, 12.0]]])
        step = np.array([0.3, -0.4, 0.7, -2.0, 1.0, 0.5]) * 1e-6
        actual = Rotation.from_rotvec(step[:3]).apply(points[0]) + step[3:]
        predicted = points[0] + np.einsum("p,pij->ij", step, rigid(points)[0])
        np.testing.assert_allclose(actual, predicted, atol=1e-10)

    def test_limb_centers_fixed(self):
        v = np.vstack(
            [m.vertices for m, color in crossbow() if np.allclose(color, ash)]
        )
        changed = thicken(v, 1.4)
        np.testing.assert_allclose(
            changed.reshape(-1, 22, 3)[:, [0, 3]], v.reshape(-1, 22, 3)[:, [0, 3]]
        )
        np.testing.assert_allclose(thicken(changed, 1 / 1.4), v, atol=1e-8)

    def test_triangle_crossings(self):
        from hand_intersections import contacts

        a = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
        b = np.array([[[0.3, 0.3, -1.0], [0.3, 0.3, 1.0], [2.0, 2.0, 0.5]]])
        for x, y in ((a, b), (b, a)):
            self.assertEqual(contacts(x, y), 1)
            self.assertEqual(contacts(x, y + [0.0, 0.0, 2.0]), 0)
            self.assertEqual(contacts(a, b + [0.65, 0.65, 0.0]), 0)
            self.assertEqual(contacts(x, x), 0)

    def test_combat_poses(self):
        from stock_combat import KEYS, PATH, pose

        self.assertEqual(
            KEYS["TransitionWaitingSwordParryingSword"],
            KEYS["TransitionParryingSwordWaitingSword"][::-1],
        )
        self.assertEqual(
            KEYS["TransitionWaitingSwordMenacing"][-1],
            KEYS["TransitionMenacingWaitingSword"][0],
        )
        for keys in KEYS.values():
            for i, j in itertools.pairwise(keys):
                a, b = pose(i, PATH)[1], pose(j, PATH)[1]
                self.assertGreater(np.trace(a.T @ b), 1)

    def test_gesture_contact_and_endpoints(self):
        from pixel_guard import ALERT_RELEASES, GESTURE_BUTTS, GESTURE_TIPS, _contact
        from stock_gestures import KEYS

        for action, keys in KEYS.items():
            n = len(keys)
            live = np.ones(n, bool)
            start = np.arange(n - 1)
            ends = np.stack(
                [GESTURE_BUTTS[action], GESTURE_TIPS[action]], axis=1
            ).astype(float)
            gap = np.zeros((n, 2))
            gap[:, 0] = ALERT_RELEASES[action]
            if action.startswith("Transition"):
                gap[keys.index(2), 1] = 6.0

            def assess(live=live, gap=gap, ends=ends, start=start, n=n, action=action):
                return _contact(
                    "Crossbowman00",
                    "Crossbow",
                    (live, np.ones_like(gap), ~live, np.zeros_like(ends)),
                    (live, gap, ~live, ends),
                    start,
                    start + 1,
                    np.ones(n - 1),
                    action=action,
                )

            self.assertIsNone(assess())
            ends[1, 0, 0] += 5
            self.assertTrue(assess())
            ends[1, 0, 0] -= 5
            gap[:, 1] = 8.0
            self.assertTrue(assess())

    def test_grasp_separation(self):
        from stock_clearance import spread

        for width in (5.2, 6.5, 7.5, 8.5):
            for x in (-7, -2, 0, 3, 7):
                axial = np.array([x - 1, x + 1])
                after = axial + spread(axial, width)
                self.assertAlmostEqual(after[1] - after[0], width)
                self.assertLessEqual(max(abs(after)), 7.0)
                if abs(x) + width / 2 <= 7:
                    self.assertAlmostEqual(after.mean(), x)

    def test_ladder_donors_and_struggle_path(self):
        from stock_recovery import DOWN, DOWN_ALERT, LADDER, PATH, UP, UP_ALERT, pose

        for up, down in ((UP, DOWN), (UP_ALERT, DOWN_ALERT)):
            self.assertEqual(LADDER[up][1:], LADDER[down][-3::-1])
        self.assertEqual(len(PATH), 11)
        for i in range(len(PATH) - 1):
            self.assertGreater(np.trace(pose(i, PATH)[1].T @ pose(i + 1, PATH)[1]), 0)

    def test_playback_short_arc_and_visibility(self):
        from types import SimpleNamespace as Record

        from stock_playback import sample_tracks

        kinds = ("rotation", "translation", "scale")
        actor = Record(nodes=[Record(name="Crossbow")])
        clip = Record(
            channels=[
                Record(sampler=i, target=Record(node=0, path=k))
                for i, k in enumerate(kinds)
            ],
            samplers=[Record(interpolation=v) for v in ("LINEAR", "LINEAR", "STEP")],
        )
        rotations = Rotation.from_euler("z", [[170], [-170]], degrees=True).as_quat()
        tr = {
            ("Crossbow", "rotation"): rotations,
            ("Crossbow", "translation"): np.array([[1.0, 2.0, 3.0], [3.0, 4.0, 5.0]]),
            ("Crossbow", "scale"): np.array([[1.0, 1.0, 1.0], [0.0, 0.0, 0.0]]),
        }
        dense = sample_tracks(actor, clip, tr, 4)
        np.testing.assert_array_equal(
            dense["Crossbow", "translation"][2], [2.0, 3.0, 4.0]
        )
        np.testing.assert_array_equal(
            dense["Crossbow", "scale"][:, 0], [1.0, 1.0, 1.0, 1.0, 0.0]
        )
        mid = Rotation.from_quat(dense["Crossbow", "rotation"][2])
        np.testing.assert_allclose(
            mid.apply([1.0, 0.0, 0.0]), [-1.0, 0.0, 0.0], atol=1e-8
        )

    def test_reference_height(self):
        from batches import reference_height

        self.assertEqual(reference_height({}, 1.6), 1.6)
        self.assertEqual(reference_height({"spriteReferenceHeight": 1.76}, 1.6), 1.76)
        for bad in (0, -1, None, "1", float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                reference_height({"spriteReferenceHeight": bad}, 1.6)

    def test_helmet_fades_at_neck(self):
        v = np.array(
            [[0, 56.0, 0], [2.0, 53.0, 1.0], [2.0, 44.0, 1.0], [1.0, 36.0, 2.0]]
        )
        pos, grad = crown(v, 1.0, 0.3, 0.5)
        np.testing.assert_allclose(pos[2:], v[2:])
        np.testing.assert_allclose(grad[2:], np.tile(np.eye(3), (2, 1, 1)))
        for axis in range(3):
            offset = np.zeros_like(v)
            offset[1, axis] = 0.005
            diff = (
                crown(v + offset, 1.0, 0.3, 0.5)[0]
                - crown(v - offset, 1.0, 0.3, 0.5)[0]
            )
            np.testing.assert_allclose(diff[1] / 0.01, grad[1, :, axis], atol=0.0005)


class PassengerTests(unittest.TestCase):
    def test_passenger_keys(self):
        from stock_lift import CARRY, DROP, KEYS, LIFT, pose

        self.assertEqual(KEYS[LIFT], KEYS[DROP][::-1])
        self.assertEqual(KEYS[LIFT][-1:], KEYS[CARRY])
        rotations = [pose(i)[1] for i in KEYS[LIFT]]
        for r in rotations:
            np.testing.assert_allclose(r.T @ r, np.eye(3), atol=1e-8)
            self.assertAlmostEqual(np.linalg.det(r), 1.0)
        for left, right in itertools.pairwise(rotations):
            self.assertGreater(np.trace(left.T @ right), 1)

    def test_select_whole_clip(self):
        from spatial_bank import improvement

        values = np.zeros((3, 16, 9))
        values[:, :, :3] = [60, 30, 10]
        new = values.copy()
        new[:, :, 0] += 10
        new[:, :, 1] -= 10
        self.assertTrue(improvement(values, new))
        new[0, :, 0] = 40
        self.assertFalse(improvement(values, new))


class FallTests(unittest.TestCase):
    def test_symmetric_limbs_keep_orientation(self):
        from stock_fall import pose

        for i in range(6):
            a = pose(i)[1]
            b = pose(i + 1)[1]
            self.assertGreater(np.trace(a.T @ b), 1)
            self.assertGreater(a[:, 0] @ b[:, 0], 0)

    def test_release_requires_right_grip(self):
        from pixel_guard import _contact

        live = np.ones(7, bool)
        old = np.ones((7, 2))
        gap = old.copy()
        gap[1:, 1] = 15
        ends = np.zeros((7, 2, 3))
        start = np.arange(6)

        def assess(action):
            return _contact(
                "Crossbowman00",
                "Crossbow",
                (live, old, ~live, ends),
                (live, gap, ~live, ends),
                start,
                start + 1,
                np.ones(6),
                action=action,
            )

        old[2:, 1] = 15
        self.assertIsNone(assess("FallingBackSword"))
        self.assertTrue(assess("WalkingUpright"))
        gap[4, 0] = 4.0
        self.assertTrue(assess("FallingBackSword"))
        gap[4, 0] = 1.0
        gap[1, 1] = 1.0
        self.assertTrue(assess("FallingBackSword"))

    def test_forward_release_timing(self):
        from pixel_guard import _contact

        live = np.ones(8, bool)
        ends = np.zeros((8, 2, 3))
        start = np.arange(7)
        old = np.ones((8, 2))
        old[5:, 1] = 12

        def assess(gap):
            return _contact(
                "Crossbowman00",
                "Crossbow",
                (live, old, ~live, ends),
                (live, gap, ~live, ends),
                start,
                start + 1,
                np.ones(7),
                action="DyingUpright",
            )

        self.assertIsNone(assess(old.copy()))
        for i, j, error in [(7, 0, 3.0), (5, 1, 1.0), (4, 1, 3.0)]:
            gap = old.copy()
            gap[i, j] = error
            self.assertTrue(assess(gap))

    def test_lean_path_and_contact(self):
        from pixel_guard import _contact
        from stock_fall import LEAN_KEYS, LEAN_PATH, pose

        enter = "TransitionWaitingAlertedLeaningOut"
        leave = "TransitionLeaningOutWaitingAlerted"
        self.assertEqual(LEAN_KEYS[enter], LEAN_KEYS[leave][::-1])
        rotations = [
            pose(i, LEAN_PATH)[1] for i in (*LEAN_KEYS[enter], *LEAN_KEYS["LeaningOut"])
        ]
        for a, b in itertools.pairwise(rotations):
            np.testing.assert_allclose(a.T @ a, np.eye(3), atol=1e-8)
            self.assertGreater(np.trace(a.T @ b), 2)
        live = np.ones(4, bool)
        tips = np.zeros((4, 2, 3))
        start = np.arange(3)
        for action in (enter, leave):

            def assess(a, b, action=action):
                return _contact(
                    "Crossbowman00",
                    "Crossbow",
                    (live, a, ~live, tips),
                    (live, b, ~live, tips),
                    start,
                    start + 1,
                    np.ones(3),
                    action=action,
                )

            old = np.ones((4, 2))
            gap = old.copy()
            gap[:, 1] = [1, 10, 19, 25] if action == enter else [25, 19, 10, 1]
            self.assertIsNone(assess(old, gap))
            self.assertTrue(assess(gap, old))
            broken = gap.copy()
            broken[1, 0] = 3
            self.assertTrue(assess(gap, broken))

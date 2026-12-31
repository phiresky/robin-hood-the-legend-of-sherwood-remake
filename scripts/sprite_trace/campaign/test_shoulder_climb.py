"""Check both sides of the synchronized shoulder lift at keys and between keys."""

import os
import unittest
from pathlib import Path

import numpy as np

import shoulder_climb as lift
from carrier_contacts import common_clock, evaluate
from carryfit import subset
from forest_sling import quiver
from forest_wait import check
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance, hand_mask
from leg_posture import orientation
from mesh_contacts import intersects
from shoulder_stride import boot_ids
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

UP = np.array([0, 5, 9, 12, 15, 18, 20], dtype="<f4") / 25
DOWN = np.array([0, 2, 5, 8, 11, 15, 19, 20], dtype="<f4") / 25


class Timing(unittest.TestCase):
    def test_reverse_path_retains_asymmetric_holds(self):
        for _, up, down in lift.ACTIONS.values():
            rise, forward = lift.motion(up, UP)
            lower, backward = lift.motion(down, DOWN)
            for x in (rise, lower):
                self.assertEqual(x.dtype, np.dtype("<f4"))
                self.assertTrue(np.all(np.diff(x) > 0))
            np.testing.assert_array_equal(rise[lift.NATIVE], UP[:6])
            np.testing.assert_array_equal(lower[lift.NATIVE], DOWN[:6])
            np.testing.assert_array_equal(rise[-2:], UP[-2:])
            np.testing.assert_array_equal(lower[-3:], DOWN[-3:])
            np.testing.assert_array_equal(forward[-2::-1], backward[:-2])
            np.testing.assert_array_equal(backward[-3:], 0)
            self.assertEqual(forward[-1], forward[-2])

    def test_contacts_preserved_by_arcs(self):
        data = lift.controls()
        phase = np.arange(6, dtype=float)
        for side in ("Left", "Right"):
            np.testing.assert_array_equal(lift.clearance(phase, side), 0)
        np.testing.assert_array_equal(
            data["steps"]["Right"][2][:6], data["steps"]["Right"][3][:6]
        )
        gear = np.array(data["gear"])
        np.testing.assert_array_equal(gear[::4, 0], phase)
        np.testing.assert_array_equal(gear[::4, 1:], 0)

    def test_incomplete_or_unregistered_inputs(self):
        with self.assertRaises(ValueError):
            lift.motion(lift.LOWER, UP)
        with self.assertRaises(ValueError):
            lift.initial({}, lift.controls()["carrier"], np.arange(6), True)


def load(root, bank):
    actor, doc = subset(root / (bank + ".glb"), ())
    clips = {c["name"]: c for c in doc["animations"]}
    idle, up, down = lift.ACTIONS[bank]
    rise, lower = (read_tracks(actor, clips[n]) for n in (up, down))
    top = world_matrices(
        actor, {key: v[:1] for key, v in read_tracks(actor, clips[idle])[1].items()}
    )
    for name, src, reference in [(up, rise, UP), (down, lower, DOWN)]:
        keys = game_keys(clips[name]["extras"], src[0])
        np.testing.assert_array_equal(src[0][keys], reference)
    # Identical keys in reverse order imply identical interpolated poses
    # at the same fractions. Both actions keep their own native clock.
    a, b = [world_matrices(actor, s[1]) for s in (rise, lower)]
    np.testing.assert_allclose(a[-2::-1], b[:-2], atol=1e-7)
    np.testing.assert_allclose(a[-2], top[0], atol=1e-7)
    np.testing.assert_array_equal(a[-1], a[-2])
    np.testing.assert_array_equal(b[-1], b[-3])
    return actor, prop_scale(actor, bank), rise, lower


def selected(actor, mask):
    return actor.faces[mask[actor.faces].all(axis=1)]


class EquipmentChecks:
    def equipment(self, a, b, body, carrier):
        r, j = self.r, self.j
        gap, hits = check(r, a, self.px, body)
        self.assertLess(gap, 0.0001)
        self.assertFalse(hits)
        pole = prop(j, b, "Staff", self.unit)
        axis = orientation(b[j.names["Staff"]])
        self.assertFalse(intersects(*pole, axis, carrier, j.faces))
        self.assertFalse(intersects(*pole, axis, body, r.faces))
        for mesh in (prop(r, a, "Staff", self.px), quiver(r, a, self.px)):
            self.assertFalse(intersects(*pole, axis, *mesh))
            self.assertFalse(intersects(*mesh, np.eye(3), carrier, j.faces))


@unittest.skipUnless(
    os.getenv("SHOULDER_CLIMB"), "set SHOULDER_CLIMB to the fitted GLB directory"
)
class Export(EquipmentChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ["SHOULDER_CLIMB"])
        cls.r, cls.px, robin, descent = load(root, "RobinHood")
        cls.j, cls.unit, john, lower = load(root, "LittleJohn")
        np.testing.assert_array_equal(robin[0], john[0])
        np.testing.assert_array_equal(descent[0], lower[0])
        times = common_clock(lift.UP, robin[0], john[0])
        cls.climb = evaluate(cls.r, robin, times)
        cls.boost = np.diag([-1, 1, -1, 1]) @ evaluate(cls.j, john, times)

    def test_registration_and_stationary_feet(self):
        p = self.climb[:, self.r.names[ORIGIN], :3, 3] * self.px
        q = self.boost[:, self.j.names[ORIGIN], :3, 3] * self.unit
        np.testing.assert_allclose(p, q, atol=1e-5)
        for side in ("Left", "Right"):
            boot = self.boost[:, self.j.names[side + "Foot"]]
            self.assertLess(np.max(abs(boot - boot[:1])) * self.unit, 0.02)

    def test_clearance_and_weight_transfer(self):
        r, j = self.r, self.j
        sides = ("Left", "Right")
        gloves = {
            actor: [HandClearance(actor, s, forearm=True) for s in sides]
            for actor in (r, j)
        }
        palms = [selected(r, hand_mask(r, s, forearm=True)) for s in sides]
        hands = selected(j, hand_mask(j, "Left") | hand_mask(j, "Right"))
        feet = [
            selected(r, np.isin(np.arange(len(r.v)), boot_ids(r, s))) for s in sides
        ]
        rows = zip(
            self.climb,
            self.boost,
            skin_frames(r, self.climb, self.px),
            skin_frames(j, self.boost, self.unit),
            strict=True,
        )
        for k, (a, b, body, carrier) in enumerate(rows):
            with self.subTest(sample=k):
                self.assertFalse(intersects(body, r.faces, np.eye(3), carrier, j.faces))
                for actor, skin, world in [(r, body, a), (j, carrier, b)]:
                    for glove in gloves[actor]:
                        self.assertIsNone(glove.first(skin, world))
                # Test proximity by lowering only the intended contact patch.
                phase = k / (2 * lift.STEPS)
                if phase <= 1:
                    self.assertLess(abs(body[:, 1].min() - 0.019), 0.012)
                if 1 <= phase <= 3:
                    for tri in palms:
                        self.assertTrue(
                            intersects(
                                body - [0, 0.08, 0], tri, np.eye(3), carrier, j.faces
                            )
                        )
                if 2 <= phase <= 3:
                    self.assertTrue(
                        intersects(
                            body - [0, 0.05, 0], feet[1], np.eye(3), carrier, hands
                        )
                    )
                if phase >= 4:
                    for tri in feet:
                        self.assertTrue(
                            intersects(
                                body - [0, 0.08, 0], tri, np.eye(3), carrier, j.faces
                            )
                        )
                self.equipment(a, b, body, carrier)

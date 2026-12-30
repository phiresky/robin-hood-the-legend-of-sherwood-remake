"""Check the arrow, boot pivot and handoff from extracting to loading."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_arrow as arrow
import forest_contacts
import forest_stance as stance
import forest_withdraw as withdraw
from carryfit import subset
from forest_bow_reaction import CONTACT, PULL, pin
from forest_equip import STEPS
from forest_load import LOAD
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from mesh_contacts import intersects
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class WithdrawalPath(unittest.TestCase):
    def test_from_sleeve_to_release(self):
        time = np.arange(9 * STEPS + 1) / STEPS
        shoulder = np.column_stack((time, 2 * time, -time))
        axis = np.tile([0.0, 0.0, 1.0], (len(time), 1))
        data = withdraw.controls()
        tip, hand = withdraw.tip_path(time, shoulder, axis, 35.0, data["grip"])
        inside = time <= 5.0
        np.testing.assert_allclose(tip[inside], shoulder[inside] + 1.3 * axis[inside])
        self.assertGreater(tip[5 * STEPS + 12, 1], tip[5 * STEPS, 1])
        np.testing.assert_allclose(
            hand[6 * STEPS : 8 * STEPS + 1 : STEPS], data["grip"][1:]
        )
        self.assertTrue((np.diff(tip[8 * STEPS :, 1], n=2) < 0.0).all())

    def test_single_registration(self):
        tr = {
            ("Hips", "translation"): np.zeros((2, 3)),
            ("Staff", "translation"): np.zeros((2, 3)),
        }
        base = np.array([-1.0, -2.0])
        stance.register(tr, base, 40.0)
        shift = tr[stance.ORIGIN, "translation"]
        np.testing.assert_allclose(shift[:, 1] * 40.0, -base)
        np.testing.assert_allclose(tr["Hips", "translation"], 100.0 * shift)
        np.testing.assert_allclose(tr["Staff", "translation"], shift)
        with self.assertRaises(ValueError):
            stance.register(tr, base, 40.0)


@unittest.skipUnless(
    os.getenv("FOREST_WITHDRAW"), "Set FOREST_WITHDRAW to the exported GLB"
)
class WithdrawalExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["FOREST_WITHDRAW"])
        actor, doc = subset(cls.src, (PULL, LOAD))
        cls.actor = actor
        cls.px = prop_scale(actor, "RobinHood")
        clips = {c["name"]: c for c in doc["animations"]}
        c = clips[PULL]
        cls.extras = c["extras"]
        times, tr, cls.kind = read_tracks(actor, c)
        cls.times = times.ravel()
        curve = next(x for x in actor.a.animations if x.name == PULL)
        cls.curve, cls.tracks = curve, tr
        cls.w = world_matrices(actor, sample_tracks(actor, curve, tr, 2))
        _, ready, _ = read_tracks(actor, clips[LOAD])
        cls.ready = world_matrices(actor, ready)[0]

    def test_clock_and_shared_poses(self):
        w = self.w
        self.assertEqual(self.extras["actionDone"], 9)
        np.testing.assert_allclose(
            self.times[game_keys(self.extras, self.times)],
            [0.0, 0.08, 0.16, 0.32, 0.48, 0.60, 0.72, 0.92, 1.08, 1.16, 1.20],
            atol=1.0e-7,
        )
        np.testing.assert_allclose(w[0], w[8 * STEPS], atol=2.0e-6)
        np.testing.assert_allclose(w[2 * STEPS], w[6 * STEPS], atol=2.0e-6)
        active = w[-3, :, :3, :3].any(axis=(1, 2))
        np.testing.assert_allclose(w[-3, active], self.ready[active], atol=2.0e-6)
        np.testing.assert_allclose(w[-3], w[-1], atol=2.0e-6)

    def test_point_stays_in_sleeve(self):
        self.assertEqual(self.kind[arrow.ARROW, "scale"], "STEP")
        shaft = self.w[:, self.actor.names[arrow.ARROW]]
        event = 18 * STEPS
        self.assertTrue(shaft[:event, :3, :3].any(axis=(1, 2)).all())
        self.assertFalse(shaft[event:, :3, :3].any())
        w = self.w[: 10 * STEPS + 1 : 2]
        shoulder = pin(self.actor, w, self.px, CONTACT)
        m = w[:, self.actor.names[arrow.ARROW]]
        np.testing.assert_allclose(
            m[:, :3, 3] * self.px, shoulder + 1.3 * m[:, :3, 1], atol=1.0e-4
        )

    def test_foot_contact(self):
        actor = self.actor
        for side in stance.SOLES:
            ids = [actor.names[side + x] for x in ("Foot", "ToeBase")]
            mask = (actor.w * np.isin(np.asarray(actor.ids)[actor.j], ids)).sum(
                1
            ) > 0.55
            rows = skin_rows(actor, np.flatnonzero(mask))
            v = skin_batch(rows, self.w[:, actor.ids] @ actor.inv)
            sole = v[:, :, 1].min(1) * self.px
            self.assertLess(np.abs(sole).max(), 0.005, side)
            # Once the recoil ends the rear foot holds the same spot.
            if side == "Right":
                fixed = self.w[8 * STEPS :, ids[0], :3, 3][:, [0, 2]]
                self.assertLess(np.ptp(fixed, axis=0).max() * self.px, 0.004)

    @unittest.skipUnless(
        os.getenv("FOREST_WITHDRAW_DENSE"), "Enable the full triangle audit"
    )
    def test_clearance(self):
        for side in stance.SOLES:
            hand = HandClearance(self.actor, side)
            self.assertIsNone(hand.first_self_crossing(self.actor, self.w), side)
        count, _ = forest_contacts.check(self.src, samples=2, extraction_only=True)
        self.assertEqual(count, 2 * (9 * STEPS + 1))

    def test_passing_fingertips(self):
        # A fingertip can pass through the shaft in less than half an interval.
        a = self.actor
        hand = HandClearance(a, "Right")
        rows = skin_rows(a, hand.vertices)
        for start, end in [(223, 243), (344, 399)]:
            local = {k: v[start : end + 1] for k, v in self.tracks.items()}
            w = world_matrices(a, sample_tracks(a, self.curve, local, 8))
            glove = skin_batch(rows, w[:, a.ids] @ a.inv) * self.px
            for k, (m, v) in enumerate(zip(w, glove, strict=True)):
                shaft = arrow.geometry(a, m, self.px)
                basis = m[a.names[arrow.ARROW], :3, :3]
                self.assertFalse(
                    intersects(*shaft, basis, v, hand.glove), start + k / 8
                )

"""Check takeoff against a moving carrier, then check the solo airborne clips."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_flight as flight
import shoulder_jump as jump
import shoulder_ready as ready
from carrier_contacts import evaluate
from carryfit import subset
from forest_wait import check
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from mesh_contacts import intersects
from shoulder_stride import boot_ids
from shoulder_support import ANCHOR, RIDE
from skin import skin_frames
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices
from test_shoulder_climb import EquipmentChecks, selected

TICKS = {
    jump.UP: [0, 2, 5, 9, 11],
    jump.LONG: [0, 2, 5, 6, 7],
    flight.UP: [0, 2],
    flight.LONG: [0, 2, 4, 6, 8, 10],
}


class Timing(unittest.TestCase):
    def test_follow_both_shoulders(self):
        track = {("Hips", "translation"): np.arange(3 * ready.STEPS + 1)}
        john, _ = ready.traverse(
            track, np.array([0, 2, 5, 7, 8]) / 25, [0, 1, 2, 3, 3], ready.STEPS
        )
        for name in jump.ACTIONS:
            native = np.array(TICKS[name]) / 25
            times, u = jump.contact_clock(name, native)
            self.assertTrue(np.all(np.diff(times) > 0))
            self.assertTrue(np.all(np.diff(u) > 0))
            idx = np.searchsorted(u, np.arange(4))
            np.testing.assert_array_equal(times[idx], native[:-1])
            n = 61 if name == jump.UP else 51
            np.testing.assert_allclose(times[:n], john[:n], atol=1.0e-7)
        with self.assertRaises(ValueError):
            jump.contact_clock(jump.UP, np.array(TICKS[jump.LONG]) / 25)

    def test_authored_controls(self):
        data = jump.controls()
        for name in jump.ACTIONS:
            t, _ = jump.contact_clock(name, np.array(TICKS[name]) / 25)
            heel = np.array(data[name]["rightHeel"])
            np.testing.assert_array_equal(heel[[0, -1]], 0)
            self.assertLess(abs(heel).max(), 0.05)
            steps = np.asarray(data[name]["surface"])
            np.testing.assert_array_equal(steps[[0, -1], 0], [0, len(t) - 1])
            self.assertTrue(np.isin(np.diff(steps[:, 0]), [1, 2]).all())
            self.assertLess(abs(steps[:, 1:]).max(), 1.0)
            for side in ("Left", "Right"):
                self.assertEqual(np.shape(data[name]["legs"][side]), (4, 7))
        for group, n in [
            (data["flight"], 6),
            *((data[k]["tracks"], 3) for k in jump.ACTIONS),
        ]:
            for joint, v in group["rotation"].items():
                self.assertEqual(np.shape(v), (n, 4), joint)
                np.testing.assert_allclose(np.linalg.norm(v, axis=1), 1.0, atol=1.0e-6)
        with self.assertRaises(ValueError):
            jump.rows(data["flight"], {}, 6)
        with self.assertRaises(ValueError):
            flight.airborne(None, {}, flight.LONG, np.array([0.0, 0.08]))


def load(root, bank, names):
    actor, doc = subset(root / (bank + ".glb"), ())
    clips = {c["name"]: c for c in doc["animations"]}
    tracks = {name: read_tracks(actor, clips[name]) for name in names}
    frames = {}
    for name, (t, v, modes) in tracks.items():
        idx = game_keys(clips[name]["extras"], t)
        if name in TICKS:
            np.testing.assert_array_equal(
                t[idx], np.array(TICKS[name], dtype="<f4") / 25
            )
            if modes[jump.FLOOR] != "STEP" or ANCHOR not in v or v[jump.FLOOR].any():
                raise AssertionError(f"Incorrect jump markers for {name}")
        frames[name] = world_matrices(actor, {k: q[idx] for k, q in v.items()})
    return actor, prop_scale(actor, bank), tracks, frames


@unittest.skipUnless(
    os.getenv("SHOULDER_JUMP"), "set SHOULDER_JUMP to the fitted GLB directory"
)
class Export(EquipmentChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ["SHOULDER_JUMP"])
        cls.r, cls.px, cls.clips, cls.poses = load(root, "RobinHood", [RIDE, *TICKS])
        cls.j, cls.unit, helper, _ = load(root, "LittleJohn", [ready.RELEASE])
        cls.john = helper[ready.RELEASE]

    def test_joins(self):
        actor = self.r
        ids = [*actor.ids, actor.names["Staff"], actor.names["Quiver mount"]]

        def registered(m):
            local = m[ids].copy()
            local[:, :3, 3] -= m[actor.names[ORIGIN], :3, 3]
            return local

        for launch, air in jump.ACTIONS.items():
            first = self.poses[launch]
            np.testing.assert_array_equal(first[0], self.poses[RIDE][0])
            np.testing.assert_allclose(
                registered(first[-1]), registered(self.poses[air][0]), atol=1.0e-5
            )
        p = self.poses[jump.LONG]
        np.testing.assert_array_equal(
            registered(p[2]).astype("<f4"), registered(p[3]).astype("<f4")
        )
        np.testing.assert_array_equal(*self.poses[flight.UP])

    def test_takeoff(self):
        r, j = self.r, self.j
        sides = ("Left", "Right")
        gloves = {
            actor: [HandClearance(actor, s, forearm=True) for s in sides]
            for actor in (r, j)
        }
        feet = [
            selected(r, np.isin(np.arange(len(r.v)), boot_ids(r, s))) for s in sides
        ]
        for name in jump.ACTIONS:
            source = self.clips[name]
            carrier = self.john[0]
            t = np.union1d(source[0], carrier[carrier <= source[0][-1]])
            # The heel brushes the sloping collar during the first crouch.
            # Subdivide this short interval again to check the turn.
            extra = np.linspace(t[:6], t[1:7], 8, endpoint=False, axis=1)
            t = np.unique(np.r_[t, (t[1:] + t[:-1]) * 0.5, extra.ravel()])
            rider = evaluate(r, source, t)
            helper = np.diag([-1, 1, -1, 1]) @ evaluate(
                j, self.john, np.minimum(t, carrier[-1])
            )
            release = source[0][-jump.STEPS - 1]
            rows = zip(
                t,
                rider,
                helper,
                skin_frames(r, rider, self.px),
                skin_frames(j, helper, self.unit),
                strict=True,
            )
            for time, a, b, body, carrier in rows:
                with self.subTest(name=name, time=float(time)):
                    self.assertFalse(
                        intersects(body, r.faces, np.eye(3), carrier, j.faces)
                    )
                    for actor, skin, world in [(r, body, a), (j, carrier, b)]:
                        for glove in gloves[actor]:
                            self.assertIsNone(glove.first(skin, world))
                    if time <= release:
                        for side, foot in zip(sides, feet, strict=True):
                            # Use the same distance tolerance on the sloping
                            # shoulder as on its flat top.
                            down = [0, 0.09, 0]
                            if side == "Right" and time < source[0][11]:
                                down = [-0.041, 0.08, 0]
                            self.assertTrue(
                                intersects(
                                    body - down,
                                    foot,
                                    np.eye(3),
                                    carrier,
                                    j.faces,
                                )
                            )
                    self.equipment(a, b, body, carrier)

    def test_first_stride_past_the_carrier(self):
        # A horizontal jump line and a vertical reach in the paired viewer.
        # Neither staff should sweep through the other once the boots are clear.
        a = self.r.names[ORIGIN]
        for name, air in jump.ACTIONS.items():
            end = self.poses[name][-1, a, :3, 3]
            start = self.poses[air][0, a, :3, 3]
            velocity = [0, 375, 0] if air == flight.UP else [0, 0, 200]
            clock = self.clips[air][0]
            t = np.linspace(0, clock[-1], round(clock[-1] * 250) + 1)
            rider = evaluate(self.r, self.clips[air], t)
            shift = end - start + np.outer(t, velocity) / self.px
            rider[:, :, :3, 3] += shift[:, None, :]
            helper = np.diag([-1, 1, -1, 1]) @ evaluate(
                self.j,
                self.john,
                np.minimum(t + self.clips[name][0][-1], self.john[0][-1]),
            )
            rows = zip(
                t,
                rider,
                helper,
                skin_frames(self.r, rider, self.px),
                skin_frames(self.j, helper, self.unit),
                strict=True,
            )
            for time, w, v, body, carrier in rows:
                with self.subTest(name=name, time=float(time)):
                    self.assertFalse(
                        intersects(body, self.r.faces, np.eye(3), carrier, self.j.faces)
                    )
                    self.equipment(w, v, body, carrier)

    def test_airborne(self):
        r = self.r
        gloves = [HandClearance(r, s, forearm=True) for s in ("Left", "Right")]
        for name in (flight.UP, flight.LONG):
            source = self.clips[name]
            t = source[0]
            if name == flight.LONG:
                world = world_matrices(r, source[1])
                center = flight.center_of_mass(r, world, bow=False)
                fit = np.polyfit(t, center, 2)
                np.testing.assert_allclose(2 * fit[0], [0.0, -9.81, 0.0], atol=0.002)
                self.assertLess(
                    np.ptp(center[:, [0, 2]], axis=0).max() * self.px, 0.001
                )
            w = evaluate(r, source, np.sort(np.r_[t, (t[1:] + t[:-1]) / 2]))
            for k, (world, body) in enumerate(
                zip(w, skin_frames(r, w, self.px), strict=True)
            ):
                with self.subTest(name=name, sample=k):
                    self.assertGreater(body[:, 1].min(), 0.0)
                    for glove in gloves:
                        self.assertIsNone(glove.first(body, world))
                    gap, hits = check(r, world, self.px, body)
                    self.assertFalse(hits)
                    self.assertLess(gap, 0.0001)

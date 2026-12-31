"""Check the running support phases, toe rolls and handoff to walking."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_gait as gait
from carryfit import subset
from forest_flight import center_of_mass
from forest_pack import RUN, SLOWER, WALK
from guard_restore_playback import read_tracks
from halberd import prop_scale
from mesh_contacts import intersects
from skin import skin_batch, skin_rows
from stock_playback import sample_tracks, world_matrices


class Controls(unittest.TestCase):
    def test_motion_requires_matching_travel_and_subframes(self):
        extra = {"loop": True, "frames": [[0, 7, 0] for _ in range(16)]}
        t = np.arange(65, dtype=float) / 100
        gait.check_clock(RUN, extra, t)
        changed = t.copy()
        changed[2] += 0.003
        with self.assertRaises(ValueError):
            gait.check_clock(RUN, extra, changed)
        extra["frames"][4][1] = 6
        with self.assertRaises(ValueError):
            gait.check_clock(RUN, extra, t)

    def test_clocks(self):
        data = gait.controls()
        run = gait.rows(RUN, data[RUN])
        slower = gait.rows(SLOWER, data[SLOWER])
        self.assertEqual(run.shape, (65, 22))
        self.assertEqual(slower.shape, (22, 22))
        np.testing.assert_array_equal(run[-1], run[0])
        np.testing.assert_array_equal(slower[-2], slower[-1])
        for column in (13, 21):
            self.assertGreater(run[:, column].max(), 15)
            self.assertLess(run[:, column].max(), 24)
            self.assertGreaterEqual(run[:, column].min(), 0)

    def test_reject_reordered_or_missing_samples(self):
        data = gait.controls()[RUN]
        for table in (data[1:], data[::-1]):
            with self.assertRaises(ValueError):
                gait.rows(RUN, table)
        data[8][1][0] = np.nan
        with self.assertRaises(ValueError):
            gait.rows(RUN, data)


@unittest.skipUnless(os.getenv("FOREST_GAIT"), "Set FOREST_GAIT to the running preview")
class Running(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["FOREST_GAIT"]), (RUN, SLOWER, WALK))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.step = 4
        cls.w = {}
        cls.clock = {}
        clips = {c.name: c for c in a.a.animations}
        for c in doc["animations"]:
            name = c["name"]
            if name not in (RUN, SLOWER, WALK):
                continue
            t, tracks, _ = read_tracks(a, c)
            if name in (RUN, SLOWER):
                gait.check_clock(name, c["extras"], t)
            cls.clock[name] = t
            dense = sample_tracks(a, clips[name], tracks, cls.step)
            cls.w[name] = world_matrices(a, dense)
        cls.owner = np.asarray(a.ids)[a.j[np.arange(len(a.j)), np.argmax(a.w, axis=1)]]

    def test_handoffs(self):
        r, s = self.w[RUN], self.w[SLOWER]
        np.testing.assert_allclose(r[0], r[-1], atol=2e-6)
        np.testing.assert_allclose(r[0], s[0], atol=2e-6)
        np.testing.assert_allclose(s[-1], s[-1 - self.step], atol=2e-6)
        np.testing.assert_allclose(s[-1], self.w[WALK][0], atol=2e-6)
        np.testing.assert_allclose(self.clock[RUN], np.arange(65) * 0.01, atol=1e-7)

    def test_flight_and_support(self):
        t = self.clock[RUN].astype(float)
        ctr = self.px * center_of_mass(self.actor, self.w[RUN][:: self.step])
        # Include the airborne loop seam in the finite differences.
        accel = np.diff(np.vstack([ctr[-2], ctr]), n=2, axis=0) / self.px / 0.01**2
        phase = np.arange(len(t) - 1) % 32
        flight = (phase < 18) | (phase > 30)
        free = np.tile([0.0, -9.81, 0.0], (flight.sum(), 1))
        np.testing.assert_allclose(accel[flight], free, atol=0.07)
        self.assertGreater(accel[:, 1].min(), -9.9)
        self.assertLess(accel[:, 1].max(), 38)
        # Both clips start at the same airborne pose and separate on landing.
        decel = center_of_mass(self.actor, self.w[SLOWER][:: self.step])
        idx = np.rint(self.clock[SLOWER][:9] * 100).astype(int)
        np.testing.assert_allclose(decel[:9] * self.px, ctr[idx], atol=0.001)

    def sole(self, name, side):
        a = self.actor
        ids = [a.names[side + part] for part in ("Foot", "ToeBase")]
        rows = skin_rows(a, np.flatnonzero(np.isin(self.owner, ids)))
        return self.px * skin_batch(rows, self.w[name][:, a.ids] @ a.inv)

    def test_roll_and_clearance(self):
        for side, start in (("Left", 50), ("Right", 18)):
            v = self.sole(RUN, side)
            y = v[:, :, 1].min(axis=1)
            t = np.arange(len(v)) / self.step
            plant = (t >= start) & (t <= start + 12)
            self.assertLess(abs(y[plant]).max(), 0.05, side)
            self.assertGreater(y[:: self.step][~plant[:: self.step]].min(), 0.05, side)
            # Follow the same patch of leather between adjacent samples. The
            # active patch changes as the boot rolls from heel to toe.
            p = v[plant][:: self.step].copy()
            p[:, :, 2] += np.arange(len(p))[:, None] * (7.0 / 4.0)
            idx = np.argmin(p[1:, :, 1] + p[:-1, :, 1], axis=1)
            shift = np.diff(p, axis=0)[np.arange(len(idx)), idx]
            slip = np.linalg.norm(shift[:, [0, 2]], axis=1)
            self.assertLess(slip.sum(), 0.025, side)
            slow = self.sole(SLOWER, side)[:, :, 1].min(axis=1)
            self.assertGreater(slow.min(), -0.07, side)

    def test_boots_clear_opposite_leg(self):
        a = self.actor
        legs = []
        for side in gait.SIDES:
            ids = [a.names[side + part] for part in ("Leg", "Foot", "ToeBase")]
            ok = np.isin(self.owner, ids)
            f = a.faces[ok[a.faces].all(axis=1)]
            rows, faces = np.unique(f.ravel(), return_inverse=True)
            legs.append((skin_rows(a, rows), faces.reshape(-1, 3)))
        for name in (RUN, SLOWER):
            for k, w in enumerate(self.w[name]):
                m = (w[a.ids] @ a.inv)[None]
                left, right = [
                    (skin_batch(rows, m)[0] * self.px, faces) for rows, faces in legs
                ]
                self.assertFalse(intersects(*left, np.eye(3), *right), (name, k))


if __name__ == "__main__":
    unittest.main()

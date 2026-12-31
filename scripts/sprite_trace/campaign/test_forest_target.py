"""Audit Robin's practice strike at native times and between exported keys."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_target as target
from carryfit import subset
from forest_flight import center_of_mass
from guard_restore_playback import read_tracks
from leg_posture import orientation
from sprite_clock import game_keys
from test_forest_relax import CombatMotion, check_clearance, winding


class TargetControls(unittest.TestCase):
    def test_strike_clock(self):
        frames = [[n - 1, 0, 0] for n in (2, 3, 2, 3, 2, 2, 2)]
        source = {"actionId": 139, "actionDone": 4, "frames": frames, "loop": False}
        target.check_clock(source)
        for key, value in (
            ("loop", True),
            ("actionDone", 3),
            ("actionId", 138),
            ("frames", frames[:-1]),
        ):
            with self.assertRaises(ValueError):
                target.check_clock({**source, key: value})
        frames[1][1] = 3
        with self.assertRaises(ValueError):
            target.check_clock(source)

    def test_recovery_keeps_cues_and_never_reverses(self):
        samples = np.linspace(0, 14, 1401)
        phase = target.recovery(samples)
        np.testing.assert_array_equal(target.recovery(target.TICKS), target.TICKS)
        self.assertGreater(np.diff(phase).min(), 0)
        self.assertLess(np.abs(phase - samples).max(), 0.1)

    def test_curve_repeats_and_rejects_bad_handles(self):
        data = target.controls()
        phase = target.TICKS[:-1].astype(float)
        origin, hip, staff, angles, knees, heel = target.curves(data, phase)
        for values in (origin, hip, staff, *angles.values(), knees, heel):
            np.testing.assert_allclose(
                values[[0, 1, 3]], values[[6, 5, 4]], atol=1.0e-6
            )
        for key, value in (
            ("staff", data["staff"][:-1]),
            ("swing", data["swing"][::-1]),
            ("heel", [0, 0, np.nan, 0]),
        ):
            with self.assertRaises(ValueError):
                target.curves({**data, key: value}, phase)


@unittest.skipUnless(os.getenv("FOREST_TARGET"), "Set FOREST_TARGET to the strike GLB")
class TargetPlayback(CombatMotion, unittest.TestCase):
    variable = "FOREST_TARGET"
    actions = (target.NAME,)

    @unittest.skipUnless(
        os.getenv("FOREST_BEFORE_TARGET"),
        "Set FOREST_BEFORE_TARGET to compare the input rig",
    )
    def test_previous_actions_and_mesh(self):
        old, doc = subset(Path(os.environ["FOREST_BEFORE_TARGET"]), ())
        for name in ("v", "j", "w", "faces", "inv"):
            np.testing.assert_array_equal(getattr(old, name), getattr(self.actor, name))
        self.assertEqual(
            list(self.clips), [c["name"] for c in doc["animations"]] + [target.NAME]
        )
        for before in doc["animations"]:
            name = before["name"]
            after = self.clips[name]
            self.assertEqual(before["extras"], after["extras"], name)
            times, src, mode = read_tracks(old, before)
            t, tr, m = read_tracks(self.actor, after)
            np.testing.assert_array_equal(t, times)
            self.assertEqual(m, mode)
            self.assertEqual(tr.keys(), src.keys())
            for key, values in src.items():
                np.testing.assert_array_equal(values, tr[key], err_msg=f"{name} {key}")

    def test_original_event_and_repeated_poses(self):
        clip = self.clips[target.NAME]
        target.check_clock(clip["extras"])
        times, _, mode = read_tracks(self.actor, clip)
        self.assertEqual(set(mode.values()), {"LINEAR"})
        ix = game_keys(clip["extras"], times)
        np.testing.assert_array_equal(times[ix], (target.TICKS / 25).astype("<f4"))
        w = self.poses[target.NAME]
        native = w[ix * self.samples]
        np.testing.assert_allclose(
            native[[0, 1, 3, 0]], native[[6, 5, 4, 7]], atol=2.0e-6
        )
        np.testing.assert_allclose(
            w[ix[6] * self.samples :],
            np.broadcast_to(w[0], w[ix[6] * self.samples :].shape),
            atol=2.0e-6,
        )

    def test_staff_follows_the_four_measured_lines(self):
        # Centers and signed unit axes triangulated across the 16 facings.
        expected = np.array(
            [
                [5.07781, 35.94092, 7.68983, 0.31795, -0.11004, -0.94170],
                [8.43088, 34.40424, -1.04362, 0.12665, 0.59851, -0.79104],
                [5.83943, 25.84554, 9.38459, 0.15352, 0.58492, -0.79643],
                [4.96987, 20.59233, 21.93044, 0.20034, 0.60758, -0.76857],
            ]
        )
        indices = np.searchsorted(self.clock[target.NAME], target.TICKS[:4] / 25 - 1e-5)
        w = self.poses[target.NAME][indices]
        pole = w[:, self.actor.names["Staff"]]
        center = (
            pole[:, :3, 3] - w[:, self.actor.names["SpriteOrigin"], :3, 3]
        ) * self.px
        axis = orientation(pole)[:, :, 1]
        for distance in (-35, 35):
            gap = center - expected[:, :3] + distance * (axis - expected[:, 3:])
            self.assertLess(np.linalg.norm(gap, axis=1).max(), 0.6)

    def test_two_handed_contact_and_bow(self):
        a = self.actor
        w = self.poses[target.NAME]
        staff = w[:, a.names["Staff"]]
        axis = orientation(staff)[:, :, 1]
        for side in ("Left", "Right"):
            grip = w[:, a.names[side + "Grasp"], :3, 3]
            d = (grip - staff[:, :3, 3]) * self.px
            self.assertLess(np.linalg.norm(np.cross(d, axis), axis=1).max(), 0.03, side)
            station = (d * axis).sum(1)
            lo, hi = (15, 20) if side == "Left" else (-5, 1)
            self.assertGreater(station.min(), lo)
            self.assertLess(station.max(), hi)
        bow = w[:, a.names["Bow"]]
        knots = []
        for name, sign in (("Top string", 1), ("Bottom string", -1)):
            string = w[:, a.names[name]]
            end = (string[:, :3, 3] - bow[:, :3, 3]) * self.px
            offset = end + 8.19 * bow[:, :3, 2] - sign * 21.42 * bow[:, :3, 1]
            self.assertLess(np.linalg.norm(offset, axis=1).max(), 0.025)
            knots.append(end + 63 * string[:, :3, 1])
        self.assertLess(np.linalg.norm(knots[0] - knots[1], axis=1).max(), 0.035)
        np.testing.assert_array_equal(winding(a, w, self.px), 0)

    def test_balance(self):
        w = self.poses[target.NAME]
        times = self.clock[target.NAME][:: self.samples]
        center = center_of_mass(self.actor, w[:: self.samples])
        dt = np.diff(times)
        v = np.diff(center, axis=0) / dt[:, None]
        accel = 2 * np.diff(v, axis=0) / (dt[1:] + dt[:-1])[:, None]
        self.assertGreater(accel[:, 1].min(), -9.81)
        self.assertLess(accel[:, 1].max(), 20)
        normal = 9.81 + accel[:, 1]
        self.assertLess((np.linalg.norm(accel[:, [0, 2]], axis=1) / normal).max(), 1.08)
        boot = w[:, self.actor.names["RightFoot"], :3, 3]
        self.assertLess(np.max(np.ptp(boot, axis=0)) * self.px, 0.002)

    def test_clearance(self):
        check_clearance(self, self.actor, self.px, self.poses)


if __name__ == "__main__":
    unittest.main()

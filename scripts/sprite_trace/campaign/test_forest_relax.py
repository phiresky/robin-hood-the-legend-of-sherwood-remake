"""Exercise the joined staff poses, both clocks and playback on the exported skin."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_relax as staff
import forest_stage
from carryfit import subset
from forest_sling import quiver
from forest_wait import IDLE, fixed_quiver
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from mesh_contacts import intersects
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


def winding(a, w, px):
    """Count turns of the strung bow around the staff's longitudinal axis."""
    bow = w[:, a.names["Bow"]]
    knot = w[:, a.names["Top string"]]
    staff = w[:, a.names["Staff"]]
    axis = staff[:, :3, 1]
    y = np.linspace(-21.42, 21.42, 66)
    arc = np.column_stack([np.zeros_like(y), y, -8.19 * (y / 21.42) ** 2])
    points = arc @ bow[:, :3, :3].transpose(0, 2, 1) + px * bow[:, None, :3, 3]
    tie = px * knot[:, :3, 3] + 63 * knot[:, :3, 1]
    ring = np.concatenate([points, tie[:, None], points[:, :1]], axis=1)
    radial = np.cross(ring - px * staff[:, None, :3, 3], axis[:, None])
    lo, hi = radial[:, :-1], radial[:, 1:]
    angle = np.arctan2((np.cross(lo, hi) * axis[:, None]).sum(2), (lo * hi).sum(2))
    return np.rint(angle.sum(1) / (2 * np.pi)).astype(int)


class SampledMotion:
    """Interpolate exported tracks using the viewer's playback intervals."""

    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ[cls.variable]), tuple(cls.actions))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        by_name = {c.name: c for c in a.a.animations}
        cls.poses = {}
        cls.clock = {}
        cls.samples = 4
        for name in cls.actions:
            times, tracks, _ = read_tracks(a, cls.clips[name])
            values = sample_tracks(a, by_name[name], tracks, cls.samples)
            w = world_matrices(a, values)
            cls.poses[name] = w
            cls.clock[name] = np.interp(
                np.arange(len(w)) / cls.samples, np.arange(len(times)), times
            )


class CombatMotion(SampledMotion):
    """Check ankle angles relative to the starting guard."""

    def test_ankles(self):
        _, ref, _ = read_tracks(self.actor, self.clips[staff.DRAW])
        for side in ("Right", "Left"):
            key = (side + "Foot", "rotation")
            base = Rotation.from_quat(ref[key][0])
            for name in self.actions:
                _, tr, _ = read_tracks(self.actor, self.clips[name])
                angles = (Rotation.from_quat(tr[key]) * base.inv()).magnitude()
                self.assertLess(np.degrees(angles).max(), 44, (name, side))


class StaffClock(unittest.TestCase):
    def test_idle_joins_and_event_times(self):
        for name, ticks in (
            (staff.REST, [7, 3, 3, 16, 5, 5]),
            (staff.LOOK, [36, 3, 16, 3, 3, 3, 16, 3]),
            (staff.RETURN, [1, 2, 2, 1, 1]),
            (staff.DRAW, [1, 4, 2, 3, 4, 2, 1]),
        ):
            timeline = np.r_[0, np.cumsum(ticks) / 25].astype("<f4")
            distance = np.linspace(0.05, 1, staff.END)
            times, lo, hi, u = staff.clock(name, timeline, distance)
            ids = game_keys({"frames": [[v - 1] for v in ticks]}, times)
            np.testing.assert_array_equal(times[ids], timeline)
            np.testing.assert_array_equal(lo[ids], staff.ORDER[name])
            np.testing.assert_array_equal(u[ids], 0)
            self.assertTrue(np.all(hi < staff.COUNT))
            if name == staff.LOOK:
                self.assertGreater(times[1], 1.2)
                self.assertEqual(lo[1], lo[0])

    def test_calibration(self):
        data = staff.controls()
        self.assertEqual(len(data["body"]), 12)
        for k, size in [
            ("hips", 3),
            ("origin", 3),
            ("staff", 7),
            ("bow", 10),
            ("quiver", 10),
        ]:
            staff.rows(data[k], staff.END + 1, size)
        for side in ("Left", "Right"):
            staff.rows(data[side]["arm"], staff.COUNT, 16)
        with self.assertRaises(ValueError):
            staff.rows(data["staff"][:-1], staff.END + 1, 7)
        with self.assertRaises(ValueError):
            staff.clock(staff.DRAW, np.arange(7), np.ones(staff.END))

    def test_continuous_sign_and_exact_exit(self):
        q = np.array([[0, 0, 0, 1.0], [0, 0, -0.8, -0.6], [0, 0, 0.96, 0.28]])
        result = forest_stage.samples(q, "rotation", 3)
        np.testing.assert_allclose(result[1], -q[1])
        np.testing.assert_allclose(result[-1], q[-1])
        with self.assertRaises(ValueError):
            forest_stage.samples(2 * q, "rotation", 3)
        with self.assertRaises(ValueError):
            forest_stage.samples(q * 1.0001, "rotation", 3, copied=slice(1))


@unittest.skipUnless(
    os.getenv("FOREST_RELAX"), "Set FOREST_RELAX to the articulated GLB"
)
class StaffPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["FOREST_RELAX"]), tuple(staff.ORDER))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.poses = {}
        cls.samples = 4
        by_name = {c.name: c for c in a.a.animations}
        for name in staff.ORDER:
            _, tr, _ = read_tracks(a, cls.clips[name])
            values = sample_tracks(a, by_name[name], tr, cls.samples)
            cls.poses[name] = world_matrices(a, values)
        cls.draw = cls.poses[staff.DRAW]

    def test_shared_poses(self):
        a = self.actor
        _, idle, _ = read_tracks(a, self.clips[IDLE])
        joined = {0: world_matrices(a, idle)[0]}
        for name, order in staff.ORDER.items():
            c = self.clips[name]
            self.assertEqual(c["extras"]["loop"], name == staff.REST)
            times = a.get(c["samplers"][0]["input"])
            ids = game_keys(c["extras"], times)
            for i, pose in zip(ids, order, strict=True):
                x = self.poses[name][i * self.samples]
                np.testing.assert_allclose(x, joined.setdefault(pose, x), atol=2e-6)
        reverse = self.poses[staff.RETURN][::-1]
        np.testing.assert_allclose(reverse, self.draw[: len(reverse)], atol=2e-6)
        self.assertEqual(self.clips[staff.RETURN]["extras"]["actionDone"], 4)
        self.assertEqual(self.clips[staff.DRAW]["extras"]["actionDone"], 6)

    def test_handoff_and_step(self):
        a = self.actor
        w = self.draw
        phase = np.arange(len(w)) / (staff.STEPS * self.samples)
        pole = w[:, a.names["Staff"]]
        axis = pole[:, :3, 1]
        np.testing.assert_allclose(np.linalg.norm(axis, axis=1), 1.0, atol=1e-6)
        self.assertGreater(np.min((axis[:-1] * axis[1:]).sum(1)), 0.99)
        for side, held in (
            ("Right", (phase >= 0.87) & (phase <= 4.19)),
            ("Left", phase >= 3.87),
        ):
            delta = (w[:, a.names[side + "Grasp"], :3, 3] - pole[:, :3, 3]) * self.px
            self.assertLess(
                np.linalg.norm(np.cross(delta, axis), axis=1)[held].max(), 0.10
            )
            self.assertLess(abs((delta * axis).sum(1)[held]).max(), 18.0)
        right = w[:, a.names["RightFoot"], :3, 3] * self.px
        left = w[:, a.names["LeftFoot"], :3, 3] * self.px
        self.assertLess(np.ptp(right[:, [0, 2]], axis=0).max(), 0.002)
        self.assertGreater(np.ptp(left[:, 1]), 1.0)
        np.testing.assert_allclose(
            (left[-1] - left[0])[[0, 2]], [2.84, -2.74], atol=0.01
        )
        case = w[:, a.names["Quiver mount"], :3, 3]
        sleeve = w[:, a.names[staff.CLASP], :3, 3]
        shift = np.linalg.norm(case - sleeve, axis=1) * self.px
        self.assertGreater(shift.max(), 5.0)
        self.assertLess(shift[phase >= 2.6].max(), 1.0e-5)

    def test_bow_join(self):
        a = self.actor
        for name, w in self.poses.items():
            np.testing.assert_array_equal(winding(a, w, self.px), 0, err_msg=name)
        b = self.draw[:, a.names["Bow"]]
        ends = []
        for sign, n in ((1, "Top string"), (-1, "Bottom string")):
            cord = self.draw[:, a.names[n]]
            tip = (
                b[:, :3, 3] * self.px + sign * 21.42 * b[:, :3, 1] - 8.19 * b[:, :3, 2]
            )
            origin = cord[:, :3, 3] * self.px
            self.assertLess(np.linalg.norm(origin - tip, axis=1).max(), 0.012)
            ends.append(origin + 63 * cord[:, :3, 1])
        self.assertLess(np.linalg.norm(ends[0] - ends[1], axis=1).max(), 0.015)

    @unittest.skipUnless(os.getenv("FOREST_RELAX_DENSE"), "Enable triangle contacts")
    def test_triangles(self):
        # Return is exactly the same sampled curve in reverse.
        poses = {
            name: self.poses[name] for name in (staff.DRAW, staff.LOOK, staff.REST)
        }
        check_clearance(self, self.actor, self.px, poses)


def check_clearance(test, a, px, poses, *, airborne=None):
    """Check all moving equipment against the final skinned triangles."""
    arms = [HandClearance(a, s, forearm=True) for s in ("Left", "Right")]
    for name, w in poses.items():
        for side in ("Left", "Right"):
            hit = HandClearance(a, side).first_self_crossing(a, w)
            test.assertIsNone(hit, (name, side, hit))
        for i, (m, v) in enumerate(zip(w, skin_frames(a, w, px), strict=True)):
            here = (name, i)
            height = v[:, 1].min()
            test.assertGreater(height, -0.002, here)
            if airborne is None or not airborne(name, i):
                test.assertLess(height, 0.002, here)
            for arm in arms:
                test.assertIsNone(arm.first(v, m), here)
            shaft = check_equipment(test, a, m, px, v, here)
            test.assertGreater(shaft[0][:, 1].min(), -0.001, here)


def check_equipment(test, a, m, px, v, here):
    """Test equipment on a single skinned sample, including suspended poses."""
    q, f = quiver(a, m, px)
    body, gap = fixed_quiver(q, f, v)
    test.assertLess(gap, 0.0001, here)
    test.assertFalse(intersects(q, body, np.eye(3), v, a.faces), here)
    shaft = prop(a, m, "Staff", px)
    for node in ("Bow", "Top string", "Bottom string", "Staff"):
        geom = prop(a, m, node, px)
        axes = m[a.names[node], :3, :3]
        frame = axes / np.linalg.norm(axes, axis=0)
        test.assertFalse(intersects(*geom, frame, v, a.faces), (here, node, "body"))
        test.assertFalse(intersects(*geom, frame, q, f), (here, node, "case"))
        if node != "Staff":
            test.assertFalse(intersects(*geom, frame, *shaft), (here, node, "staff"))
    return shaft


if __name__ == "__main__":
    unittest.main()

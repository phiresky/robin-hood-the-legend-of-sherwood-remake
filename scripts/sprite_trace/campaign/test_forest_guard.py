"""Exercise common staff poses and the overhead return on the exported skin."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import forest_guard as guard
import forest_relax as staff
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices
from test_forest_relax import check_clearance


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


class GuardPaths(unittest.TestCase):
    def test_controls(self):
        data = guard.controls()
        n = guard.COUNT - guard.PICKUP - 1
        self.assertEqual(len(data["body"]), 12)
        for q in data["body"].values():
            staff.rows(q, n, 4)
        for k, size in (
            ("hips", 3),
            ("origin", 3),
            ("staff", 7),
            ("bow", 10),
            ("quiver", 10),
            ("Right", 18),
            ("Left", 18),
        ):
            staff.rows(data[k], n, size)

    def test_breathing_clock(self):
        waits = [7, 4, 4, 13, 5, 5]
        native = np.r_[0, np.cumsum(waits)] / 25
        key = ("Hips", "translation")
        track = np.arange(guard.COUNT, dtype=float)[:, None]
        times, values = guard.breathe({key: track}, native)
        ids = game_keys({"frames": [[v - 1] for v in waits]}, times)
        np.testing.assert_array_equal(values[key][ids, 0], guard.ORDER[guard.GUARD])
        np.testing.assert_array_equal(times[ids], native.astype("<f4"))
        with self.assertRaises(ValueError):
            guard.breathe({key: track}, native[:-1])

    def test_threaded_shaft(self):
        fixture = SimpleNamespace(names={"Bow": 0, "Top string": 1, "Staff": 2})
        w = np.broadcast_to(np.eye(4), (2, 3, 4, 4)).copy()
        w[:, 1, :3, 3] = [0, -63, -8.19]
        w[:, 2, :3, 1] = [1, 0, 0]
        w[:, 2, :3, 3] = [[0, 0, -3], [0, 0, -10]]
        np.testing.assert_array_equal(abs(winding(fixture, w, 1)), [1, 0])


@unittest.skipUnless(os.getenv("FOREST_GUARD"), "Set FOREST_GUARD to the combat GLB")
class GuardPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["FOREST_GUARD"]), tuple(guard.ORDER))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.poses = {}
        cls.samples = 4
        by_name = {c.name: c for c in a.a.animations}
        for name in guard.ORDER:
            _, tr, _ = read_tracks(a, cls.clips[name])
            values = sample_tracks(a, by_name[name], tr, cls.samples)
            cls.poses[name] = world_matrices(a, values)

    def test_joins(self):
        a = self.actor
        _, tr, _ = read_tracks(a, self.clips[staff.DRAW])
        draw = world_matrices(a, tr)
        raised = self.poses[guard.RAISE][:: self.samples]
        np.testing.assert_allclose(
            raised[: guard.PICKUP + 1], draw[: guard.PICKUP + 1], atol=2e-6
        )
        np.testing.assert_allclose(
            self.poses[guard.LOWER][: 16 * self.samples + 1],
            self.poses[guard.RAISE][96 * self.samples : 80 * self.samples - 1 : -1],
            atol=2e-6,
        )
        joined = {0: draw[0]}
        for name, order in guard.ORDER.items():
            c = self.clips[name]
            self.assertEqual(c["extras"]["loop"], name == guard.GUARD)
            self.assertEqual(c["extras"]["actionDone"], len(order) - 2)
            times = a.get(c["samplers"][0]["input"])
            ids = game_keys(c["extras"], times)
            for i, pose in zip(ids, order, strict=True):
                x = self.poses[name][i * self.samples]
                np.testing.assert_allclose(x, joined.setdefault(pose, x), atol=2e-6)

    def test_exact_local_tracks(self):
        # Compare float32 channels before world matrix reconstruction.
        # Opposite quaternion hemispheres describe the same rotation.
        _, base, _ = read_tracks(self.actor, self.clips[staff.DRAW])
        known = {i: {k: v[i] for k, v in base.items()} for i in range(guard.PICKUP + 1)}
        for name, order in guard.ORDER.items():
            clip = self.clips[name]
            times, tr, _ = read_tracks(self.actor, clip)
            for i, pose in zip(game_keys(clip["extras"], times), order, strict=True):
                current = {k: v[i] for k, v in tr.items()}
                reference = known.setdefault(pose, current)
                self.assertEqual(current.keys(), reference.keys())
                for k, v in current.items():
                    if k[1] == "rotation" and v @ reference[k] < 0:
                        v = -v
                    np.testing.assert_array_equal(
                        v, reference[k], err_msg=f"{name} frame {i} {k}"
                    )

    def test_handoff(self):
        for name, w in self.poses.items():
            index = np.arange(len(w)) / self.samples
            if name == guard.RAISE:
                right, left = index >= 14, index >= 94
            elif name == guard.LOWER:
                right = (index <= 51) | ((index >= 94) & (index <= 103))
                left = (index <= 2) | ((index >= 44) & (index <= 99))
            else:
                right = left = np.ones(len(w), dtype=bool)
            shaft = w[:, self.actor.names["Staff"]]
            axis = shaft[:, :3, 1]
            np.testing.assert_allclose(np.linalg.norm(axis, axis=1), 1.0, atol=1e-6)
            self.assertGreater((axis[:-1] * axis[1:]).sum(1).min(), 0.99)
            for side, held in (("Left", left), ("Right", right)):
                palm = w[:, self.actor.names[side + "Grasp"], :3, 3]
                delta = (palm - shaft[:, :3, 3]) * self.px
                gap = np.linalg.norm(np.cross(delta, axis), axis=1)[held]
                self.assertLess(gap.max(), 0.10, (name, side))
                self.assertLess(abs((delta * axis).sum(1)[held]).max(), 23.0)

    def test_planted_boot(self):
        # Check the ankle in world space before subtracting the sprite origin.
        for name, side, start, end in (
            (guard.RAISE, "Left", 48, 72),
            (guard.RAISE, "Right", 72, 97),
            (guard.LOWER, "Right", 0, 31),
            (guard.LOWER, "Left", 31, 96),
            (guard.LOWER, "Right", 48, 129),
        ):
            frames = slice(start * self.samples, end * self.samples + 1)
            ankle = self.poses[name][frames, self.actor.names[side + "Foot"]]
            slide = np.ptp(ankle[:, [0, 2], 3] * self.px, axis=0)
            self.assertLess(slide.max(), 0.002, (name, side))

    def test_string_clearance(self):
        a = self.actor
        for name, w in self.poses.items():
            np.testing.assert_array_equal(winding(a, w, self.px), 0, err_msg=name)
            b = w[:, a.names["Bow"]]
            ends = []
            for sign, node in ((1, "Top string"), (-1, "Bottom string")):
                cord = w[:, a.names[node]]
                tip = (
                    b[:, :3, 3] * self.px
                    + sign * 21.42 * b[:, :3, 1]
                    - 8.19 * b[:, :3, 2]
                )
                origin = cord[:, :3, 3] * self.px
                self.assertLess(np.linalg.norm(origin - tip, axis=1).max(), 0.012)
                ends.append(origin + 63 * cord[:, :3, 1])
            self.assertLess(np.linalg.norm(ends[0] - ends[1], axis=1).max(), 0.015)

    @unittest.skipUnless(os.getenv("FOREST_GUARD_DENSE"), "Enable triangle contacts")
    def test_triangles(self):
        check_clearance(self, self.actor, self.px, self.poses)


if __name__ == "__main__":
    unittest.main()

"""Playback checks for the staff block and low parry jump."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_guard as guard
import forest_parry as parry
import forest_relax as staff
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices
from test_forest_relax import check_clearance, winding


def center_of_mass(a, w):
    """Approximate the moving mass with the body segments and equipment."""
    center = np.zeros((len(w), 3))
    total = 0

    def add(part, weight, other=None):
        nonlocal center, total
        p = w[:, a.names[part], :3, 3]
        if other is not None:
            p = (p + w[:, a.names[other], :3, 3]) / 2
        center += weight * p
        total += weight

    add("Hips", 14)
    add("Hips", 24, "Spine")
    add("Spine", 9, "neck")
    add("Head", 8)
    for side in ("Right", "Left"):
        for start, end, weight in (
            ("UpLeg", "Leg", 10),
            ("Leg", "Foot", 4.4),
            ("Foot", "ToeBase", 1.45),
            ("Arm", "ForeArm", 2.8),
            ("ForeArm", "Hand", 1.65),
            ("Hand", "Grasp", 0.64),
        ):
            add(side + start, weight, side + end)
    add("Staff", 1.8)
    add("Bow", 1.1)
    add("Quiver mount", 1)
    return center / total


class BlockPath(unittest.TestCase):
    def test_coast(self):
        data = parry.controls()
        names = ("Hips", "SpriteOrigin", "Staff", "Quiver mount")
        tracks = {
            (name, "translation"): np.zeros((parry.COUNT + 2, 3)) for name in names
        }
        with self.assertRaises(ValueError):
            parry.coast(tracks, data["travel"], 0)
        parry.coast(tracks, data["travel"], 0.08)
        x = tracks["SpriteOrigin", "translation"]
        self.assertEqual(len(x), parry.LAND + 1)
        np.testing.assert_array_equal(x, tracks["Staff", "translation"])
        np.testing.assert_array_equal(x * 100, tracks["Hips", "translation"])
        np.testing.assert_array_equal(tracks["Quiver mount", "translation"], 0)
        np.testing.assert_allclose(
            x[parry.TUCK + parry.FLIGHT], data["travel"], atol=2e-6
        )

    def test_schedule(self):
        order = parry.ORDER
        self.assertEqual(order[parry.LEAVE][:-1], order[parry.ENTER][-2::-1])
        self.assertEqual(order[parry.LOW][0], order[parry.HIGH][0])
        data = parry.controls()
        for side in ("Left", "Right"):
            self.assertEqual(len(data["body"][side + "ToeBase"]), parry.COUNT)
            np.testing.assert_array_equal(np.array(data[side])[:, :2], 1)
        path = guard.intervals(order[parry.LOW])
        ticks = np.array([0, 2, 4, 7, 9, 11, 14, 16])
        key = ("Hips", "translation")
        tracks = {key: np.arange(parry.LAND + 1)}
        times, values = guard.paced(None, tracks, path, ticks / 25, uniform=True)
        indices = np.r_[0, np.cumsum([len(x) - 1 for x in path])]
        np.testing.assert_array_equal(values[key][indices], order[parry.LOW])
        np.testing.assert_allclose(times[indices] * 25, ticks)
        np.testing.assert_allclose(np.diff(times[52:79]), 0.12 / 26, atol=4e-8)
        with self.assertRaises(ValueError):
            guard.paced(
                None, tracks, path, ticks / 25, uniform=True, finger=np.zeros(1)
            )


@unittest.skipUnless(os.getenv("FOREST_PARRY"), "Set FOREST_PARRY to the parry GLB")
class ParryPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["FOREST_PARRY"]), tuple(parry.ORDER))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        by_name = {c.name: c for c in a.a.animations}
        cls.poses = {}
        cls.clock = {}
        cls.samples = 4
        for name in parry.ORDER:
            times, tracks, _ = read_tracks(a, cls.clips[name])
            values = sample_tracks(a, by_name[name], tracks, cls.samples)
            w = world_matrices(a, values)
            cls.poses[name] = w
            cls.clock[name] = np.interp(
                np.arange(len(w)) / cls.samples, np.arange(len(times)), times
            )

    def test_joins(self):
        shared = {}
        for name, order in {guard.GUARD: (0, parry.LAND), **parry.ORDER}.items():
            c = self.clips[name]
            t, tracks, _ = read_tracks(self.actor, c)
            ix = game_keys(c["extras"], t)
            if name == guard.GUARD:
                ix = ix[:2]
            else:
                self.assertFalse(c["extras"]["loop"])
                self.assertEqual(
                    c["extras"]["actionDone"],
                    4 if name == parry.LOW else len(order) - 2,
                )
            for i, pose in zip(ix, order, strict=True):
                key = {k: v[i] for k, v in tracks.items()}
                target = shared.setdefault(pose, key)
                self.assertEqual(key.keys(), target.keys())
                for k, v in key.items():
                    if k[1] == "rotation" and v @ target[k] < 0:
                        v = -v
                    np.testing.assert_array_equal(
                        v, target[k], err_msg=f"{name} {pose} {k}"
                    )
        span = parry.BLOCK * self.samples
        np.testing.assert_allclose(
            self.poses[parry.ENTER][: span + 1],
            self.poses[parry.LEAVE][span::-1],
            atol=2e-6,
        )

    def test_staff(self):
        for name, w in self.poses.items():
            shaft = w[:, self.actor.names["Staff"]]
            axis = shaft[:, :3, 1]
            for side in ("Right", "Left"):
                h = w[:, self.actor.names[side + "Grasp"], :3, 3]
                delta = (h - shaft[:, :3, 3]) * self.px
                gap = np.linalg.norm(np.cross(delta, axis), axis=1)
                self.assertLess(gap.max(), 0.02, (name, side))
                offset = (delta * axis).sum(1)
                if side == "Right":
                    self.assertLess(np.ptp(offset), 0.01)
                else:
                    self.assertGreater(offset.min(), 16.4)
                    self.assertLess(offset.max(), 20.6)
            np.testing.assert_array_equal(winding(self.actor, w, self.px), 0)

    def test_jump(self):
        w = self.poses[parry.LOW][:: self.samples]
        t = self.clock[parry.LOW][:: self.samples]
        air = (t > 0.129) & (t < 0.477)
        center = center_of_mass(self.actor, w)
        fit = np.polyfit(t[air], center[air], 2)
        np.testing.assert_allclose(2 * fit[0], [0, -9.81, 0], atol=0.01)
        residual = np.stack([np.polyval(x, t[air]) for x in fit.T], 1) - center[air]
        self.assertLess(abs(residual).max() * self.px, 0.005)
        # Both repeated sprites are registered to the same image, while
        # the 3D body continues moving through the top of the jump.
        self.assertGreater(center[86, 1], max(center[78, 1], center[94, 1]))
        origin = w[:, self.actor.names["SpriteOrigin"], :3, 3]
        p = w[:, :, :3, 3] - origin[:, None]
        registered = w[[78, 94]].copy()
        registered[:, :, :3, 3] = p[[78, 94]]
        palette = (registered[:, self.actor.ids] @ self.actor.inv).astype("<f4")
        np.testing.assert_array_equal(palette[0], palette[1])
        for n in ("Hips", "Head", "RightFoot", "LeftFoot", "Staff", "Bow"):
            i = self.actor.names[n]
            np.testing.assert_allclose(p[78, i], p[94, i], atol=1e-6)
        for side in ("Right", "Left"):
            foot = w[:, self.actor.names[side + "Foot"], :3, 3]
            self.assertGreater((foot[86, 1] - foot[0, 1]) * self.px, 16)

    def test_ankles(self):
        _, ref, _ = read_tracks(self.actor, self.clips[staff.DRAW])
        for side in ("Right", "Left"):
            key = (side + "Foot", "rotation")
            base = Rotation.from_quat(ref[key][0])
            for name in parry.ORDER:
                _, tr, _ = read_tracks(self.actor, self.clips[name])
                angles = (Rotation.from_quat(tr[key]) * base.inv()).magnitude()
                self.assertLess(np.degrees(angles).max(), 44, (name, side))

    @unittest.skipUnless(os.getenv("FOREST_PARRY_DENSE"), "Enable triangle contacts")
    def test_triangles(self):
        def airborne(name, i):
            return name == parry.LOW and 0.128 < self.clock[name][i] < 0.478

        check_clearance(self, self.actor, self.px, self.poses, airborne=airborne)


if __name__ == "__main__":
    unittest.main()

"""Exercise the shoulder loops on their independent 28 and 50 tick clocks."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

import shoulder_stride as stride
from carrier_contacts import common_clock, evaluate
from carryfit import subset
from forest_sling import quiver
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import hand_mask
from leg_posture import orientation
from mesh_contacts import intersects
from shoulder_support import HOLD, RIDE, controls, hold, repeat_spline, solve
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices


class Timing(unittest.TestCase):
    def test_balance_curves_preserve_the_clock_and_short_arc(self):
        times = np.arange(12) * 0.04
        native = np.array([0, 3, 5, 9, 11])
        values = Rotation.from_euler("x", [[3], [4], [1], [-2]], degrees=True).as_quat()
        signed = values.copy()
        signed[1::2] *= -1
        q = repeat_spline(times, native, signed, rotation=True)
        np.testing.assert_allclose(q[native], values[[0, 1, 2, 3, 0]], atol=1e-10)
        np.testing.assert_allclose(np.linalg.norm(q, axis=1), 1.0, atol=1e-10)
        self.assertLess(Rotation.from_quat(q).magnitude().max(), np.deg2rad(6))
        with self.assertRaisesRegex(ValueError, "one control"):
            repeat_spline(times, native, values[:-1], rotation=True)

    def test_support_overlap_and_closure(self):
        ticks = np.linspace(0, 28, 561)
        planted = []
        for side in ("Left", "Right"):
            phase, duration, swing, air = stride.cycle(ticks, side)
            contact = phase <= duration
            planted.append(contact)
            self.assertTrue(np.all(swing[contact] == 0))
            self.assertTrue(np.all(air[contact] == 0))
            x, z, y, _, tilt, knee = stride.stride(ticks, side)
            for values in (x, z, y, tilt, knee):
                np.testing.assert_allclose(values[0], values[-1], atol=1e-12)
            fixed = contact[1:] & contact[:-1]
            np.testing.assert_allclose(np.diff(z + 2 * ticks)[fixed], 0, atol=1e-12)
        self.assertTrue(np.all(np.any(planted, axis=0)))
        self.assertTrue(np.any(np.all(planted, axis=0)))

    def test_contact_arch_translates_as_it_rolls(self):
        # A circular rocker rolls through its angle times its radius.
        t = np.linspace(0, 2 * np.pi, 721)
        sole = np.column_stack((0 * t, 5 * np.sin(t), 5 * np.cos(t)))
        tilt = np.deg2rad(np.arange(-15.0, 42.0))
        y, z, _ = stride.roll(sole, 0, tilt)
        np.testing.assert_allclose(y, 5, atol=1.0e-4)
        np.testing.assert_allclose(z, 5 * tilt, atol=1.0e-4)

    def test_reject_changed_distances_or_a_second_pass(self):
        data = controls()
        extra = {"frames": [[0, 1, 0]] * 28, "loop": True}
        times = np.arange(29) / 25
        with self.assertRaisesRegex(ValueError, "travel"):
            solve(None, stride.WALK, extra, times, {}, data, 34)
        with self.assertRaisesRegex(ValueError, "unregistered"):
            solve(None, stride.WALK, extra, times, hold(data, 34, 1), data, 34)


def motion(actor, doc, name):
    clip = next(x for x in doc["animations"] if x["name"] == name)
    source = read_tracks(actor, clip)
    t, tracks, _ = source
    native = game_keys(clip["extras"], t)
    keys = world_matrices(actor, tracks)
    np.testing.assert_allclose(keys[0], keys[-1], atol=1e-6)
    return native, evaluate(actor, source, common_clock(name, t, t))


def faces(actor, ids):
    return actor.faces[np.isin(actor.faces, ids).all(1)]


@unittest.skipUnless(
    os.getenv("SHOULDER_LOOPS"), "set SHOULDER_LOOPS to the two fitted GLBs"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ["SHOULDER_LOOPS"])
        cls.j, john = subset(root / "LittleJohn.glb", ())
        cls.r, robin = subset(root / "RobinHood.glb", ())
        cls.px = prop_scale(cls.j, "LittleJohn")
        cls.unit = prop_scale(cls.r, "RobinHood")
        _, fixed = motion(cls.j, john, HOLD)
        cls.hold = fixed[0]
        cls.keys, cls.walk = motion(cls.j, john, stride.WALK)
        cls.wait, cls.ride = motion(cls.r, robin, RIDE)
        # Work in the carrier's facing. Both actors occupy one map point.
        cls.ride = np.diag([-1.0, 1.0, -1.0, 1.0]) @ cls.ride
        cls.top = cls.j.skin(cls.hold) * cls.px

    def test_walk_preserves_all_contact_surfaces(self):
        np.testing.assert_array_equal(self.keys, np.arange(0, 57, 2))
        j = self.j
        # The lowest boot vertex lies above 57. Any moving triangle
        # reaching that band could strike Robin on another loop phase.
        upper = np.zeros(len(self.top), bool)
        upper[j.faces[self.top[j.faces, 1].max(1) > 57]] = True
        shaft = j.names["Staff"]
        anchor = self.hold[j.names[ORIGIN]]
        boots = {s: stride.boot_ids(j, s) for s in stride.CONTACT}
        soles = {s: [] for s in boots}
        for m, body in zip(self.walk, skin_frames(j, self.walk, self.px), strict=True):
            np.testing.assert_allclose(m[j.names[ORIGIN]], anchor, atol=1.0e-6)
            np.testing.assert_allclose(body[upper], self.top[upper], atol=0.001)
            self.assertLess(body[~upper, 1].max(), 57.0)
            np.testing.assert_allclose(m[shaft], self.hold[shaft], atol=1.0e-6)
            staff, tri = prop(j, m, "Staff", self.px)
            self.assertFalse(
                intersects(staff, tri, orientation(m[shaft]), body, j.faces)
            )
            for s, ids in boots.items():
                soles[s].append(body[ids])
        ticks = np.linspace(0.0, stride.TICKS, len(self.walk))
        for s, frames in soles.items():
            vertices = np.stack(frames)
            support = stride.cycle(ticks, s)[3] == 0
            low = vertices[:, :, 1].min(1)
            self.assertGreater(low.min(), -0.001)
            self.assertLess(low[support].max(), 0.05)
            # Follow the same touching vertex across each time interval.
            vertices[:, :, 2] += stride.DISTANCE * ticks[:, None]
            index = (vertices[1:, :, 1] + vertices[:-1, :, 1]).argmin(1)
            drift = np.diff(vertices, axis=0)[np.arange(len(index)), index]
            planted = support[1:] & support[:-1]
            self.assertLess(
                np.linalg.norm(drift[planted][:, [0, 2]], axis=1).max(), 0.04
            )

    def test_balance_does_not_fold_at_the_waist_or_neck(self):
        # A small head motion can otherwise conceal large opposing turns at
        # neighboring joints. Measure each link against its bind orientation.
        chain = ["Hips", "Spine02", "Spine01", "Spine", "neck", "Head"]
        nodes = [self.r.names[n] for n in chain]
        bind = orientation(self.r.transforms()[nodes])
        frame = orientation(self.ride[:, nodes]) @ bind.transpose(0, 2, 1)
        adjacent = frame[:, :-1].swapaxes(-2, -1) @ frame[:, 1:]
        angles = Rotation.from_matrix(adjacent.reshape(-1, 3, 3)).magnitude()
        self.assertLess(np.degrees(angles).max(), 10)

    def test_balance_contacts_and_equipment(self):
        np.testing.assert_array_equal(self.wait, np.arange(0, 65, 8))
        r, j = self.r, self.j
        john = self.top
        jstaff, jf = prop(j, self.hold, "Staff", self.px)
        feet = [faces(r, stride.boot_ids(r, s)) for s in stride.CONTACT]
        # They face each other, so the left hand meets the right ankle.
        grips = [cKDTree(john[hand_mask(j, side)]) for side in reversed(stride.CONTACT)]
        shoulder = j.faces[(john[j.faces, 1].max(1) > 56.8)]
        anchor = self.hold[j.names[ORIGIN], :3, 3] * self.px
        for i, (m, body) in enumerate(
            zip(self.ride, skin_frames(r, self.ride, self.unit), strict=True)
        ):
            with self.subTest(sample=i):
                np.testing.assert_allclose(
                    m[r.names[ORIGIN], :3, 3] * self.unit, anchor, atol=0.0001
                )
                self.assertGreater(body[:, 1].min(), 57.0)
                self.assertFalse(intersects(body, r.faces, np.eye(3), john, j.faces))
                for tri, grip in zip(feet, grips, strict=True):
                    self.assertTrue(
                        intersects(body - [0, 0.07, 0], tri, np.eye(3), john, shoulder)
                    )
                    self.assertLess(grip.query(body[body[:, 1] < 65])[0].min(), 0.22)
                staff, sf = prop(r, m, "Staff", self.unit)
                pack, pf = quiver(r, m, self.unit)
                for v, f in ((body, r.faces), (pack, pf), (staff, sf)):
                    self.assertFalse(
                        intersects(
                            jstaff, jf, orientation(self.hold[j.names["Staff"]]), v, f
                        )
                    )
                for v, f in ((body, r.faces), (pack, pf), (john, j.faces)):
                    self.assertFalse(
                        intersects(staff, sf, orientation(m[r.names["Staff"]]), v, f)
                    )
                self.assertFalse(intersects(pack, pf, np.eye(3), john, j.faces))


if __name__ == "__main__":
    unittest.main()

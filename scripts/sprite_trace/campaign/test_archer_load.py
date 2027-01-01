"""Audit Archer loading, including the hidden side of the quiver."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import archer_load as motion
import archer_shoot as aim
import archer_stave as stave
from archer_contacts import LOAD, UNLOAD, UNLOAD_KEYS
from archer_equip import EQUIP, UNEQUIP
from carryfit import subset
from halberd import prop_scale
from leg_posture import orientation
from mesh_contacts import first_pair
from sling_clearance import prop
from test_archer_forward import check_mesh
from test_archer_shoot import arrow_contacts, bow, frames, preserved


class Controls(unittest.TestCase):
    def test_clock(self):
        for name, (action, waits) in motion.ACTIONS.items():
            timing = {
                "actionId": action,
                "frames": [[delay, 0, 0] for delay in waits],
                "actionDone": len(waits) - 1,
                "loop": False,
            }
            motion.check_clock(name, timing)
            for bad in (
                dict(timing, actionDone=0),
                dict(timing, frames=timing["frames"][1:]),
            ):
                with self.assertRaises(ValueError):
                    motion.check_clock(name, bad)
            rev = name == UNLOAD
            native = np.array([0, 1, 4, 6, 8, 11, 13], float)
            pose = native[list(UNLOAD_KEYS)] if rev else native
            np.testing.assert_allclose(
                motion.clock(pose, rev),
                np.r_[0, np.cumsum(waits[:-1]) + np.arange(1, len(waits))],
            )
            sample = motion.clock(np.linspace(0, 13, 32769), rev)
            self.assertTrue(np.all(np.diff(sample) * (-1 if rev else 1) > 0))

    def test_controls(self):
        data = motion.controls()
        motion.curves(data, 32.0, 24.0)
        for bad in (
            dict(data, grasp=data["grasp"][:-1]),
            dict(data, pull=data["pull"][::-1]),
            dict(data, times=data["times"][1:]),
        ):
            with self.assertRaises(ValueError):
                motion.curves(bad, 32.0, 24.0)


@unittest.skipUnless(os.getenv("ARCHER_LOAD"), "Set ARCHER_LOAD to the exported bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_LOAD"]), (LOAD, UNLOAD, aim.AIM, EQUIP, UNEQUIP)
        )
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: frames(cls.actor, cls.clips[name], cls.steps)
            for name in (LOAD, UNLOAD, aim.AIM, EQUIP, UNEQUIP)
        }

    @unittest.skipUnless(os.getenv("ARCHER_SHOOT"), "Set ARCHER_SHOOT for comparison")
    def test_unrelated_clips(self):
        preserved(
            self, Path(os.environ["ARCHER_SHOOT"]), self.actor, self.doc, motion.ACTIONS
        )

    def test_shared_poses(self):
        def native(name):
            _, w, keys = self.frames[name]
            return w[keys[:-1]]

        a = native(LOAD)
        b = native(UNLOAD)
        np.testing.assert_allclose(a[list(UNLOAD_KEYS)], b, atol=2e-6, rtol=0.0)
        np.testing.assert_allclose(a[-1], native(aim.AIM)[0], atol=2e-6, rtol=0.0)
        # The arrow has zero scale while the hand is still empty.
        visible = np.arange(a.shape[1]) != self.actor.names["Arrow"]
        for expected in [native(EQUIP)[-1], native(UNEQUIP)[0]]:
            np.testing.assert_allclose(
                a[0, visible], expected[visible], atol=2e-6, rtol=0.0
            )
        # Check the whole reversed path, allowing a step in visibility.
        forward = self.frames[LOAD][1][: -self.steps]
        back = self.frames[UNLOAD][1][: -self.steps][::-1]
        np.testing.assert_allclose(
            forward[:, visible], back[:, visible], atol=4e-6, rtol=0.0
        )

    def test_reach_and_draw(self):
        a = self.actor
        px = self.px
        for name in (LOAD, UNLOAD):
            t, w, k = self.frames[name]
            ends = bow(self, a, w, px, name, seated=False)
            bow_center = w[:, a.names["Bow"], :3, 3]
            pole = orientation(w[:, a.names["Bow"]])[:, :, 2]
            length = ((bow_center - ends[0]) * pole).sum(1)
            raw = length[k[:-1]]
            if name == LOAD:
                np.testing.assert_allclose(raw[:5], stave.REST, atol=1.0e-6, rtol=0.0)
                self.assertGreater(raw[5], raw[4] + 0.3)
                self.assertGreater(raw[6], raw[5] + 0.05)
            else:
                np.testing.assert_allclose(raw[1:], stave.REST, atol=1.0e-6, rtol=0.0)
            arrow = w[:, a.names["Arrow"]]
            scale = np.linalg.norm(arrow[:, :3, :3], axis=1)
            visible = scale[:, 1] > 0.001
            np.testing.assert_allclose(
                scale, visible[:, None] * aim.ARROW, atol=2e-6, rtol=0.0
            )
            self.assertEqual(np.count_nonzero(np.diff(visible)), 1)
            self.assertEqual(
                visible[k[:-1]].tolist(),
                [False] + [True] * 6 if name == LOAD else [True] * 4 + [False],
            )
            # As the hand reaches over the shoulder the drawn arrow is
            # vertical in the moving quiver. The shaft exits point last.
            case = w[:, a.names["Quiver"]]
            lifting = (
                (t * 25 >= 1) & (t * 25 <= 4)
                if name == LOAD
                else (t * 25 >= 3) & (t * 25 <= 6)
            )
            q = orientation(case[lifting])
            shaft = orientation(arrow[lifting])[:, :, 1]
            np.testing.assert_allclose(shaft, -q[:, :, 1], atol=0.002, rtol=0.0)
            delta = (arrow[lifting, :3, 3] - case[lifting, :3, 3]) * px
            off = np.linalg.norm(np.cross(delta, shaft), axis=1)
            self.assertLess(off.max(), 0.014)
            height = (delta * q[:, :, 1]).sum(1)
            if name == UNLOAD:
                height = height[::-1]
            self.assertGreater(height[-1] - height[0], 8)
            self.assertGreater(np.diff(height).min(), -0.01)
            # From the reach to the last free carry, the rigid shaft
            # passes through the right grip. Measure the finite segment
            # so an arrow floating past the fingertips cannot pass.
            if name == LOAD:
                carrying = slice(k[1], k[4] + 1)
            else:
                carrying = slice(k[1], k[3] + 1)
            hand = w[carrying, a.names["RightGrasp"], :3, 3]
            free = arrow[carrying]
            line = orientation(free)[:, :, 1]
            separation = (hand - free[:, :3, 3]) * px
            station = np.clip((separation * line).sum(1), 0, 28.22)
            gap = np.linalg.norm(separation - line * station[:, None], axis=1)
            self.assertLess(gap.max(), 0.6)
            pulling = length > stave.REST + 1.0e-5
            gap = np.linalg.norm(arrow[pulling, :3, 3] - ends[0][pulling], axis=1) * px
            self.assertLess(gap.max(), 0.004)
            basis = orientation(arrow[visible])
            angle = Rotation.from_matrix(
                basis[1:] @ basis[:-1].transpose(0, 2, 1)
            ).magnitude()
            self.assertLess(np.rad2deg(angle.max()), 7.0)

    def test_equipment_and_fingers(self):
        # The reverse action traverses the same triangles. Test both
        # directions next to the visibility switch and the native samples.
        a = self.actor
        for name in (LOAD, UNLOAD):
            t, w, k = self.frames[name]
            if name == UNLOAD:
                w = w[np.union1d(k, np.flatnonzero((t * 25 >= 5.87) & (t * 25 < 6.25)))]
            check_mesh(self, a, w, self.px, name)
            arrow_contacts(self, a, w, self.px, name)

    def test_only_the_nock_meets_the_string(self):
        a = self.actor
        w = self.frames[LOAD][1]
        for j, y in enumerate(w):
            arrow = y[a.names["Arrow"]]
            if not np.any(arrow[:3, :3]):
                continue
            u = orientation(arrow)
            v, f = prop(a, y, "Arrow", self.px)
            for _, tag in stave.ENDS:
                hit = first_pair(v, f, u, *prop(a, y, tag, self.px))
                if hit is not None:
                    d = (v[f[hit[0]]] - arrow[:3, 3] * self.px) @ u[:, 1]
                    self.assertLess(d.max(), 0.6, (j, tag))


if __name__ == "__main__":
    unittest.main()

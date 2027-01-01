"""Check the Archer at the native drawings and between GLB keys."""

import os
import unittest
from pathlib import Path

import numpy as np

import archer_shoot as motion
import archer_stave as stave
from archer_contacts import LEAN, LOAD, SHOT, UNLOAD, UP
from carryfit import subset
from greatsword_falls import grip_axis
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from mesh_contacts import first_pair
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices
from test_archer_forward import check_mesh


class Controls(unittest.TestCase):
    def test_release(self):
        for name, (action, frames) in motion.ACTIONS.items():
            done = 1 if name.startswith(SHOT) else len(frames) - 1
            timing = {
                "actionId": action,
                "frames": frames,
                "actionDone": done,
                "loop": False,
            }
            motion.check_clock(name, timing)
            with self.assertRaises(ValueError):
                motion.check_clock(name, dict(timing, actionDone=done + 1))
            if name.startswith(SHOT):
                with self.assertRaises(ValueError):
                    motion.check_clock(
                        name, dict(timing, frames=[[0, 0, 0], *frames[1:]])
                    )

    def test_hands(self):
        records = motion.controls()
        self.assertEqual(
            set(records), {UP, LEAN, SHOT, SHOT + motion.HIGH, SHOT + motion.LOW}
        )
        for name, data in records.items():
            _, _, curl = motion.rows(name, data)
            for k, side in [(0, 0), (1, 1)]:
                bad = curl.copy()
                bad[k, side] = 0.1
                with self.assertRaises(ValueError):
                    motion.rows(name, dict(data, fingers=bad))


def frames(actor, clip, steps):
    times, tracks, modes = read_tracks(actor, clip)
    for key, mode in modes.items():
        hide = key == ("Arrow", "scale") and (
            clip["name"].startswith(SHOT) or clip["name"] in (LOAD, UNLOAD)
        )
        if mode != ("STEP" if hide else "LINEAR"):
            raise ValueError(f"{clip['name']} has unexpected interpolation at {key}")
    c = next(c for c in actor.a.animations if c.name == clip["name"])
    values = sample_tracks(actor, c, tracks, steps)
    world = world_matrices(actor, values)
    t = np.interp(np.arange(len(world)) / steps, np.arange(len(times)), times)
    keys = game_keys(clip["extras"], times) * steps
    return t, world, keys


def preserved(test, before, actor, doc, replaced):
    src, old = subset(before, ())
    for attr in ("v", "j", "w", "faces"):
        np.testing.assert_array_equal(getattr(src, attr), getattr(actor, attr))
    np.testing.assert_array_equal(src.inv, actor.inv[: len(src.inv)])
    test.assertEqual(src.ids, actor.ids[: len(src.ids)])
    for key in ("materials", "extensions"):
        test.assertEqual(old.get(key), doc.get(key))
    for a, b in zip(old["animations"], doc["animations"], strict=True):
        name = a["name"]
        test.assertEqual(name, b["name"])
        test.assertEqual(a["extras"], b["extras"], name)
        x, u, m = read_tracks(src, a)
        y, v, n = read_tracks(actor, b)
        np.testing.assert_array_equal(
            x[game_keys(a["extras"], x)], y[game_keys(b["extras"], y)]
        )
        if name in replaced:
            continue
        test.assertEqual(m, n)
        np.testing.assert_array_equal(x, y)
        for key in u:
            np.testing.assert_array_equal(u[key], v[key], err_msg=f"{name} {key}")


def bow(test, actor, w, px, name, *, seated=True):
    """Measure both cord ends on the true bent tips and on the arrow seat."""
    points = []
    b = w[:, actor.names["Bow"]]
    pole = orientation(b)[:, :, 1]
    left = w[:, actor.names["LeftGrasp"], :3, 3]
    hold = (left - b[:, :3, 3]) * px - motion.STATION * pole
    test.assertLess(np.linalg.norm(hold, axis=1).max(), 0.021, name)
    hand = orientation(w[:, actor.names["LeftHand"]]) @ grip_axis(actor, "Left")
    test.assertLess(np.linalg.norm(hand + pole, axis=1).max(), 0.004, name)
    lengths = []
    for sign, part in stave.ENDS:
        end = w[:, actor.names[stave.joint(sign, 6)]]
        pin = end[:, :3, 3] + end[:, :3, :3] @ [0.0, sign * stave.TIP, -stave.DEPTH]
        s = w[:, actor.names[part]]
        gap = np.linalg.norm(s[:, :3, 3] - pin, axis=1) * px
        test.assertLess(gap.max(), 0.002, (name, part, "tip"))
        points.append(s[:, :3, 3] + s[:, :3, 1] * 1.78)
        lengths.append(np.linalg.norm(s[:, :3, 1], axis=1) * 1.78)
        if seated:
            np.testing.assert_allclose(
                lengths[-1], stave.HALF + sign * stave.OFFSET, rtol=0, atol=2e-6
            )
    np.testing.assert_allclose(sum(lengths), 2 * stave.HALF, rtol=0, atol=3e-6)
    joint = np.linalg.norm(points[0] - points[1], axis=1) * px
    test.assertLess(joint.max(), 0.002, (name, "cord"))
    return points


def arrow_contacts(test, actor, world, px, name):
    for k, body in enumerate(skin_frames(actor, world, px)):
        w = world[k]
        if not np.any(w[actor.names["Arrow"], :3, :3]):
            continue
        v, f = prop(actor, w, "Arrow", px)
        axes = orientation(w[actor.names["Arrow"]])
        test.assertIsNone(first_pair(v, f, axes, body, actor.faces), (name, k, "arrow"))
        for part in ("Bow", "Quiver"):
            test.assertIsNone(
                first_pair(v, f, axes, *prop(actor, w, part, px)),
                (name, k, "arrow", part),
            )


@unittest.skipUnless(os.getenv("ARCHER_SHOOT"), "Set ARCHER_SHOOT to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_SHOOT"]), tuple(motion.ACTIONS)
        )
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: frames(cls.actor, cls.clips[name], cls.steps)
            for name in motion.ACTIONS
        }

    @unittest.skipUnless(os.getenv("ARCHER_EQUIP"), "Set ARCHER_EQUIP for comparison")
    def test_other_actions(self):
        preserved(
            self, Path(os.environ["ARCHER_EQUIP"]), self.actor, self.doc, motion.ACTIONS
        )
        source, _ = subset(Path(os.environ["ARCHER_EQUIP"]), ())
        for name in (
            "WaitingUpright",
            "WaitingSword",
            "StandingUpBow",
            "DyingBow",
            "TransitionEquipBow",
        ):
            _, tracks, _ = read_tracks(self.actor, self.clips[name])
            poses = {key: a[[0, len(a) // 2, -1]] for key, a in tracks.items()}
            a = world_matrices(source, poses)
            b = world_matrices(self.actor, poses)
            for x, y in zip(a, b, strict=True):
                v0, f0 = prop(source, x, "Bow", self.px)
                v1, f1 = prop(self.actor, y, "Bow", self.px)
                np.testing.assert_allclose(v0, v1, atol=2e-6, rtol=0)
                np.testing.assert_array_equal(f0, f1)

    def test_shared_poses(self):
        def native(name):
            _, w, keys = self.frames[name]
            return w[keys[:-1]]

        for name, (other, suffix) in motion.ROUTES.items():
            a = native(name)
            np.testing.assert_allclose(a, native(other)[::-1], atol=2e-6, rtol=0)
            for k, ext in ((0, ""), (-1, suffix)):
                for expected in (motion.AIM + ext, SHOT + ext):
                    np.testing.assert_allclose(
                        a[k], native(expected)[0], atol=2e-6, rtol=0
                    )
            start = self.frames[name][1][: -self.steps]
            back = self.frames[other][1][: -self.steps]
            np.testing.assert_allclose(start, back[::-1], atol=2.0e-6, rtol=0)
        np.testing.assert_allclose(
            native(SHOT)[-1], native(SHOT + motion.LOW)[-1], atol=2e-6, rtol=0
        )

    def test_footing(self):
        for name, (_, w, keys) in self.frames.items():
            np.testing.assert_allclose(w[-1], w[keys[-2]], atol=2e-6, rtol=0)
            for side in ("Left", "Right"):
                for joint in ("Foot", "ToeBase"):
                    p = w[:, self.actor.names[side + joint], :3, 3]
                    drift = np.linalg.norm(p - p[0], axis=1) * self.px
                    self.assertLess(drift.max(), 0.12, (name, side, joint))

    def test_shaft_and_cord(self):
        a = self.actor
        px = self.px
        for name, (t, w, keys) in self.frames.items():
            points = bow(self, a, w, px, name)
            visible = (
                np.arange(len(t)) < keys[1]
                if name.startswith(SHOT)
                else np.ones(len(t), bool)
            )
            arrow = w[:, a.names["Arrow"]]
            size = np.linalg.norm(arrow[:, :3, :3], axis=1)
            np.testing.assert_allclose(size, visible[:, None] * motion.ARROW, atol=1e-6)
            for pos in points:
                gap = np.linalg.norm(arrow[visible, :3, 3] - pos[visible], axis=1)
                self.assertLess(gap.max() * px, 0.002, (name, "nock"))
            b = w[visible, a.names["Bow"]]
            target = b[:, :3, 3] * px + orientation(b) @ motion.REST
            shaft = arrow[visible, :3, 1] / motion.ARROW[1]
            delta = target - arrow[visible, :3, 3] * px
            along = (delta * shaft).sum(1)
            gap = np.linalg.norm(delta - along[:, None] * shaft, axis=1)
            self.assertLess(gap.max(), 0.012, (name, "rest"))
            self.assertGreater(along.min(), stave.REST * px - 0.01)
            self.assertLess(along.max(), 1.855 * motion.ARROW[1] * px)
            held = w[:1] if name.startswith(SHOT) else w
            grip = motion.finger(a, held, px)
            contact = np.linalg.norm(grip - arrow[: len(held), :3, 3], axis=1)
            self.assertLess(contact.max() * px, 0.015, name)

    def test_armor_gloves_and_gear(self):
        for name in (UP, LEAN, SHOT, SHOT + motion.HIGH, SHOT + motion.LOW):
            with self.subTest(name=name):
                world = self.frames[name][1]
                check_mesh(self, self.actor, world, self.px, name)
                arrow_contacts(self, self.actor, world, self.px, name)

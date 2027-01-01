"""Check the two-handed fighter's actual exported poses and interpolated mesh."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import greatsword_falls as falls
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from leg_posture import orientation
from mesh_contacts import first_pair
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices

# Exposed blade ends triangulated from the sixteen registered sprite views.
# Heights are relative to the frame anchor, not the floor of the GLB.
TIPS = {
    falls.FORWARD: [
        [6.836, 63.594, 14.418],
        [2.96, 60.723, 13.387],
        [3.743, 52.995, 13.463],
        [4.219, 52.546, 17.517],
        [5.817, 52.282, 16.963],
        [9.541, 31.818, 35.349],
        [13.928, 2.776, 37.03],
        [10.979, -0.983, 38.8],
    ],
    falls.BACK: [
        [-4.953, 68.929, 3.907],
        [-4.104, 67.841, -3.048],
        [-2.62, 62.273, -10.871],
        [-2.657, 52.47, -22.413],
        [-5.147, 31.985, -31.279],
        [-3.605, 8.411, -42.938],
        [-4.311, 1.227, -41.224],
    ],
    falls.FLAT: [[-4.989, 0.734, -41.142]],
}


class Controls(unittest.TestCase):
    def test_missing_or_damaged_joint_data(self):
        data = falls.controls()[falls.FORWARD]
        falls.rows(data, 39)
        for key in ("hips", "grip", "blade", "joints", "travel"):
            with self.assertRaises(ValueError):
                falls.rows({**data, key: {} if key == "joints" else []}, 39)
        data["joints"]["LeftArm"][0][1] = float("nan")
        with self.assertRaises(ValueError):
            falls.rows(data, 39)

    def test_clocks_include_delays_and_travel(self):
        for name, (i, frames) in falls.ACTIONS.items():
            src = {
                "actionId": i,
                "frames": frames,
                "loop": False,
                "actionDone": len(frames) - 1,
            }
            falls.check_clock(name, src, falls.ACTIONS)
            for key, other in (
                ("actionId", 99),
                ("frames", frames[:-1]),
                ("loop", True),
                ("actionDone", -1),
            ):
                with self.assertRaises(ValueError):
                    falls.check_clock(name, {**src, key: other}, falls.ACTIONS)


def samples(actor, clip, steps=4):
    times, tracks, modes = read_tracks(actor, clip)
    if set(modes.values()) != {"LINEAR"}:
        raise ValueError(f"{clip['name']} must interpolate every joint")
    c = next(c for c in actor.a.animations if c.name == clip["name"])
    values = sample_tracks(actor, c, tracks, steps)
    w = world_matrices(actor, values)
    clock = np.interp(np.arange(len(w)) / steps, np.arange(len(times)), times)
    return clock, w


def check_other_clips(test, previous, actor, doc, replaced):
    before, old = subset(previous, ())
    for attr in ("v", "j", "w", "faces", "inv"):
        np.testing.assert_array_equal(getattr(before, attr), getattr(actor, attr))
    for k in ("skins", "materials", "extensions"):
        test.assertEqual(old.get(k), doc.get(k))
    for x, y in zip(old["animations"], doc["animations"], strict=True):
        name = x["name"]
        test.assertEqual(name, y["name"])
        test.assertEqual(x["extras"], y["extras"], name)
        u, a, m = read_tracks(before, x)
        v, b, n = read_tracks(actor, y)
        np.testing.assert_array_equal(
            u[game_keys(x["extras"], u)], v[game_keys(y["extras"], v)]
        )
        if name in replaced:
            continue
        test.assertEqual(m, n)
        np.testing.assert_array_equal(u, v)
        for key, w in a.items():
            np.testing.assert_array_equal(w, b[key], err_msg=f"{name} {key}")


def check_contacts(test, a, world, px, name, active):
    sword = world[:, a.names["Sword"]]
    np.testing.assert_allclose(np.linalg.norm(sword[:, :3, :3], axis=1), 1.0, atol=2e-6)
    axis = orientation(sword)[:, :, 1]
    for side, station in falls.STATIONS.items():
        mask = active if side == "Left" else np.ones(len(world), bool)
        hand = world[:, a.names[side + "Hand"]]
        point = world[:, a.names[side + "Grasp"], :3, 3]
        gap = (point - sword[:, :3, 3]) * px - station * axis
        tangent = orientation(hand) @ falls.grip_axis(a, side)
        test.assertLess(np.linalg.norm(gap[mask], axis=1).max(), 0.02, (name, side))
        test.assertLess(
            np.linalg.norm((tangent - axis)[mask], axis=1).max(), 0.004, (name, side)
        )


def check_mesh(test, a, world, px, name):
    gloves = [HandClearance(a, side, forearm=True) for side in falls.STATIONS]
    for j, skin in enumerate(skin_frames(a, world, px)):
        w = world[j]
        vertices, faces = prop(a, w, "Sword", px)
        test.assertGreater(vertices[:, 1].min(), 0.0, (name, j))
        test.assertLess(abs(skin[:, 1].min()), 0.002, (name, j))
        crossing = first_pair(
            vertices, faces, orientation(w[a.names["Sword"]]), skin, a.faces
        )
        test.assertIsNone(crossing, (name, j))
        for glove in gloves:
            test.assertIsNone(glove.first(skin, w), (name, j))


@unittest.skipUnless(os.getenv("GREAT_FALLS"), "Set GREAT_FALLS for the equipped bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["GREAT_FALLS"]), tuple(falls.ACTIONS)
        )
        cls.px = prop_scale(cls.actor, "Soldier B00")
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.ticks = {}
        cls.poses = {}
        for name in falls.PRIMARY:
            time, cls.poses[name] = samples(cls.actor, cls.clips[name])
            cls.ticks[name] = time * 25

    @unittest.skipUnless(
        os.getenv("GREAT_HILT"), "Set GREAT_HILT for the input mesh and clocks"
    )
    def test_unrelated_clips_and_skin(self):
        check_other_clips(
            self, Path(os.environ["GREAT_HILT"]), self.actor, self.doc, falls.ACTIONS
        )

    def test_twins_and_holds(self):
        for name, (_, base) in falls.TWINS.items():
            for key in ("channels", "samplers"):
                self.assertEqual(self.clips[name][key], self.clips[base][key])
        for fall, rest in [(falls.FORWARD, falls.DEAD), (falls.BACK, falls.FAINT)]:
            _, before, _ = read_tracks(self.actor, self.clips[fall])
            _, after, _ = read_tracks(self.actor, self.clips[rest])
            self.assertEqual(before.keys(), after.keys())
            for key, samples in after.items():
                for v in samples:
                    np.testing.assert_array_equal(v, before[key][-1], err_msg=str(key))
                    np.testing.assert_array_equal(v, before[key][-2], err_msg=str(key))
            for v in self.poses[rest]:
                np.testing.assert_allclose(v, self.poses[fall][-1], rtol=0, atol=1e-14)
        legs = self.actor.names["RightLeg"]
        self.assertGreater(
            np.linalg.norm(
                self.poses[falls.FAINT][0, legs] - self.poses[falls.FLAT][0, legs]
            ),
            1e-4,
        )

    def test_traced_points(self):
        for name, points in TIPS.items():
            clip = self.clips[name]
            times, _, _ = read_tracks(self.actor, clip)
            ids = game_keys(clip["extras"], times)[:-1]
            w = self.poses[name][4 * ids]
            blade = w[:, self.actor.names["Sword"]]
            base = w[:, self.actor.names["SpriteOrigin"], :3, 3]
            tip = (blade[:, :3, 3] - base) * self.px + 35 * orientation(blade)[:, :, 1]
            error = np.linalg.norm(tip - points, axis=1)
            self.assertLess(error.max(), 0.27, (name, error))

    def test_planted_support_in_world_space(self):
        for name, begin, end, joint, limit in (
            (falls.FORWARD, 5, 14, "RightLeg", 0.60),
            (falls.FORWARD, 16, 19, "RightHand", 0.64),
            (falls.BACK, 0, 8, "RightFoot", 0.86),
        ):
            t = self.ticks[name]
            contact = (t >= begin - 1e-4) & (t <= end + 1e-4)
            p = self.poses[name][contact, self.actor.names[joint], :3, 3] * self.px
            self.assertGreater(len(p), 2)
            self.assertLess(np.ptp(p[:, [0, 2]], axis=0).max(), limit, (name, joint))

    def test_rotation_speed(self):
        for name in (falls.FORWARD, falls.BACK):
            t, tr, _ = read_tracks(self.actor, self.clips[name])
            for bone in (*falls.BONES, "Sword"):
                r = Rotation.from_quat(tr[bone, "rotation"])
                speed = np.rad2deg((r[:-1].inv() * r[1:]).magnitude()) / np.diff(t)
                self.assertLess(speed.max(), 1350, (name, bone))

    def test_grip_between_keys(self):
        for name, w in self.poses.items():
            check_contacts(self, self.actor, w, self.px, name, np.ones(len(w), bool))

    def test_sword_armor_and_floor(self):
        for name, w in self.poses.items():
            check_mesh(self, self.actor, w, self.px, name)


if __name__ == "__main__":
    unittest.main()

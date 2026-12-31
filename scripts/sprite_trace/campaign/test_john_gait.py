"""Check John's stride data, sprite clocks and actual skinned GLB playback."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import john_gait as gait
from carryfit import subset
from forest_flight import center_of_mass
from forest_pack import RUN, SLOWER, STAIRS, STOP_RUN, TURN, WALK
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from leg_posture import orientation
from mesh_contacts import intersects
from skin import skin_batch, skin_frames, skin_rows
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class Controls(unittest.TestCase):
    def test_require_the_right_sprite_bank(self):
        for name, (ticks, distances) in gait.TIMING.items():
            extra = {
                "loop": name in gait.LOOPS,
                "frames": [
                    [int(n) - 1, d, 0]
                    for n, d in zip(np.diff(ticks), distances, strict=True)
                ],
            }
            gait.check_clock(name, extra)
            extra["frames"][0][1] += 1
            with self.assertRaises(ValueError):
                gait.check_clock(name, extra)
            extra["frames"][0][1] -= 1
            extra["frames"][-1][0] += 1
            with self.assertRaises(ValueError):
                gait.check_clock(name, extra)

    def test_control_spacing_and_shape(self):
        data = gait.controls()
        self.assertEqual(set(data), gait.TIMING.keys() - gait.WALK_POSES.keys())
        for name, groups in data.items():
            step = gait.blocks(name, groups["steps"], (3, 3, 3, 3, 3, 8, 8), 1)
            upper = gait.blocks(name, groups["upper"], (15, 12, 12), 4)
            self.assertEqual(len(step[0]), 4 * (len(upper[0]) - 1) + 1)
            if name in gait.LOOPS:
                for block in step + upper:
                    np.testing.assert_array_equal(block[0], block[-1])
            for boot in step[-2:]:
                self.assertGreaterEqual(boot[:, 7].min(), -1e-4)
                self.assertLess(boot[:, 7].max(), 26)
        rows = data[RUN]["upper"]
        for table in (rows[1:], rows[::-1]):
            with self.assertRaises(ValueError):
                gait.blocks(RUN, table, (15, 12, 12), 4)
        rows[1][1][2] = np.nan
        with self.assertRaises(ValueError):
            gait.blocks(RUN, rows, (15, 12, 12), 4)

    def test_stair_and_turn_pose_indices(self):
        walk = {("Hips", "rotation"): np.arange(89)}
        for name in (STAIRS, TURN):
            native = np.array(gait.TIMING[name][0], dtype="<f4") / 25
            times, tracks = gait.retime(name, native, walk)
            expected = np.array(gait.WALK_POSES[name]) * 4
            np.testing.assert_array_equal(times[expected], native[:-1])
            self.assertGreater(np.diff(times).min(), 0.001)
            self.assertEqual(times[-1], native[-1])
            motion = tracks["Hips", "rotation"]
            self.assertEqual(motion[-1], 88 if name == STAIRS else motion[-2])


@unittest.skipUnless(
    os.getenv("JOHN_GAIT"), "Set JOHN_GAIT to the smooth LittleJohn.glb"
)
class Playback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        names = (*gait.TIMING, gait.STAND)
        a, doc = subset(Path(os.environ["JOHN_GAIT"]), names)
        cls.actor = a
        cls.px = prop_scale(a, "LittleJohn")
        cls.step = 4
        cls.owner = np.asarray(a.ids)[a.j[np.arange(len(a.j)), np.argmax(a.w, axis=1)]]
        cls.clips = {c["name"]: c for c in doc["animations"]}
        animations = {c.name: c for c in a.a.animations}
        cls.world = {}
        cls.tracks = {}
        cls.clock = {}
        cls.native = {}
        for name in names:
            clip = cls.clips[name]
            t, tr, mode = read_tracks(a, clip)
            if set(mode.values()) != {"LINEAR"}:
                raise ValueError(f"Unexpected interpolation in {name}")
            cls.clock[name] = t
            cls.tracks[name] = tr
            cls.native[name] = game_keys(clip["extras"], t)
            dense = sample_tracks(a, animations[name], tr, cls.step)
            cls.world[name] = world_matrices(a, dense)

    @unittest.skipUnless(
        os.getenv("JOHN_GAIT_SOURCE"), "Set JOHN_GAIT_SOURCE for the input comparison"
    )
    def test_source_geometry_events_and_other_actions(self):
        old, doc = subset(Path(os.environ["JOHN_GAIT_SOURCE"]), ())
        self.assertEqual([c["name"] for c in doc["animations"]], list(self.clips))
        for key in ("v", "faces", "j", "w", "inv"):
            np.testing.assert_array_equal(getattr(old, key), getattr(self.actor, key))
        for before in doc["animations"]:
            name = before["name"]
            after = self.clips[name]
            self.assertEqual(before["extras"], after["extras"], name)
            times, src, mode = read_tracks(old, before)
            if name in gait.TIMING:
                np.testing.assert_array_equal(
                    times[game_keys(before["extras"], times)],
                    self.clock[name][self.native[name]],
                )
                continue
            t, tr, m = read_tracks(self.actor, after)
            np.testing.assert_array_equal(t, times)
            self.assertEqual(m, mode)
            self.assertEqual(tr.keys(), src.keys())
            for key in tr:
                np.testing.assert_array_equal(
                    tr[key], src[key], err_msg=f"{name} {key}"
                )

    def test_pose_joins_and_retiming(self):
        for name in gait.TIMING:
            gait.check_clock(name, self.clips[name]["extras"])
            self.assertEqual(self.tracks[gait.STAND].keys(), self.tracks[name].keys())
            self.assertGreater(np.diff(self.clock[name]).min(), 0.001)
            w = self.world[name]
            end = w[0] if name in gait.LOOPS else w[-self.step - 1]
            np.testing.assert_allclose(w[-1], end, atol=2e-6)
        for name, (a, b) in gait.JOINS.items():
            w = self.world[name]
            np.testing.assert_allclose(w[0], self.world[a][0], atol=2e-6)
            np.testing.assert_allclose(w[-1], self.world[b][0], atol=2e-6)
        for name, poses in gait.WALK_POSES.items():
            keys = self.native[name][:-1] * self.step
            walk = self.native[WALK][list(poses)] * self.step
            np.testing.assert_allclose(
                self.world[name][keys], self.world[WALK][walk], atol=2e-6
            )

    def test_staff_and_joint_motion(self):
        a = self.actor
        for name in gait.controls():
            w = self.world[name][:: self.step]
            back = w[:, a.names["Spine01"]]
            shaft = w[:, a.names["Staff"]]
            offset = (shaft[:, :3, 3] - back[:, :3, 3]) * self.px
            mount = np.einsum("nji,nj->ni", orientation(back), offset)
            self.assertLess(
                np.linalg.norm(mount - mount.mean(0), axis=1).max(), 1.55, name
            )
            self.assertLess(
                np.linalg.norm(np.diff(mount, axis=0), axis=1).max(), 0.48, name
            )
            for (node, kind), values in self.tracks[name].items():
                if kind != "rotation":
                    continue
                q = Rotation.from_quat(values)
                turn = (q[1:] * q[:-1].inv()).magnitude()
                self.assertLess(np.rad2deg(turn.max()), 11, (name, node))

    def test_ankles_through_swing_and_push_off(self):
        # Measure the shin in the boot's level frame. A good outline can
        # still hide a severely bent ankle when the toe points upward.
        a = self.actor
        bind = a.transforms()
        for side in gait.SIDES:
            foot = a.names[side + "Foot"]
            knee = a.names[side + "Leg"]
            level = Rotation.from_rotvec(gait.SOLES[side]).as_matrix()
            rest = level @ orientation(bind[foot])
            for name in gait.controls():
                w = self.world[name]
                sole = orientation(w[:, foot]) @ rest.T
                shin = w[:, knee, :3, 3] - w[:, foot, :3, 3]
                local = np.einsum("nji,nj->ni", sole, shin)
                pitch = np.arctan2(local[:, 2], local[:, 1])
                roll = np.arctan2(local[:, 0], np.linalg.norm(local[:, 1:], axis=1))
                self.assertLess(np.rad2deg(np.abs(pitch).max()), 35, (name, side))
                self.assertLess(np.rad2deg(np.abs(roll).max()), 15, (name, side))

    def test_flight_and_braking(self):
        for name, until in ((RUN, 17), (SLOWER, 18), (STOP_RUN, 12)):
            w = self.world[name][:: self.step]
            center = center_of_mass(
                self.actor, w, bow=False, quiver=False, hand="Curl2"
            )
            if name == RUN:
                center = np.vstack([center[-2], center])
                free = np.arange(len(center) - 2) % 32
                air = (free < until) | (free > 30)
            else:
                center = center[:-1]
                air = np.arange(1, len(center) - 1) < until
            accel = np.diff(center, n=2, axis=0) / 0.01**2
            expected = np.tile([0.0, -9.81, 0.0], (air.sum(), 1))
            np.testing.assert_allclose(accel[air], expected, atol=0.07, err_msg=name)
            self.assertGreater(accel[:, 1].min(), -9.9)
            self.assertLess(accel[:, 1].max(), 27)

    def sole(self, name, side):
        a = self.actor
        ids = [a.names[side + part] for part in ("Foot", "ToeBase")]
        rows = skin_rows(a, np.flatnonzero(np.isin(self.owner, ids)))
        return self.px * skin_batch(rows, self.world[name][:, a.ids] @ a.inv)

    def test_support_and_rolling_contact(self):
        # The source artwork moves John's supporting foot back by 2.4 pixels
        # per walking pose. Its map distance is a separate four-pixel event.
        for name, start, span, speed in ((WALK, -22, 46, 2.4), (RUN, 49, 13, 7.0)):
            n = len(self.clock[name]) - 1
            for side, offset in zip(gait.SIDES, (start, start + n // 2), strict=True):
                points = self.sole(name, side)
                phase = (np.arange(n) - offset) % n
                keys = np.argsort(phase)[: span + 1]
                p = points[keys * self.step].copy()
                self.assertLess(abs(p[:, :, 1].min(1)).max(), 0.002, (name, side))
                p[:, :, 2] += np.arange(len(p))[:, None] * speed / 4.0
                idx = np.argmin(p[1:, :, 1] + p[:-1, :, 1], axis=1)
                drift = np.diff(p, axis=0)[np.arange(span), idx]
                self.assertLess(np.abs(drift[:, [0, 2]]).max(), 0.003, (name, side))
                low = points[:: self.step][:-1, :, 1].min(1)
                self.assertGreater(low[phase > span].min(), 0.03, (name, side))

    def test_trailing_boot_during_braking(self):
        # Track the low part of the brown boot in the 16-view sprite hull.
        # The two braking actions have different swing times. Compare at the
        # actual sprite keys, including the holds, in registered pixel space.
        for name, keys, depth in (
            (SLOWER, [1, 2, 3], [-21.3, -4.7, 4.0]),
            (STOP_RUN, [2, 3, 4], [-9.1, -5.5, -2.6]),
        ):
            indices = self.native[name][keys] * self.step
            origin = self.world[name][indices, self.actor.names[gait.ORIGIN], :3, 3]
            boot = self.sole(name, "Left")[indices] - origin[:, None] * self.px
            observed = []
            for vertices in boot:
                low = np.quantile(vertices[:, 1], 0.03) + 3.1
                observed.append(vertices[vertices[:, 1] < low, 2].mean())
            np.testing.assert_allclose(observed, depth, atol=3.0, err_msg=name)

    def test_skin_at_exported_keys_and_subframes(self):
        a = self.actor
        hands = [HandClearance(a, side, forearm=True) for side in gait.SIDES]
        legs = []
        for side in gait.SIDES:
            ids = [a.names[side + part] for part in ("Leg", "Foot", "ToeBase")]
            ok = np.isin(self.owner, ids)
            rows, faces = np.unique(
                a.faces[ok[a.faces].all(axis=1)], return_inverse=True
            )
            legs.append((rows, faces.reshape(-1, 3)))
        # Stairs and turns follow exactly the same interpolated walk segments.
        for name in gait.controls():
            w = self.world[name]
            for k, body in enumerate(skin_frames(a, w, self.px)):
                with self.subTest(clip=name, sample=k):
                    self.assertGreater(body[:, 1].min(), -0.035)
                    left, right = [(body[rows], faces) for rows, faces in legs]
                    self.assertFalse(intersects(*left, np.eye(3), *right))
                    for hand in hands:
                        self.assertIsNone(hand.first(body, w[k]))
                    shaft, faces = prop(a, w[k], "Staff", self.px)
                    self.assertFalse(
                        intersects(
                            shaft,
                            faces,
                            orientation(w[k, a.names["Staff"]]),
                            body,
                            a.faces,
                        )
                    )


if __name__ == "__main__":
    unittest.main()

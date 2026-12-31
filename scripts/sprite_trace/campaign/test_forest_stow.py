"""Playback interpolation and optional contact checks on forest Robin."""

import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_stow as stow
import ledge_contact
import sprite_surface as surface
from carryfit import subset
from cast_export import game_keys
from forest_hoist import Lift
from forest_wait import check
from guard_restore_playback import midpoint, read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from skin import skin_frames, skin_rows
from sprite_origin import MAP, NAME
from stock_playback import world_matrices


class LiftTests(unittest.TestCase):
    def setUp(self):
        data = json.loads(Path(stow.__file__).with_suffix(".json").read_bytes())
        self.clips = data["clips"]
        self.paths = data["lifts"]

    def test_set_down_retraces_pickup_and_holds_its_last_sample(self):
        self.assertEqual(set(self.paths), {"LittleJohn", "PeasantC"})
        for who, controls in self.paths.items():
            path = Lift(who, controls, self.clips)
            end = path.end
            phase = np.arange(32 * end + 1) / 32
            positions, up = path.sample(path.up, phase)
            reverse, down = path.sample(path.down, phase[::-1])
            np.testing.assert_array_equal(positions, reverse)
            np.testing.assert_array_equal(up, down)
            np.testing.assert_allclose(path.arc(positions[::32]), 0, atol=1e-10)
            np.testing.assert_array_equal(up[::32], path.ticks[:-1])
            for name, tick in ((path.hold, up[-1]), (path.up, up[-1]), (path.down, 0)):
                offset = 0 if name == path.hold else end
                _, t = path.sample(name, offset + np.linspace(0, 1, 17))
                np.testing.assert_equal(t, tick)

    def test_rejects_bad_clearance_curves(self):
        who = "LittleJohn"
        data = self.paths[who]
        for key, invalid in [
            ("arc", data["arc"][1:]),
            ("arc", np.ones_like(data["arc"])),
            ("arc", [[0, 0, 0], [1, np.nan, 0]]),
            ("gear", [[0, 0, 0], [0, 0.1, 0], [1, 0, 0]]),
            ("gear", [[0, 0, 0], [1, 1, 1]]),
            ("knee", [0, 8, 2]),
            ("knee", [0, 95, 0]),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                Lift(who, {**data, key: invalid}, self.clips)

    def test_rejects_mismatched_clips(self):
        who = "PeasantC"
        for name, field, value in [
            ("BeingDropped", "keys", self.clips["BeingLifted" + who]["keys"]),
            ("BeingDropped", "wait", [3, 2, 1]),
            ("BeingCarried", "keys", [0]),
            ("BeingLifted", "loop", True),
        ]:
            clips = deepcopy(self.clips)
            clips[name + who][field] = value
            with self.assertRaises(ValueError):
                Lift(who, self.paths[who], clips)


class ClockTests(unittest.TestCase):
    def test_ledge_bend_preserves_lengths_and_stops_at_full_reach(self):
        shoulder = np.zeros((2, 3))
        elbow = np.array([[0, 3, 0], [0, 3, 0]], float)
        palm = np.array([[4, 3, 0], [4, 3, 0]], float)
        goal = np.array([[0, 4, 3], [0, 0, 20]], float)
        upper, lower = ledge_contact.redirect(shoulder, elbow, palm, goal)
        u = stow.transform(upper, elbow - shoulder)
        v = stow.transform(lower, palm - elbow)
        np.testing.assert_allclose(np.linalg.norm(u, axis=1), 3)
        np.testing.assert_allclose(np.linalg.norm(v, axis=1), 4)
        np.testing.assert_allclose((u + v)[0], goal[0], atol=1e-7)
        self.assertTrue(6.9 < (u + v)[1, 2] < 7)
        np.testing.assert_allclose((u + v)[1, :2], 0, atol=1e-7)

    def test_ledge_span_rejects_bad_step_keys(self):
        for bad in ([0, 1, 1], [1, 2, 1, 0], [0, 2, 0, 2], [0, 3, 1, 2]):
            with self.assertRaises(ValueError):
                ledge_contact.span(bad, 3)

    def test_floor_switches_at_native_times_and_holds_the_last_state(self):
        extras = {"frames": [[1], [1], [0]], "loop": False}
        times = np.array([0, 0.02, 0.08, 0.1, 0.16, 0.18, 0.2], "<f4")
        flags = [False, True, True]
        points = [None, None, [-0.07, 0.2]]
        tracks = surface.channels(extras, times, flags, points)
        floor = tracks[surface.FLOOR, "scale"]
        edge = tracks[surface.LEDGE, "scale"]
        pos = tracks[surface.LEDGE, "translation"]
        np.testing.assert_array_equal(floor[:, 1], [0, 0, 1, 1, 1, 1, 1])
        np.testing.assert_array_equal(edge[:, 2], [0, 0, 0, 0, 1, 1, 1])
        np.testing.assert_allclose(pos[-1], [0, -0.07, 0.2])
        ring = surface.channels(dict(extras, loop=True), times, flags, points)
        for arr in ring.values():
            np.testing.assert_array_equal(arr[0], arr[-1])
        self.assertFalse(surface.channels(extras, times, [True] * 3, [None] * 3))
        with self.assertRaises(ValueError):
            surface.channels(extras, times, flags, points[1:])
        with self.assertRaises(ValueError):
            surface.channels(extras, times, flags, points[::-1])
        with self.assertRaises(ValueError):
            surface.channels(extras, times, flags, [None, None, [np.nan, 0]])

    def test_ledge_origin_steps_at_the_event(self):
        extras = {"frames": [[0], [2], [1]], "loop": False, "actionDone": 2}
        fit = {"ledge": [2, [0, -72, 0], [0, 0, 0]]}
        times = np.array([0.0, 0.02, 0.04, 0.08, 0.16, 0.24], "<f4")
        anchor = stow.ledge_origin(fit, extras, times, 36)
        np.testing.assert_array_equal(anchor[:, 1], [-2, -2, -2, -2, 0, 0])
        self.assertIsNone(stow.ledge_origin({}, extras, times, 36))
        with self.assertRaises(ValueError):
            stow.ledge_origin(fit, dict(extras, actionDone=1), times, 36)

    def test_irregular_clock_and_hold(self):
        extras = {"frames": [[0], [2], [1]], "loop": False}
        old = np.array([0.0, 0.04, 0.061, 0.10, 0.16, 0.24], "<f4")
        native, times, phase = stow.clock(extras, old, 4)
        np.testing.assert_array_equal(native, old[[0, 1, 4, 5]])
        np.testing.assert_array_equal(old, times[np.searchsorted(times, old)])
        self.assertEqual(len(times), 11)
        self.assertEqual(phase[-2], 2.0)
        values = np.array([[0, 1, 2], [8, 0, 1], [9, 0, 0]], float)
        fit = stow.interpolate(values, "translation", native, times, False)
        np.testing.assert_allclose(fit[[-1, -2]], [values[-1], values[-1]])
        np.testing.assert_allclose(fit[game_keys(extras, times)[:-1]], values)

    def test_quaternion_signs_during_full_turn(self):
        extras = {"frames": [[0]] * 4, "loop": True}
        native, times, phase = stow.clock(extras, np.arange(5) / 25, 8)
        q = Rotation.from_euler("y", [[0], [90], [180], [270]], degrees=True).as_quat()
        q[1] *= -1
        curve = stow.interpolate(q, "rotation", native, times, True)
        actual = Rotation.from_quat(curve)
        angle = (actual[:-1].inv() * actual[1:]).magnitude()
        self.assertTrue(np.all(angle < 0.32))
        self.assertAlmostEqual(angle.sum(), 2 * np.pi)
        self.assertEqual(phase[-1], 4.0)

    def test_rigid_staff_when_chest_turns_and_fitter_flips_endpoints(self):
        base = np.array([[2, 3, 4], [4, 2, 7]], float)
        axes = Rotation.from_euler("yx", [[25, 12], [80, -35]], degrees=True)
        local = np.array([0.5, 0.4, -0.07])
        orientation = Rotation.from_euler("z", [[45], [-135]], degrees=True)
        tr = {
            stow.STAFF_R: (axes * orientation).as_quat(),
            stow.STAFF_T: base + axes.apply(local),
        }
        stow.local_staff(tr, base, axes.as_matrix(), 0)
        np.testing.assert_allclose(tr[stow.STAFF_T], np.tile(local, (2, 1)))
        np.testing.assert_allclose(
            tr[stow.STAFF_R][0], tr[stow.STAFF_R][1], atol=1.0e-7
        )

    def test_invalid_fits(self):
        with self.assertRaises(ValueError):
            stow.unpack({"channels": ["Hips rotation"], "poses": {"0": [1, 2, 3]}})
        with self.assertRaises(ValueError):
            stow.offsets([[0] * 7, [0] * 7], np.array([0.0, 1.0]))
        with self.assertRaises(ValueError):
            stow.clock({"frames": [[1]], "loop": False}, [0.0, 0.08], 0)

    def test_interpolated_registration_on_irregular_transition(self):
        sys = stow.Stowed.__new__(stow.Stowed)
        sys.lifts = {}
        sys.clips = {"stop": {"keys": [4, 7, 9], "loop": False}}
        sys.ids = {4: 0, 7: 1, 9: 2}
        sys.origin = np.zeros((3, 3))
        sys.origin[:2, 1] = [0.08, 0.06]
        extras = {"frames": [[0], [2], [1]], "loop": False}
        times = np.array([0.0, 0.02, 0.04, 0.08, 0.16, 0.24], "<f4")
        curve = sys.registration("stop", extras, times)
        np.testing.assert_allclose(curve[[0, 2, 4, 5], 1], [0.08, 0.06, 0, 0])
        self.assertTrue(np.all(np.diff(curve[:, 1]) <= 0))
        sys.origin[:] = 0
        self.assertIsNone(sys.registration("stop", extras, times))


class DataTests(unittest.TestCase):
    def test_canonical_poses(self):
        data = json.loads(Path(stow.__file__).with_suffix(".json").read_bytes())
        wall = data["clips"]["TransitionClimbingWallUpWaitingCrouched"]["keys"]
        self.assertEqual(
            [k in data["suspended"] for k in wall], [True] * 5 + [False] * 4
        )
        self.assertEqual(set(map(int, data["landings"])), set(wall[5:8]))
        ids, curves = stow.unpack(data)
        self.assertEqual(len(data["clips"]), 64)
        self.assertEqual(len(ids), 183)
        for (name, path), v in curves.items():
            if path == "rotation":
                np.testing.assert_allclose(
                    np.linalg.norm(v, axis=1), 1.0, atol=0.0002, err_msg=name
                )
        used = set()
        for name, c in data["clips"].items():
            self.assertEqual(len(c["wait"]), len(c["keys"]), name)
            used.update(c["keys"])
            if "handhold" in c:
                first, last, before, after = ledge_contact.span(
                    c["handhold"], len(c["keys"])
                )
                self.assertEqual([c["keys"][i] for i in [before, after]], wall[4:6])
                held = c["keys"][first : last + 1]
                self.assertIn(
                    held if before < after else held[::-1], [wall[:7], wall[4:7]]
                )
        self.assertEqual(used, set(ids))
        self.assertEqual(
            data["clips"]["Turning"]["keys"][0],
            data["clips"]["WalkingUpright"]["keys"][0],
        )
        for who in ("LittleJohn", "PeasantC"):
            lift = data["clips"]["BeingLifted" + who]["keys"]
            drop = data["clips"]["BeingDropped" + who]["keys"]
            self.assertEqual(lift, drop[::-1])
            self.assertEqual(data["clips"]["BeingCarried" + who]["keys"], [lift[-1]])


@unittest.skipUnless(
    os.environ.get("FOREST_STOW_GLB"), "Set FOREST_STOW_GLB for the exported actor"
)
class PlaybackTests(unittest.TestCase):
    def test_paired_poses_and_equipment_on_the_return_path(self):
        actor, doc = subset(Path(os.environ["FOREST_STOW_GLB"]), ())
        fits = stow.Stowed(actor)
        clips = {c["name"]: c for c in doc["animations"]}
        rows = skin_rows(actor, np.arange(len(actor.v)))
        sleeves = [HandClearance(actor, s, forearm=True) for s in ("Left", "Right")]
        for lift in dict.fromkeys(fits.lifts.values()):
            paths = {}
            native = {}
            for name in lift.names:
                clip = clips[name]
                times, tr, modes = read_tracks(actor, clip)
                self.assertIn((NAME, "translation"), tr)
                keys = game_keys(clip["extras"], times)
                world = world_matrices(actor, tr)
                paths[name] = world[: keys[-2] + 1]
                native[name] = world[keys[:-1]]
                middle = world_matrices(
                    actor,
                    {
                        key: midpoint(values, key[1] == "rotation", modes[key])
                        for key, values in tr.items()
                    },
                )
                sequence = np.concatenate((world, middle))
                for j, skin in enumerate(skin_frames(actor, sequence, fits.px, rows)):
                    with self.subTest(action=name, sample=j):
                        self.assertGreaterEqual(float(skin[:, 1].min()), -0.01)
                        gap, hits = check(actor, sequence[j], fits.px, skin)
                        self.assertLess(gap, 0.001)
                        self.assertFalse(hits)
                        for sleeve in sleeves:
                            self.assertIsNone(sleeve.first(skin, sequence[j]))
            np.testing.assert_allclose(
                paths[lift.up], paths[lift.down][::-1], atol=2e-5
            )
            np.testing.assert_array_equal(native[lift.up], native[lift.down][::-1])
            np.testing.assert_array_equal(native[lift.up][-1:], native[lift.hold])

    def check_handhold(
        self, actor, px, layout, keys, world, times, tracks, interpolation
    ):
        first, last, _, _ = layout["handhold"]
        middle = {
            key: midpoint(values, key[1] == "rotation", interpolation[key])
            for key, values in tracks.items()
        }
        half = world_matrices(actor, middle)
        half_times = (times[:-1] + times[1:]) * 0.5
        for side in ("Left", "Right"):
            marker = ledge_contact.palm_center(actor, side)

            def centers(poses, side=side, marker=marker):
                hand = poses[:, actor.names[side + "Hand"]]
                return (hand[:, :3, 3] + hand[:, :3, :3] @ marker) * px

            reference = PchipInterpolator(times[keys], centers(world[keys]))
            for t, w in [(times, world), (half_times, half)]:
                use = (t > times[keys[first]]) & (t < times[keys[last]])
                error = np.linalg.norm(centers(w[use]) - reference(t[use]), axis=1)
                self.assertLess(float(error.max()), 0.1, side)

    def test_mounts_and_staff_at_every_exported_sample(self):
        actor, doc = subset(Path(os.environ["FOREST_STOW_GLB"]), ())
        fits = stow.Stowed(actor)
        px = prop_scale(actor, "RobinHood")
        rows = skin_rows(actor, np.arange(len(actor.v)))
        sleeves = [HandClearance(actor, s, forearm=True) for s in ("Left", "Right")]
        clips = {c["name"]: c for c in doc["animations"]}
        for name, layout in fits.clips.items():
            c = clips[name]
            times, tracks, interpolation = read_tracks(actor, c)
            self.assertEqual(
                len(game_keys(c["extras"], times)), len(layout["keys"]) + 1
            )
            world = world_matrices(actor, tracks)
            if "handhold" in layout:
                with self.subTest(action=name):
                    self.check_handhold(
                        actor,
                        px,
                        layout,
                        game_keys(c["extras"], times),
                        world,
                        times,
                        tracks,
                        interpolation,
                    )
            expected = surface.channels(
                c["extras"],
                times,
                [k not in fits.suspended for k in layout["keys"]],
                [fits.landings.get(k) for k in layout["keys"]],
            )
            markers = {
                key for key in tracks if key[0] in (surface.FLOOR, surface.LEDGE)
            }
            self.assertEqual(set(expected), markers)
            for key, values in expected.items():
                self.assertEqual(interpolation[key], "STEP")
                np.testing.assert_array_equal(tracks[key], values)
                if key[1] == "translation":
                    location = world[:, actor.names[key[0]], :3, 3]
                    parent = world[:, actor.names[NAME], :3, 3]
                    np.testing.assert_allclose(location - parent, values, atol=1e-6)
            origin = fits.registration(name, c["extras"], times)
            if origin is not None:
                np.testing.assert_allclose(
                    tracks[NAME, "translation"], origin, atol=1e-7
                )
            else:
                self.assertNotIn((NAME, "translation"), tracks)
            anchor = stow.ledge_origin(layout, c["extras"], times, px)
            if anchor is not None:
                np.testing.assert_allclose(
                    tracks[MAP, "translation"], anchor, atol=1e-7
                )
                self.assertEqual(interpolation[MAP, "translation"], "STEP")
                keys = game_keys(c["extras"], times)
                joints = world[keys, actor.names["Hips"], :3, 3] * px
                self.assertLess(
                    np.linalg.norm(np.diff(joints, axis=0), axis=1).max(), 23
                )
            else:
                self.assertNotIn((MAP, "translation"), tracks)
            for i, skin in enumerate(skin_frames(actor, world, px, rows)):
                with self.subTest(action=name, sample=i):
                    gap, hits = check(actor, world[i], px, skin)
                    self.assertLess(gap, 0.001)
                    self.assertFalse(hits)
                    if layout.get("checkArms"):
                        for sleeve in sleeves:
                            self.assertIsNone(sleeve.first(skin, world[i]))

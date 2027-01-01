"""Exercise the idle turn through native frames and interpolated GLB playback."""

import json
import os
import unittest
from pathlib import Path

import numpy as np

import town_stance
from archer_restore_wood import DEPTH, TIP
from carryfit import subset
from forest_fall import check_clock
from guard_restore_playback import read_tracks
from halberd import prop_scale
from mesh_contacts import first_pair
from repair_cast import tracks_for
from skin import skin_frames, skin_rows
from sling_clearance import prop
from stock_playback import sample_tracks, world_matrices
from town_case import SEAT
from town_pose import GEAR, ORIGIN, QUIVER, RIGID, STOWED, controls
from town_stance import ACTIONS, CLOCK, IDLE, PHASE, poses


class Controls(unittest.TestCase):
    def data(self):
        return json.loads(Path(town_stance.__file__).with_suffix(".json").read_bytes())

    def test_return_turn(self):
        expected = controls(self.data(), 7)
        np.testing.assert_allclose(poses(CLOCK), expected[PHASE], atol=1e-8)
        for t in (12, 40):
            a, b = poses([t, t + 13])
            np.testing.assert_allclose(a, b, atol=1e-8)

    def test_rejects_bad_channels(self):
        for key in ("bow", "scabbard", "quiver"):
            row = self.data()
            row[key][2][3:] = [-x for x in row[key][2][3:]]
            with self.assertRaisesRegex(ValueError, "continuous arc"):
                controls(row, 7)
        row = self.data()
        row["fingers"][0][1] = -0.5
        with self.assertRaisesRegex(ValueError, "Finger closure"):
            controls(row, 7)
        with self.assertRaisesRegex(ValueError, "channels"):
            controls(self.data(), 7, drawn=True)
        row = self.data()
        row["joints"]["LeftHand"][0][0] = np.nan
        with self.assertRaisesRegex(ValueError, "finite"):
            controls(row, 7)


def check_gear(test, actor, w, px, *, drawn=False, bow=STOWED, tolerance=0.01):
    """Check object scale, the two string pins, shared knot and sword seat."""

    def gap(a, b):
        test.assertLess(np.linalg.norm(a - b, axis=1).max() * px, tolerance)

    for name, scale in (
        ("Scabbard", RIGID),
        ("Sword", RIGID),
        ("Quiver", QUIVER),
        ("Bow", bow),
    ):
        actual = np.linalg.norm(w[:, actor.names[name], :3, :3], axis=1)
        np.testing.assert_allclose(
            actual, np.broadcast_to(scale, actual.shape), atol=2e-6
        )
    if not drawn:
        case = w[:, actor.names["Scabbard"]]
        sword = w[:, actor.names["Sword"]]
        gap(sword[:, :3, 3], case[:, :3, 3] + SEAT * case[:, :3, 1])
        np.testing.assert_allclose(
            sword[:, :3, :3], case[:, :3, :3] * [-1.0, -1.0, 1.0], atol=3e-6
        )
    stave = w[:, actor.names["Bow"]]
    knot = stave[:, :3, 3] - DEPTH * stave[:, :3, 2]
    for name, sign in (("Upper string", 1), ("Lower string", -1)):
        line = w[:, actor.names[name]]
        pin = knot + sign * TIP * stave[:, :3, 1]
        gap(line[:, :3, 3], pin)
        gap(line[:, :3, 3] + 1.79 * line[:, :3, 1], knot)


def check_clear(test, actor, world, px, *, label=IDLE):
    """Test the actual skinned triangles and the long segments of the string."""
    rows = skin_rows(actor, np.arange(len(actor.v)))
    for k, (frame, body) in enumerate(
        zip(world, skin_frames(actor, world, px, rows), strict=True)
    ):
        parts = {"body": (body, actor.faces)}
        for name in GEAR:
            v, f = prop(actor, frame, name, px)
            test.assertGreater(v[:, 1].min(), -0.002, (label, k, name))
            for other, mesh in parts.items():
                if name.endswith("string") and (
                    other.endswith("string") or other == "Bow"
                ):
                    continue
                axes = frame[actor.names[name], :3, :3]
                test.assertIsNone(
                    first_pair(v, f, axes, *mesh), (label, k, name, other)
                )
            parts[name] = v, f
        test.assertLess(abs(body[:, 1].min()), 0.002, (label, k, "support"))


@unittest.skipUnless(os.getenv("TOWN_STANCE"), "Set TOWN_STANCE to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        actor, doc = subset(Path(os.environ["TOWN_STANCE"]), (IDLE,))
        cls.actor = actor
        cls.px = prop_scale(actor, "RobinTown")
        cls.clip = next(c for c in doc["animations"] if c["name"] == IDLE)
        c = next(c for c in actor.a.animations if c.name == IDLE)
        tr = sample_tracks(actor, c, tracks_for(actor, c), 4)
        cls.world = world_matrices(actor, tr)

    def test_clock_and_loop(self):
        check_clock(IDLE, self.clip["extras"], ACTIONS, loop=True)
        t, tracks, _ = read_tracks(self.actor, self.clip)
        np.testing.assert_array_equal(t, (np.arange(CLOCK[-1] + 1) / 25).astype("<f4"))
        for key, values in tracks.items():
            np.testing.assert_allclose(
                values[0], values[-1], atol=2e-6, err_msg=str(key)
            )
        self.assertIn((ORIGIN, "translation"), tracks)

    def test_foot_lock_and_moving_equipment(self):
        for side in ("Left", "Right"):
            p = self.world[:, self.actor.names[side + "Foot"], :3, 3] * self.px
            self.assertLess(np.ptp(p, axis=0).max(), 0.04)
        check_gear(self, self.actor, self.world, self.px)

    def test_clearance(self):
        # Deduplicate the long holds while keeping every distinct quarter tick.
        _, k = np.unique(
            self.world.reshape(len(self.world), -1), return_index=True, axis=0
        )
        check_clear(self, self.actor, self.world[np.sort(k)], self.px)

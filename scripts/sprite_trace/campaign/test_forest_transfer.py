"""Motion, contacts and timing for the two-handed forest bow transfer."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_bow_path as path
import forest_contacts
import forest_transfer as fit
from carryfit import subset
from forest_fingers import Surface
from forest_grasp import project
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from mesh_contacts import first_self_pair
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class TransferControls(unittest.TestCase):
    def test_project_keeps_lengths_and_respects_open_hand(self):
        basis = np.tile(np.eye(3), (2, 4, 1, 1))
        links = np.tile([[1, 0, 0], [0, -2, 0], [1, -2, 1], [1, 0, 0]], (2, 1, 1))
        pole = np.array([0, 0, 1.0])
        target = links.sum(1) + [0.2, 0, 0.1]
        tangent = np.tile([0, 0.6, 0.8], (2, 1))
        pose = project(basis, links, pole, target, tangent, np.array([1.0, 0.0]))
        np.testing.assert_array_equal(pose[1], basis[1])
        np.testing.assert_allclose(np.linalg.det(pose), 1.0, atol=1e-8)
        np.testing.assert_allclose(pose[0, 3] @ pole, tangent[0], atol=4e-6)
        end = (pose[0] @ links[0, ..., None]).sum(axis=0).ravel()
        np.testing.assert_allclose(end, target[0], atol=4e-6)

    def test_handoffs(self):
        data = fit.controls()
        p = np.arange(9 * fit.STEPS + 1) / fit.STEPS
        hands = []
        for side in path.SIDES:
            ready, grip, distance, weight = fit.opening(side, p, data[side]["windows"])
            held = path.held(side, p)
            hands.append(held)
            np.testing.assert_array_equal(grip == 1, held)
            np.testing.assert_allclose(ready[held], 1)
            np.testing.assert_allclose(weight[held], 1)
            np.testing.assert_allclose(distance[held], 0)
            controls = np.asarray(data[side]["rotations"]).reshape(-1, 4, 4)
            self.assertEqual(len(controls), 9 * data["knotsPerFrame"] + 1)
            np.testing.assert_allclose(np.linalg.norm(controls, axis=2), 1, atol=1e-6)
            y = path.station(side, p)
            self.assertLess(np.abs(y).max(), path.HALF)
            # Even at an overturned wrist the palm follows the limb tangent.
            normal = np.stack((0 * y, 2 * path.DEPTH * y / path.HALF**2, 0 * y + 1), -1)
            np.testing.assert_allclose(np.sum(path.axis(side, p) * normal, axis=1), 0)
        right, left = hands
        np.testing.assert_array_equal(right | left, p >= 2)
        np.testing.assert_array_equal(p[right & left], [4, 6])
        np.testing.assert_allclose(path.point("Left", p[p >= 6]), 0, atol=1e-12)

    def test_catch_detects_both_palms_and_wrong_timing(self):
        names = {
            node: i
            for i, node in enumerate(
                (
                    "Bow",
                    "LeftGrasp",
                    "LeftHand",
                    "LeftCurl1",
                    "RightGrasp",
                    "RightHand",
                    "RightCurl1",
                )
            )
        }
        world = np.tile(np.eye(4), (2, len(names), 1, 1))
        phase = np.array([4.0, 6.0])
        for side in path.SIDES:
            world[:, names[side + "Grasp"], :3, 3] = path.point(side, phase) / 34
            world[:, names[side + "Curl1"], :3, :3] = Rotation.from_rotvec(
                [0.6, 0, 0]
            ).as_matrix()
        world[0, names["RightGrasp"], 0, 3] = 2 / 34
        active, gaps = path.contacts(world, names, phase, 34)
        self.assertTrue(active.all())
        np.testing.assert_allclose(gaps, [[2, 0], [0, 0]], atol=1e-6)
        world[0, names["RightCurl1"]] = np.eye(4)
        with self.assertRaisesRegex(ValueError, "Right hand"):
            path.contacts(world, names, phase, 34)
        with self.assertRaises(ValueError):
            path.articulated({("RightCurl1", "translation")})
        with self.assertRaises(ValueError):
            path.point("Left", -0.5)


@unittest.skipUnless(
    os.getenv("FOREST_TRANSFER"), "Set FOREST_TRANSFER to the exported GLB"
)
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["FOREST_TRANSFER"])
        cls.actor, doc = subset(cls.src, (fit.IDLE, fit.EQUIP, fit.STOW))
        cls.clips = {c.name: c for c in cls.actor.a.animations}
        cls.data = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(cls.actor, "RobinHood")

    def motion(self, name):
        a = self.actor
        c = self.data[name]
        times, tr, _ = read_tracks(a, c)
        phase = game_keys(c["extras"], times)
        if name == fit.IDLE:
            self.assertTrue(c["extras"]["loop"])
            np.testing.assert_array_equal(phase, np.arange(13) * 4)
        else:
            self.assertFalse(c["extras"]["loop"])
            self.assertTrue(path.articulated(tr))
            np.testing.assert_array_equal(
                phase,
                np.r_[np.arange(len(path.ORDER[name])) * fit.STEPS, len(times) - 1],
            )
        w = world_matrices(a, sample_tracks(a, self.clips[name], tr, 2))
        np.testing.assert_allclose(w[-1], w[0 if name == fit.IDLE else -3], atol=2e-6)
        return w if name == fit.IDLE else w[:-2]

    def test_reverse_and_idle_seam(self):
        a = self.actor
        equip = self.motion(fit.EQUIP)
        stow = self.motion(fit.STOW)
        idle = self.motion(fit.IDLE)
        step = 2 * fit.STEPS
        np.testing.assert_allclose(stow, equip[step : 8 * step + 1][::-1], atol=2e-6)
        # The projectile is invisible until loading. Its position has no
        # shared role during this transition.
        arrow = a.names["ExtractionArrow"]
        for sequence in (equip, idle):
            self.assertFalse(sequence[:, arrow, :3, :3].any())
        keep = np.arange(len(a.nodes)) != arrow
        np.testing.assert_allclose(idle[0, keep], equip[0, keep], atol=2e-6)
        p = np.arange(len(equip)) / step
        active, gaps = path.contacts(equip, a.names, p, self.px)
        self.assertLess(gaps[active].max(), 0.01)

    @unittest.skipUnless(
        os.getenv("FOREST_FINGERS"), "Set FOREST_FINGERS to compare clocks"
    )
    def test_original_clocks_and_events(self):
        original, doc = subset(Path(os.environ["FOREST_FINGERS"]), ())
        self.assertEqual(list(self.data), [c["name"] for c in doc["animations"]])
        for clip in doc["animations"]:
            name = clip["name"]
            out = self.data[name]
            self.assertEqual(out["extras"], clip["extras"], name)
            before = original.get(clip["samplers"][0]["input"]).ravel()
            after = self.actor.get(out["samplers"][0]["input"]).ravel()
            np.testing.assert_array_equal(
                after[game_keys(out["extras"], after)],
                before[game_keys(clip["extras"], before)],
                err_msg=name,
            )
            self.assertTrue(np.isin(before, after).all(), name)

    @unittest.skipUnless(
        os.getenv("FOREST_TRANSFER_DENSE"), "Enable the full triangle audit"
    )
    def test_finger_clearance(self):
        actor = self.actor
        world = self.motion(fit.EQUIP)
        for side in path.SIDES:
            hand = HandClearance(actor, side)
            patch = Surface.weld(actor.v[hand.vertices], hand.glove)
            rows = skin_rows(actor, hand.vertices[patch.first])
            skin = skin_batch(rows, world[:, actor.ids] @ actor.inv) * 100
            for index, v in enumerate(skin):
                self.assertIsNone(first_self_pair(v, patch.faces), (side, index))

    @unittest.skipUnless(
        os.getenv("FOREST_TRANSFER_DENSE"), "Enable the full triangle audit"
    )
    def test_equipment_clearance(self):
        count, worst = forest_contacts.check(self.src, samples=2, transfer_only=True)
        self.assertEqual(count, 2 * (433 + 337 + 48))
        self.assertLess(worst[:3].max(), 0.01)

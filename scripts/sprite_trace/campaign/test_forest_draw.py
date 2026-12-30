"""Contacts, arrow orientation and grounded playback of the forest draw."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_arrow as arrow
import forest_contacts
import forest_draw as draw
import forest_stance as stance
from carryfit import subset
from forest_archery import HIGH, LEVEL, LOWER, RAISE
from forest_bow_path import EQUIP
from forest_fingers import Surface
from forest_load import LOAD, UNLOAD
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from mesh_contacts import first_self_pair
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class DrawControls(unittest.TestCase):
    def test_reverse_loading_clock(self):
        take = draw.indices(LOAD)
        put = draw.indices(UNLOAD)
        np.testing.assert_array_equal(take, np.arange(6 * draw.STEPS + 1))
        np.testing.assert_array_equal(
            put[:: draw.STEPS], np.array([5, 3, 2, 1, 0]) * draw.STEPS
        )
        self.assertEqual(put[draw.STEPS // 2], 4 * draw.STEPS)
        self.assertEqual(draw.indices(RAISE)[0], take[-1])
        np.testing.assert_array_equal(draw.indices(LOWER), draw.indices(RAISE)[::-1])
        for name, path in ((LOAD, take), (UNLOAD, put)):
            for k, phase in enumerate(path):
                self.assertEqual(
                    forest_contacts.loading_state(name, k, draw.STEPS, pickup=True),
                    (phase > draw.STEPS, phase >= 4 * draw.STEPS),
                )

    def test_arrow_turns_parallel_to_bow(self):
        angles = np.deg2rad(np.arange(-40, 45, 5))
        v = np.column_stack((np.sin(angles), np.cos(angles), 0 * angles))
        up = np.tile([0.0, 1.0, 0.0], (len(v), 1))
        q = arrow.rotation(v, up, len(v) - 1)
        np.testing.assert_allclose(q.as_matrix()[:, :, 1], v, atol=1.0e-8)
        speed = (q[1:] * q[:-1].inv()).magnitude()
        np.testing.assert_allclose(np.rad2deg(speed), 5.0)
        with self.assertRaises(ValueError):
            arrow.rotation(v, up, 0)

    def test_metal_point_does_not_move_nock(self):
        length = np.linspace(0.24, arrow.LENGTH, 12)
        fraction = np.linspace(0.0, 1.0, len(length))
        factor, shift = arrow.emergence(length, fraction)
        reach = (arrow.SHAFT + arrow.TIP) * factor
        np.testing.assert_allclose(reach + factor * shift, length)
        np.testing.assert_allclose(shift - arrow.TIP * fraction, -arrow.TIP)
        self.assertEqual(shift[-1], 0.0)
        with self.assertRaises(ValueError):
            arrow.emergence(0.8, 1.1)

    def test_arrow_components(self):
        verts = np.zeros((6, 3))
        verts[:, 1] = [-0.54, -0.54, -0.035, -0.044, -0.044, 0.0]
        faces = np.array([[0, 1, 2], [5, 4, 3]])
        np.testing.assert_array_equal(arrow.point_faces(verts, faces), [False, True])
        with self.assertRaises(ValueError):
            arrow.point_faces(verts, np.vstack((faces, [1, 2, 3])))

    def test_planted_stance(self):
        phase = np.arange(0.0, 17.01, 0.125)
        for side in stance.SOLES:
            x, z, yaw, _, lift, dip = stance.step(side, phase)
            still = phase >= 9
            for channel in (x, z, yaw, lift, dip):
                self.assertLess(np.ptp(channel[still]), 1.0e-6)
            self.assertLess(np.max(np.abs(lift[still])), 1.0e-6)
            self.assertGreater(lift.max(), 1.0)
        self.assertLess(stance.floor(phase).max(), 0.0)


@unittest.skipUnless(os.getenv("FOREST_DRAW"), "Set FOREST_DRAW to the exported GLB")
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["FOREST_DRAW"])
        cls.actor, doc = subset(cls.src, (EQUIP, *draw.ORDERS))
        cls.clips = {c.name: c for c in cls.actor.a.animations}
        cls.data = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(cls.actor, "RobinHood")

    def motion(self, name):
        times, tr, _ = read_tracks(self.actor, self.data[name])
        if name != EQUIP:
            order = draw.ORDERS[name]
            indices = game_keys(self.data[name]["extras"], times)
            np.testing.assert_array_equal(
                indices, np.r_[np.arange(len(order)) * draw.STEPS, len(times) - 1]
            )
        values = sample_tracks(self.actor, self.clips[name], tr, 2)
        return world_matrices(self.actor, values)[:-2]

    def test_shared_poses(self):
        a = self.actor
        equip = self.motion(EQUIP)
        load = self.motion(LOAD)
        raise_bow = self.motion(RAISE)
        keep = [
            i
            for i, n in enumerate(a.nodes)
            if n.name not in (arrow.ARROW, arrow.NOCK, arrow.POINT)
        ]
        np.testing.assert_allclose(equip[-1, keep], load[0, keep], atol=2.0e-6)
        np.testing.assert_allclose(load[-1], self.motion(LEVEL)[0], atol=2.0e-6)
        np.testing.assert_allclose(raise_bow[-1], self.motion(HIGH)[0], atol=2.0e-6)
        np.testing.assert_allclose(load[-1], raise_bow[0], atol=2.0e-6)
        np.testing.assert_allclose(raise_bow, self.motion(LOWER)[::-1], atol=2.0e-6)
        np.testing.assert_allclose(
            self.motion(UNLOAD)[::2], load[draw.indices(UNLOAD) * 2], atol=2.0e-6
        )

    def test_pickup_in_playback(self):
        names = self.actor.names
        for name in (LOAD, UNLOAD):
            w = self.motion(name)
            shaft = w[:, names[arrow.ARROW]]
            grasp = w[:, names["RightGrasp"], :3, 3]
            tail = shaft[:, :3, 3] - 0.54 * shaft[:, :3, 1]
            show = np.linalg.norm(shaft[:, :3, 1], axis=1) > 1.0e-6
            gap = np.linalg.norm(tail - grasp, axis=1) * self.px
            self.assertLess(gap[show].max(), 0.03, name)
            self.assertLess(gap[::2][show[::2]].max(), 0.0001, name)
            point = w[:, names[arrow.POINT]]
            self.assertFalse(point[~show, :3, :3].any())
            q = Rotation.from_matrix(w[:, names[arrow.NOCK], :3, :3])
            speed = (q[1:] * q[:-1].inv()).magnitude()
            self.assertLess(np.rad2deg(speed).max(), 10.0, name)

    def test_ground(self):
        actor = self.actor
        for side in stance.SOLES:
            foot = actor.names[side + "Foot"]
            for name in (LOAD, RAISE):
                w = self.motion(name)
                planted = w[:, foot, :3, 3][:, [0, 2]]
                self.assertLess(np.ptp(planted, axis=0).max() * self.px, 0.004)
            boot = actor.names[side + "ToeBase"]
            influence = (
                actor.w * np.isin(np.asarray(actor.ids)[actor.j], [foot, boot])
            ).sum(1)
            rows = skin_rows(actor, np.flatnonzero(influence > 0.55))
            for name in (EQUIP, LOAD, RAISE):
                w = self.motion(name)
                sole = (
                    skin_batch(rows, w[:, actor.ids] @ actor.inv)[:, :, 1].min(1)
                    * self.px
                )
                self.assertGreater(sole.min(), -0.01, (side, name))
                if name != EQUIP:
                    self.assertLess(sole.max(), 0.01, (side, name))

    @unittest.skipUnless(
        os.getenv("FOREST_DRAW_DENSE"), "Enable the full triangle audit"
    )
    def test_finger_clearance(self):
        actor = self.actor
        w = np.concatenate([self.motion(n) for n in (LOAD, UNLOAD, RAISE)])
        for side in stance.SOLES:
            hand = HandClearance(actor, side)
            patch = Surface.weld(actor.v[hand.vertices], hand.glove)
            rows = skin_rows(actor, hand.vertices[patch.first])
            skin = skin_batch(rows, w[:, actor.ids] @ actor.inv) * 100
            for k, v in enumerate(skin):
                self.assertIsNone(first_self_pair(v, patch.faces), (side, k))

    @unittest.skipUnless(
        os.getenv("FOREST_DRAW_DENSE"), "Enable the full triangle audit"
    )
    def test_equipment_clearance(self):
        count, _ = forest_contacts.check(self.src, samples=2, draw_only=True)
        self.assertEqual(count, 2 * sum(len(draw.indices(n)) for n in draw.ORDERS))

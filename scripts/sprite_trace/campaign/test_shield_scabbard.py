"""Audit the hanging sword on native keys and during GLB interpolation."""

import json
import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from carryfit import subset
from halberd import prop_scale
from mesh_contacts import intersects
from reconstruct_sheath_mesh import hanger
from repair_cast import tracks_for
from repair_staff import P
from scabbard_trace import tip
from shield_scabbard import (
    DATA,
    LENGTH,
    SEAT,
    STUD,
    TAB,
    attachment,
    check_seat,
    frame,
)
from skin import skin_frames, skin_rows
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class Frame(unittest.TestCase):
    def test_trace_with_occlusion_and_independent_crop_offsets(self):
        hip = np.array([1.0, 31.0, 1.0])
        target = np.array([10.8, 7.4, -5.7])
        images = []
        for i, camera in enumerate(P):
            x, y = -22 + i % 4, -36 + i % 3
            row, col = np.mgrid[:47, :48]
            pts = np.stack([x + 0.5 + col, y + 0.5 + row], axis=-1)
            delta = pts - camera @ target
            shaft = camera @ (hip + [6.0, 1.0, 0.0] - target)
            t = ((delta @ shaft) / (shaft @ shaft)).clip(0, 1)
            line = np.linalg.norm(delta - t[..., None] * shaft, axis=-1) < 1.0
            rgb = np.zeros((*line.shape, 3), dtype="u1")
            rgb[line] = [68, 32, 8]
            if i % 4 == 0:
                # Four views have the tip behind a leg.
                hidden = np.linalg.norm(delta, axis=-1) < 5
                rgb[hidden] = [156, 156, 163]
                line |= hidden
            images.append((rgb, line, x, y))
        q, _, margin = tip(images, hip)
        self.assertLess(float(np.linalg.norm(q - target)), 1.2)
        self.assertGreater(margin, 3)
        with self.assertRaises(ValueError):
            tip(images[:-1], hip)

    def test_native_axes_and_roll(self):
        points = np.array([[0, LENGTH, 0, 0, 0, 0, t] for t in (0, -90)])
        p, r = frame(points)
        np.testing.assert_allclose(r[0], np.eye(3))
        np.testing.assert_allclose(r[1, :, 0], [0, 0, 1], atol=1e-8)
        np.testing.assert_allclose(p - r[:, :, 1] * LENGTH, 0)
        np.testing.assert_allclose(np.linalg.det(r), 1)
        with self.assertRaises(ValueError):
            frame(points + np.array([0, 2, 0, 0, 0, 0, 0]))

    def test_fit_table(self):
        records = json.loads(DATA.read_text())["actions"]
        self.assertEqual(len(records), 17)
        self.assertEqual(len({row["action"] for row in records.values()}), len(records))
        for name, row in records.items():
            samples = np.array(row["samples"])
            with self.subTest(action=name):
                self.assertEqual(samples.shape, (len(row["ticks"]) - 1, 7))
                self.assertTrue(np.all(np.diff(row["ticks"]) > 0))
                p, r = frame(samples)
                np.testing.assert_allclose(
                    p - r[:, :, 1] * LENGTH, samples[:, 3:6], atol=0.0002
                )
                self.assertLess(float(np.max(abs(r[:, 1, 0]))), 0.5)

    def test_tab_runs_from_collar_to_waist(self):
        rest = np.zeros((1, 3))
        belt = np.array([[[0.0, 1.52, 1.05]]])
        r, scale = attachment(belt, rest)
        np.testing.assert_allclose(
            STUD + r[0, :, 1] * 3 * scale[0, 1], [0.0, 1.52, 1.23]
        )
        np.testing.assert_allclose(np.linalg.det(r), 1)
        pos, n, colors, indices = hanger(32.0)
        f = indices.reshape(-1, 3)
        x, y, z = pos[f].transpose(1, 0, 2)
        self.assertTrue(np.all(np.sum(np.cross(y - x, z - x) * n[f[:, 0]], axis=1) > 0))
        self.assertEqual(colors.shape, pos.shape)
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1, atol=1e-6)

    def test_exclude_drawn_hidden_or_held_weapon(self):
        tr = {(s, "scale"): np.ones((1, 3)) for s in ("Scabbard", "Sword")}
        tr["Scabbard", "rotation"] = [[0, 0, 0, 1]]
        tr["Sword", "rotation"] = [[0, 0, 1, 0]]
        tr["Scabbard", "translation"] = np.zeros((1, 3))
        tr["Sword", "translation"] = np.array([[0, SEAT, 0]])
        check_seat(tr, 1)
        for key, value in [
            (("Scabbard", "scale"), np.zeros((1, 3))),
            (("Sword", "translation"), np.array([[0, 8, 0]])),
            (("RightCurl1", "rotation"), [[0.2, 0, 0, 0.98]]),
        ]:
            with self.assertRaises(ValueError):
                check_seat({**tr, key: value}, 1)


def channels(model, clip):
    result = {}
    for channel in clip["channels"]:
        target = channel["target"]
        sampler = clip["samplers"][channel["sampler"]]
        key = (model.nodes[target["node"]]["name"], target["path"])
        result[key] = (
            sampler.get("interpolation", "LINEAR"),
            model.get(sampler["input"]).tobytes(),
            model.get(sampler["output"]).tobytes(),
        )
    return result


def mesh(actor, name, px):
    index = actor.names[name]
    shape = actor.a.meshes[actor.nodes[index].mesh]
    points = []
    faces = []
    start = 0
    for part in shape.primitives:
        v = actor.get(part.attributes.POSITION)
        points.append(v.astype(float) * px)
        faces.append(actor.get(part.indices).reshape(-1, 3).astype("u4") + start)
        start += len(v)
    xyz = np.vstack(points)
    f = np.vstack(faces)

    def at(m):
        return xyz @ m[index, :3, :3].T + m[index, :3, 3] * px, f

    return at


@unittest.skipUnless(
    os.getenv("SHIELD_BELT") and os.getenv("SHIELD_SPRITE"),
    "Set SHIELD_SPRITE and SHIELD_BELT to audit the exported animation tracks",
)
class Playback(unittest.TestCase):
    def test_only_seated_weapon_and_hanger_tracks_change(self):
        a, b = [Model(Path(os.environ[k])) for k in ("SHIELD_SPRITE", "SHIELD_BELT")]
        self.assertEqual(a.nodes, b.nodes[:-1])
        self.assertEqual(b.nodes[-1]["name"], TAB)
        self.assertEqual(b.nodes[-1]["scale"], [0, 0, 0])
        self.assertEqual(a.doc["materials"], b.doc["materials"][:-1])
        self.assertEqual(a.doc["extensions"], b.doc["extensions"])
        data = json.loads(DATA.read_text())["actions"]
        seen = set()
        for old, new in zip(a.doc["animations"], b.doc["animations"], strict=True):
            name = old["name"]
            self.assertEqual(name, new["name"])
            self.assertEqual(old["extras"], new["extras"])
            before, after = channels(a, old), channels(b, new)
            if name in data:
                seen.add(name)
                for bone in ("Scabbard", "Sword"):
                    for path in ("rotation", "translation"):
                        key = (bone, path)
                        self.assertEqual(before.pop(key)[:2], after.pop(key)[:2])
                for path in ("rotation", "translation", "scale"):
                    self.assertEqual(
                        after.pop((TAB, path))[:2], before["Sword", "scale"][:2]
                    )
            self.assertEqual(before.keys(), after.keys())
            for key, track in before.items():
                self.assertTrue(track == after[key], (name, key))
        self.assertEqual(seen, set(data))

    def test_contact_and_tip_error(self):
        data = json.loads(DATA.read_text())["actions"]
        actor, _ = subset(Path(os.environ["SHIELD_BELT"]), tuple(data))
        px = prop_scale(actor, "Soldier A00")
        parts = [mesh(actor, name, px) for name in ("Scabbard", "Sword", "Shield", TAB)]
        steps = int(os.environ.get("SHIELD_SAMPLES", "2"))
        self.assertGreater(steps, 0)
        sc, sw, tab = [actor.names[key] for key in ("Scabbard", "Sword", TAB)]
        rows = skin_rows(actor, np.arange(len(actor.v)))
        body_faces = np.ascontiguousarray(actor.faces, dtype="u4")
        count = 0
        for clip in actor.a.animations:
            if clip.name not in data:
                continue
            tr = tracks_for(actor, clip)
            check_seat(tr, px)
            times = actor.get(clip.samplers[0].input).ravel()
            ids = game_keys(clip.extras, times)[:-1] * steps
            w = world_matrices(actor, sample_tracks(actor, clip, tr, steps))
            p = w[:, sc, :3, 3] * px
            r = w[:, sc, :3, :3]
            target = np.asarray(data[clip.name]["targets"])
            tip = p[ids] - LENGTH * r[ids, :, 1]
            self.assertLess(np.linalg.norm(tip - target, axis=1).max(), 1.2, clip.name)
            np.testing.assert_allclose(w[:, sw, :3, :3], r * [-1, -1, 1], atol=1e-5)
            self.assertLess(
                np.linalg.norm(
                    p + SEAT * r[:, :, 1] - w[:, sw, :3, 3] * px, axis=1
                ).max(),
                0.06,
                clip.name,
            )
            self.assertLess(
                np.linalg.norm(p + r @ STUD - w[:, tab, :3, 3] * px, axis=1).max(),
                0.04,
                clip.name,
            )
            for k, vertices in enumerate(skin_frames(actor, w, px, rows)):
                label = (clip.name, k / steps)
                body = (vertices, body_faces)
                case, blade, board, strap = [part(w[k]) for part in parts]

                def hit(x, y, axes=r[k].T):
                    return intersects(*x, axes, *y)

                for gear in (case, blade):
                    self.assertFalse(hit(gear, body), label)
                    self.assertFalse(hit(gear, board), label)
                self.assertFalse(hit(strap, blade), label)
                self.assertFalse(hit(strap, board), label)
                self.assertTrue(hit(strap, case), label)
                self.assertTrue(hit(strap, body), label)
            count += len(ids)
        self.assertEqual(count, 128)

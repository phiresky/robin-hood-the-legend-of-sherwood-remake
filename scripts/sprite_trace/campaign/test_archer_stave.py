"""Exercise the actual longbow geometry, including the neutral pose."""

import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import archer_stave as stave
from archer_restore_wood import TIP, bow


def sample(lengths, **kw):
    rng = np.random.default_rng(746)
    count = len(lengths)
    basis = Rotation.random(count, random_state=rng)
    center = rng.uniform(-0.4, 0.4, (count, 3))
    tr = {
        ("Bow", "translation"): center,
        ("Bow", "rotation"): basis.as_quat(),
        ("Bow", "scale"): np.broadcast_to(stave.BOW, (count, 3)),
    }
    nock = stave.draw(tr, lengths, **kw)
    return tr, nock


class Mechanics(unittest.TestCase):
    def test_constant_length(self):
        lengths = np.linspace(stave.REST, 0.88, 257)
        path, nock = stave.bend(lengths)
        points = stave.sections()
        np.testing.assert_array_equal(path[0], points[1:])
        self.assertTrue(np.all(np.diff(path[:, -1, 0]) < 0))
        self.assertTrue(np.all(np.diff(path[:, -1, 1]) < 0))
        start = np.broadcast_to(points[0], (len(lengths), 1, 2))
        segments = np.diff(np.concatenate((start, path), axis=1), axis=1)
        lengths = np.linalg.norm(np.diff(points, axis=0), axis=1)
        actual = np.linalg.norm(segments, axis=2)
        np.testing.assert_allclose(
            actual, np.broadcast_to(lengths, actual.shape), atol=1e-12
        )
        for sign, _ in stave.ENDS:
            gap = path[:, -1] * [sign, 1] - nock[:, 1:]
            np.testing.assert_allclose(
                np.linalg.norm(gap, axis=1),
                stave.HALF + sign * stave.OFFSET,
                rtol=0,
                atol=1e-12,
            )

    def test_tip_rings_anchor_cord(self):
        lengths = np.linspace(stave.REST, 0.86, 33)
        tr, target = sample(lengths)
        wood = bow()[0].astype("f")
        rings = wood[:-2].reshape(-1, 16, 3)[:, [0, 8]].mean(1)
        slots, weights = stave.binding(wood, 34)
        np.testing.assert_allclose(weights.sum(1), 1.0)
        self.assertTrue(np.all(slots[weights == 0] == 0))
        self.assertTrue(np.all(slots[abs(wood[:, 1]) < 0.09, 0] == 34))
        for sign, name in stave.ENDS:
            station = np.argmin(abs(rings[:, 1] - sign * TIP))
            ix = 16 * station
            np.testing.assert_array_equal(weights[ix : ix + 16, 0], np.ones(16))
            self.assertTrue(np.all(slots[ix : ix + 16, 0] == (40 if sign > 0 else 46)))
            joint = stave.joint(sign, 6)
            tip = Rotation.from_quat(tr[joint, "rotation"]).apply(rings[station])
            tip += tr[joint, "translation"]
            tip = Rotation.from_quat(tr["Bow", "rotation"]).apply(tip * stave.BOW)
            tip += tr["Bow", "translation"]
            pin = tr[name, "translation"]
            np.testing.assert_allclose(tip, pin, rtol=0, atol=1e-7)
            cord = Rotation.from_quat(tr[name, "rotation"]).as_matrix()[:, :, 1]
            end = pin + cord * tr[name, "scale"][:, 1:2] * 1.78
            np.testing.assert_allclose(end, target, atol=1e-12)
            for i in range(1, len(stave.STATIONS)):
                key = stave.joint(sign, i)
                np.testing.assert_allclose(tr[key, "translation"][0], 0, atol=1e-12)
                np.testing.assert_allclose(
                    tr[key, "rotation"][0], [0, 0, 0, 1], atol=1e-12
                )

    def test_unloaded_seam(self):
        seat = np.linspace(0.0, 1.0, 17)
        tr, _ = sample(np.full_like(seat, stave.REST), seat=seat)
        lengths = sum(tr[name, "scale"][:, 1] * 1.78 for _, name in stave.ENDS)
        np.testing.assert_allclose(lengths, 2.0 * stave.HALF)
        for _, name in stave.ENDS:
            self.assertAlmostEqual(tr[name, "scale"][0, 1] * 1.78, stave.HALF)
        with self.assertRaises(ValueError):
            sample([0.6], seat=0.25)

    def test_invalid_load(self):
        for length in (0.0, 0.99, np.nan, np.inf, -np.inf):
            with self.assertRaises(ValueError):
                stave.bend([length])
        with self.assertRaises(ValueError):
            stave.binding(np.zeros((34, 3)), 0)

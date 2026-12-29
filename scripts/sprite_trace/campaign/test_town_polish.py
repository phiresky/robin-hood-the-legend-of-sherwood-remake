"""Regression checks for the high draw. Set TOWN_POLISHED to the revised GLB."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from halberd import prop_scale
from hand_intersections import contacts
from repair_cast import tracks_for
from stock_playback import sample_tracks, world_matrices
from town_polish import SHOT, TARGETS, mix


def intersections(part, torso):
    near = (
        (torso.max(1) >= part.min((0, 1))) & (torso.min(1) <= part.max((0, 1)))
    ).all(1)
    return contacts(part, torso[near]) if near.any() else 0


class TownDraw(unittest.TestCase):
    def test_blending_takes_short_arc(self):
        source = Rotation.from_euler("y", [[170]] * 3, degrees=True)
        end = Rotation.from_euler("y", -170, degrees=True)
        result = mix(source.as_matrix(), end.as_matrix(), np.array([0, 0.5, 1.0]))
        expected = Rotation.from_euler("y", [[170], [180], [190]], degrees=True)
        np.testing.assert_allclose(result, expected.as_matrix(), atol=1e-10)

    @unittest.skipUnless(os.getenv("TOWN_POLISHED"), "Requires polished RobinTown.glb")
    def test_clear_draw(self):
        a, _ = subset(Path(os.environ["TOWN_POLISHED"]), ("",))
        px = prop_scale(a, "RobinTown")
        # Exclude the seams between regions, where faces are supposed to touch.
        names = np.array([a.nodes[i].name for i in a.ids])
        joint = names[a.j[np.arange(len(a.j)), a.w.argmax(1)]]
        arm = np.char.startswith(joint, "RightCurl") | np.isin(
            joint, ["RightHand", "RightForeArm"]
        )
        chest = np.isin(
            joint,
            ["Head", "neck", "Spine01", "Spine02", "Spine", "head_end", "headfront"],
        )
        body, draw = [a.faces[mask[a.faces].all(1)] for mask in (chest, arm)]
        self.assertTrue(len(body) and len(draw))
        use = np.unique(np.vstack([body, draw]))
        body, draw = [np.searchsorted(use, i) for i in (body, draw)]
        props = []
        for node in ["Upper string", "Lower string", "Arrow"]:
            p = a.a.meshes[a.nodes[a.names[node]].mesh].primitives[0]
            props.append(
                (node, a.get(p.attributes.POSITION), a.get(p.indices).reshape(-1, 3))
            )
        clips = {c.name: c for c in a.a.animations}
        for name in sorted(TARGETS):
            c = clips[name]
            w = world_matrices(a, sample_tracks(a, c, tracks_for(a, c), 2))[:-1]
            for i, m in enumerate(w):
                with self.subTest(clip=name, sample=i):
                    mat = (m[a.ids] @ a.inv)[:, :3]
                    v = (
                        np.einsum(
                            "vijk,vi,vk->vj", mat[a.j[use]], a.w[use], a.coords[use]
                        )
                        * px
                    )
                    torso = v[body]
                    self.assertEqual(intersections(v[draw], torso), 0)
                    held = name != SHOT or i == 0
                    fingers = m[a.names["RightGrasp"], :3, 3]
                    for node, verts, faces in props:
                        mesh = m[a.names[node]]
                        if held:
                            nock = mesh[:3, 3].copy()
                            if node != "Arrow":
                                nock += 1.79 * mesh[:3, 1]
                            self.assertLess(
                                np.linalg.norm(nock - fingers) * px, 0.15, node
                            )
                        if mesh[:3, :3].any():
                            part = (verts @ mesh[:3, :3].T + mesh[:3, 3])[faces] * px
                            self.assertEqual(intersections(part, torso), 0, node)


if __name__ == "__main__":
    unittest.main()

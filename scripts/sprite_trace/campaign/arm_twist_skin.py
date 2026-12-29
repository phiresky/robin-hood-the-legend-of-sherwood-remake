"""Differentiate arm edge strain under compensated axial roll."""

import numpy as np

from guard_restore_ik import skew, unit


class ArmEdges:
    """Precompute weighted edges at both joint boundaries from the bind mesh."""

    def __init__(self, a, side, limit=384):
        self.bones = [a.names[side + "Arm"], a.names[side + "ForeArm"]]
        # Sleeve and cuff helper bones turn with the forearm. The palm
        # and its finger descendants are held fixed in world coordinates.
        group = np.full(len(a.nodes), -1)
        group[self.bones[0]] = 0
        stack = [self.bones[1]]
        while stack:
            i = stack.pop()
            if i == a.names[side + "Hand"]:
                continue
            group[i] = 1
            stack.extend(a.nodes[i].children or ())
        edges = np.vstack([a.faces[:, [i, (i + 1) % 3]] for i in range(3)])
        edges = np.unique(np.sort(edges, axis=1), axis=0)
        weights = np.stack(
            [(a.w * (group[np.asarray(a.ids)[a.j]] == i)).sum(1) for i in (0, 1)],
            axis=1,
        )
        mean = weights[edges].mean(1)
        used = ((mean > 0.04) & (mean < 0.96)).any(1)
        length = np.linalg.norm(a.v[edges[:, 1]] - a.v[edges[:, 0]], axis=1)
        edges = edges[used & (length > np.median(length) * 0.30)]
        if len(edges) > limit:
            edges = edges[np.linspace(0, len(edges) - 1, limit, dtype=int)]
        self.edges = edges
        if not len(edges):
            return
        ids, npair = np.unique(edges, return_inverse=True)
        j, slots = np.unique(a.j[ids], return_inverse=True)
        self.nodes = np.asarray(a.ids)[j]
        self.group = group[self.nodes]
        self.inv = a.inv[j]
        weighted = np.zeros((len(ids), len(j), 4))
        np.add.at(
            weighted,
            (np.arange(len(ids))[:, None], slots),
            a.w[ids, :, None] * a.coords[ids, None],
        )
        size = np.linalg.norm(a.v[edges[:, 1]] - a.v[edges[:, 0]], axis=1)
        vec = (weighted[npair[:, 1]] - weighted[npair[:, 0]]) / size[:, None, None]
        self.local = np.einsum("jki,eji->ejk", self.inv, vec)
        self.x = self.local.reshape(len(edges), -1).T

    def edge_vectors(self, w):
        m = w[:, self.nodes, :, :][:, :, :3].transpose(0, 2, 1, 3)
        return m.reshape(len(w), 3, -1) @ self.x

    def basis(self, w, axes):
        # Rodrigues' formula gives five fixed edge vectors per sample.
        # The coefficients are 1, sin(a), 1-cos(a), sin(b), 1-cos(b).
        vectors = [self.edge_vectors(w)]
        for i, node in enumerate(self.bones):
            frame = w[:, node]
            origin = frame[:, :3, 3]
            K = skew(unit(frame[:, :3, :3] @ axes[i]))
            sel = self.group == i
            part = w[:, self.nodes[sel]][:, :, :3].copy()
            part[:, :, :, 3] -= origin[:, None]
            rel = (
                part.transpose(0, 2, 1, 3).reshape(len(w), 3, -1)
                @ self.local[:, sel].reshape(len(self.edges), -1).T
            )
            cross = K @ rel
            vectors.extend([cross, K @ cross])
        return np.stack(vectors, axis=1)


def strain(theta, base):
    s, c = np.sin(theta), np.cos(theta)
    coeff = np.column_stack(
        [np.ones(len(theta)), s[:, 0], 1 - c[:, 0], s[:, 1], 1 - c[:, 1]]
    )
    edge = np.einsum("ij,ijke->ike", coeff, base)
    length = np.linalg.norm(edge, axis=1).clip(min=1.0e-6)
    delta = length - 1
    energy = np.mean(delta**2, axis=1)
    g = np.einsum("ike,ijke->ij", edge * (delta / length)[:, None], base[:, 1:]) * (
        2 / edge.shape[2]
    )
    return energy, g[:, ::2] * c + g[:, 1::2] * s

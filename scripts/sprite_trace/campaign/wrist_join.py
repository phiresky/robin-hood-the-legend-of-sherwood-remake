"""Join a skinned hand to a cuff with different tessellation and UV seams.

Work in centimetres in the cuff frame. Both cuts have positive distance on
the material to retain. The cuff supplies the final geometry of the common
rim. Only the hand is allowed to deform, and only up to the base of its palm.
"""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix, diags
from scipy.sparse.csgraph import dijkstra
from scipy.sparse.linalg import factorized


def smoothstep(t):
    x = np.clip(t, 0, 1)
    return x * x * (3 - 2 * x)


@dataclass
class Cut:
    vertices: np.ndarray
    intact: np.ndarray
    distance: np.ndarray
    points: np.ndarray
    corners: np.ndarray
    out_fraction: np.ndarray
    in_fraction: np.ndarray

    def arc(self):
        lengths = np.linalg.norm(np.roll(self.points, -1, axis=0) - self.points, axis=1)
        if lengths.min() < 1e-7:
            raise ValueError("Cut crosses a vertex")
        return np.r_[0.0, lengths.cumsum()[:-1]] / lengths.sum()


def contour(vertices, faces, distance):
    """Walk one oriented loop of triangle exits, crossing UV discontinuities."""
    keep = distance[faces] >= 0
    intact = keep.all(1)
    split = ~intact & keep.any(1)
    if not split.any():
        raise ValueError("Cut missed the wrist")
    tri, retained = faces[split], keep[split]
    after = np.roll(retained, -1, axis=1)
    exit_at = (retained & ~after).argmax(1)
    enter_at = (~retained & after).argmax(1)
    row = np.arange(len(tri))

    def crossing(k):
        a, b = tri[row, k], tri[row, (k + 1) % 3]
        f = distance[a] / (distance[a] - distance[b])
        at = vertices[a] * (1 - f[:, None]) + vertices[b] * f[:, None]
        return a, b, f, at

    i, j, u, exits = crossing(exit_at)
    b, a, h, entries = crossing(enter_at)
    index = {tuple(p): k for k, p in enumerate(exits.round(6))}
    if len(index) != len(exits):
        raise ValueError("Non-manifold wrist contour")
    order = [0]
    for _ in range(len(tri)):
        key = tuple(entries[order[-1]].round(6))
        if key not in index:
            raise ValueError("Wrist cut has an open edge")
        order.append(index[key])
    if order.pop() != 0 or len(set(order)) != len(tri):
        raise ValueError("Expected one closed wrist contour")
    return Cut(
        vertices,
        faces[intact],
        distance,
        exits[order],
        np.column_stack([i, j, b, a])[order],
        u[order],
        h[order],
    )


@dataclass
class Patch:
    faces: np.ndarray
    retained: np.ndarray
    border: np.ndarray
    corners: np.ndarray
    weights: np.ndarray

    def interpolate(self, values):
        """Keep source rows in order and append seam rows in each UV chart."""
        interpolated = np.einsum("ni,ni...->n...", self.weights, values[self.corners])
        return np.concatenate([values[self.retained], interpolated])

    def stations(self):
        return len(self.retained) + np.unique(self.border, return_index=True)[1]


def split(cut, arc, knots, direction):
    """Subdivide cut edges at the other side's vertices, without T-junctions."""
    locations = np.searchsorted(knots, arc)
    corners, weights, border, triangles = [], [], [], []
    for k, (i, j, b, a) in enumerate(cut.corners):
        start = locations[k]
        end = locations[(k + 1) % len(locations)]
        length = ((end - start) * direction) % len(knots)
        path = (start + direction * np.arange(length + 1)) % len(knots)
        distance = ((knots[path] - arc[k]) * direction) % 1.0
        t = distance / distance[-1]
        u, h = cut.out_fraction[k], cut.in_fraction[k]
        corners.append(np.tile([i, j, b, a], (len(t), 1)))
        weights.append(
            np.column_stack([(1 - t) * (1 - u), (1 - t) * u, t * (1 - h), t * h])
        )
        ids = len(cut.vertices) + len(border) + np.arange(len(t))
        border.extend(path)
        # When both corners survive, fan from the one farther from the cut.
        far = i if cut.distance[i] > cut.distance[a] else a
        if a != i:
            triangles.append((a, i, ids[0] if far == a else ids[-1]))
        triangles.extend((far, v, w) for v, w in pairwise(ids))
    faces = np.vstack([cut.intact, triangles])
    retained, indices = np.unique(faces, return_inverse=True)
    original = retained[retained < len(cut.vertices)]
    if len(retained) != len(original) + len(border) or not np.all(
        np.bincount(border, minlength=len(knots))
    ):
        raise ValueError("Incomplete wrist seam")
    return Patch(
        indices.reshape(faces.shape),
        original,
        np.asarray(border),
        np.vstack(corners),
        np.vstack(weights),
    )


def join(cuff, hand, phase):
    """Sample oppositely wound contours on the union of their arc lengths."""
    a, b = cuff.arc(), (phase - hand.arc()) % 1
    knots = np.sort(np.r_[a, b])
    if np.min(np.diff(np.r_[knots, knots[0] + 1])) < 1e-6:
        raise ValueError("Coincident wrist stations, adjust the roll angle")

    def sample(points, at):
        return np.column_stack([np.interp(knots, at, z, period=1.0) for z in points.T])

    upper, lower = split(cuff, a, knots, 1), split(hand, b, knots, -1)
    target = sample(cuff.points, a)
    source = np.vstack(
        [hand.vertices[lower.retained], sample(hand.points, b)[lower.border]]
    )
    return upper, lower, target, Surface.weld(source, lower.faces)


@dataclass
class Surface:
    points: np.ndarray
    first: np.ndarray
    slots: np.ndarray
    faces: np.ndarray
    graph: csr_matrix

    @classmethod
    def weld(cls, vertices, faces):
        points, first, slots = np.unique(
            vertices, axis=0, return_index=True, return_inverse=True
        )
        slots = slots.ravel()
        faces = slots[faces]
        edges = np.column_stack([faces.ravel(), np.roll(faces, 1, axis=1).ravel()])
        edges = np.unique(np.sort(edges, axis=1), axis=0)
        lengths = np.linalg.norm(points[edges[:, 1]] - points[edges[:, 0]], axis=1)
        if lengths.min() <= 0:
            raise ValueError("Collapsed hand edge")
        graph = coo_matrix((lengths, edges.T), shape=(len(points),) * 2).tocsr()
        return cls(points, first, slots, faces, graph + graph.T)

    def fit(self, ring, target):
        """As-rigid-as-possible deformation with a fixed rim and fixed fingers."""
        src = self.points
        distance = dijkstra(self.graph, directed=False, indices=ring, min_only=True)
        if not np.isfinite(distance).all():
            raise ValueError("Hand fragment disconnected from wrist")
        fixed = (distance == 0) | (distance >= 6.8)
        free = ~fixed
        weights = self.graph.copy()
        weights.data = 1 / np.maximum(weights.data, 0.28) ** 2
        stiffness = 0.02 + 9 * smoothstep((distance - 2.7) / 4.1) ** 2
        system = diags(weights.sum(1).A.ravel() + stiffness) - weights
        solve = factorized(system[free][:, free].tocsc())
        boundary = -system[free][:, fixed]
        out = src.copy()
        out[ring] = target
        rhs = boundary @ out[fixed] + (src * stiffness[:, None])[free]
        out[free] += solve(boundary @ (out[fixed] - src[fixed]))

        # Alternate a local best-fit rotation at each vertex with a global
        # solve for positions. Exclude reflections from the rotations.
        i, j = weights.nonzero()
        edges = (src[i] - src[j]) * weights.data[:, None]
        for _ in range(6):
            covariance = np.zeros((len(src), 3, 3))
            np.add.at(covariance, i, (out[i] - out[j])[:, :, None] * edges[:, None, :])
            u, _, vt = np.linalg.svd(covariance)
            u[:, :, -1] *= np.sign(np.linalg.det(u @ vt))[:, None]
            rot = u @ vt
            rotated = np.einsum("nij,nj->ni", 0.5 * (rot[i] + rot[j]), edges)
            sums = np.zeros_like(src)
            np.add.at(sums, i, rotated)
            out[free] = solve(rhs + sums[free])
        return out, distance

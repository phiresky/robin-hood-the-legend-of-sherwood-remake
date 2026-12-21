"""Rebake vertical triangle strips as continuous bands before atlas reduction."""

from collections import defaultdict
from hashlib import sha256
from io import BytesIO

import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates


def panels(points):
    """Match two triangles spanning the same pair of upright edges."""
    by_span = defaultdict(list)
    for face in np.flatnonzero(np.ptp(points[:, :, 1], axis=1) >= 24):
        columns = sorted(set(map(tuple, points[face][:, [0, 2]])))
        if len(columns) == 2:
            by_span[tuple(columns)].append(face)
    for columns, faces in by_span.items():
        if len(faces) != 2:
            continue
        corners = set(map(tuple, points[faces].reshape(-1, 3)))
        if len(corners) != 4:
            continue
        edges = [tuple(sorted(p for p in corners if (p[0], p[2]) == c)) for c in columns]
        if any(len(edge) != 2 for edge in edges):
            continue
        # The triangles must share a diagonal, never a horizontal or vertical edge.
        shared = set(map(tuple, points[faces[0]])) & set(map(tuple, points[faces[1]]))
        if not any(shared == {edges[0][i], edges[1][1-i]} for i in range(2)):
            continue
        yield edges, faces


def bands(points, uv):
    graph = defaultdict(list)
    for (a, b), faces in panels(points):
        span = np.ptp(uv[faces], axis=1)
        if span.min(axis=1).max() > 16 or span.max(axis=1).min() < 48:
            continue
        graph[a].append((b, faces))
        graph[b].append((a, faces))
    visited = set()
    # Start open chains at a boundary. Closed rings need one explicit seam.
    for start in sorted(graph, key=lambda e: len(graph[e]) == 2):
        for end, faces in graph[start]:
            chain = []
            edge = start
            while faces[0] not in visited:
                visited.add(faces[0])
                chain.append((edge, end, faces))
                if len(graph[end]) != 2:
                    break
                edge, (end, faces) = end, next(pair for pair in graph[end] if pair[0] != edge)
            if len(chain) >= 4:
                yield chain


def unwrap(chain, points, uv, image):
    # Arc length gives shared UVs even where neighboring panels differ in width.
    lengths = [np.linalg.norm(np.subtract(a[0], b[0])[[0, 2]]) for a, b, _ in chain]
    offsets = np.r_[0., np.cumsum(lengths, dtype=float)]
    ids = np.array([face for _, _, faces in chain for face in faces])
    y = points[ids, :, 1]
    height = np.ptp(y)
    if height > 2 * np.min(np.ptp(y, axis=1)):
        return None
    scale = min(2., 1024 / max(height, offsets[-1]))
    w, h = np.ceil(np.array([offsets[-1], height]) * scale).astype(int)
    offsets *= w / offsets[-1]
    if np.diff(offsets).min() < 1:
        return None
    dst = np.empty((len(ids), 3, 2))
    dst[:, :, 1] = (y.max() - y) * h / height
    coords = np.empty((h, w, 2))
    for k, (a, b, faces) in enumerate(chain):
        left, right = offsets[k:k+2]
        start, stop = round(left), round(right)
        grid = np.indices((h, stop - start), dtype=float).transpose(1, 2, 0)[:, :, ::-1]
        grid += (start + .5, .5)
        for j, face in enumerate(faces):
            tri = dst[2*k+j]
            tri[:, 0] = [left if tuple(p) in a else right for p in points[face]]
            # Extrapolate the top and bottom border through unused texels.
            weights = (grid - tri[0]) @ np.linalg.inv(tri[1:] - tri[0])
            bary = np.concatenate((1 - weights.sum(2, keepdims=True), weights), axis=2)
            src = uv[face]
            sample = (bary @ src).clip(src.min(0) + .5, src.max(0) - .5)
            if j == 0:
                coords[:, start:stop] = sample
                # Only the sign opposite the shared diagonal selects the half.
                other = set(map(tuple, points[faces[1]]))
                opposite = next(i for i, p in enumerate(points[face]) if tuple(p) not in other)
                second = bary[:, :, opposite] < 0
            else:
                coords[:, start:stop][second] = sample[second]
    ij = (coords[:, :, ::-1] - .5).transpose(2, 0, 1)
    rgb = np.stack([map_coordinates(c, ij, order=1, mode="nearest")
                    for c in image.transpose(2, 0, 1)], axis=2)
    return ids, dst / (w, h), Image.fromarray(rgb)


def stitch_walls(placements, textures):
    """Rewrite only unambiguous opaque strips. Preserve positions and winding."""
    count = faces = 0
    ground = next(iter(textures))
    for chunks in placements:
        rebuilt = []
        for key, vertices, indices in chunks:
            indices = indices.reshape(-1, 3)
            keep = np.ones(len(indices), dtype=bool)
            if key != ground and not key[1] and len(indices) >= 8:
                size, data = textures[key]
                points = vertices[indices, :3]
                uv = vertices[indices, 6:] * size
                source = None
                for chain in bands(points, uv):
                    if source is None:
                        source = np.asarray(Image.open(BytesIO(data)).convert("RGB"))
                    result = unwrap(chain, points, uv, source)
                    if result is None:
                        continue
                    ids, mapped, image = result
                    stream = BytesIO()
                    image.save(stream, "PNG", compress_level=1)
                    png = stream.getvalue()
                    tile = sha256(png).digest(), False, False
                    textures[tile] = image.size, png
                    mesh = vertices[indices[ids]].reshape(-1, 8)
                    mesh[:, 6:] = mapped.reshape(-1, 2)
                    rebuilt.append((tile, mesh, np.arange(len(mesh), dtype="<u4").reshape(-1, 3)))
                    keep[ids] = False
                    count += 1
                    faces += len(ids)
            if keep.any():
                rebuilt.append((key, vertices, indices[keep]))
        chunks[:] = rebuilt
    print(f"Joined {faces} triangles into {count} continuous wall bands")
    return count, faces

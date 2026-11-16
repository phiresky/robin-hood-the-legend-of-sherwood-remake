"""Small CPU-only before/after anatomy preview; never saved-model evidence."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

R = Path(__file__).resolve().parents[3] / 'level-editor/work/active/croisement01/restart2'
parser = argparse.ArgumentParser()
parser.add_argument('packet')
args = parser.parse_args()
folder = R / args.packet
assert folder.parent == R
data = np.load(folder / 'candidate.npz')
before, after, faces = data['before_vertices'], data['vertices'], data['faces']
size = 384
s, c = np.sin(np.radians(35)), np.cos(np.radians(35))
upper = before @ np.array([0, -s, -c]) < 315
target = (before[upper].min(0) + before[upper].max(0)) / 2
directions = [np.array([c * np.sin(i * np.pi / 4), -c * np.cos(i * np.pi / 4), s]) for i in [0, 2, 7]]
scale = 0
for direction in directions:
    right = np.cross([0, 0, 1], direction)
    right /= np.linalg.norm(right)
    up = np.cross(direction, right)
    scale = max(scale, np.abs((before[upper] - target) @ np.stack([right, up]).T).max() * 2.15)


def render(vertices, direction):
    triangles = vertices[faces]
    normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    vertex_normals = np.zeros_like(vertices)
    for corner in range(3):
        np.add.at(vertex_normals, faces[:, corner], normal)
    vertex_normals /= np.maximum(1e-20, np.linalg.norm(vertex_normals, axis=1))[:, None]
    right = np.cross([0, 0, 1], direction)
    right /= np.linalg.norm(right)
    up = np.cross(direction, right)
    xy = (vertices - target) @ np.stack([right, -up]).T / scale * size + size / 2
    depth = vertices @ direction
    light = direction + right * -.5 + up * .8
    light /= np.linalg.norm(light)
    output = np.full((size, size, 3), 55, np.uint8)
    zbuffer = np.full((size, size), -np.inf)
    for face in faces:
        a, b, c = xy[face]
        lo = np.maximum(0, np.ceil(np.minimum(np.minimum(a, b), c) - .5).astype(int))
        hi = np.minimum(size - 1, np.floor(np.maximum(np.maximum(a, b), c) - .5).astype(int))
        if np.any(lo > hi):
            continue
        determinant = (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
        if abs(determinant) < 1e-10:
            continue
        yy, xx = np.mgrid[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
        x, y = xx + .5 - a[0], yy + .5 - a[1]
        u = (x * (c[1] - a[1]) - y * (c[0] - a[0])) / determinant
        v = ((b[0] - a[0]) * y - (b[1] - a[1]) * x) / determinant
        value = depth[face[0]] + u * (depth[face[1]] - depth[face[0]]) + v * (depth[face[2]] - depth[face[0]])
        inside = (u >= -1e-8) & (v >= -1e-8) & (u + v <= 1 + 1e-8) & (value > zbuffer[yy, xx])
        if not inside.any():
            continue
        normals = vertex_normals[face[0]] + u[..., None] * (vertex_normals[face[1]] - vertex_normals[face[0]]) + v[..., None] * (vertex_normals[face[2]] - vertex_normals[face[0]])
        normals /= np.maximum(1e-20, np.linalg.norm(normals, axis=-1))[..., None]
        shade = np.clip(65 + 165 * np.maximum(0, normals @ light), 0, 255).astype(np.uint8)
        zbuffer[yy[inside], xx[inside]] = value[inside]
        output[yy[inside], xx[inside]] = shade[inside, None]
    return Image.fromarray(output)


sheet = Image.new('RGB', (size * 2, (size + 28) * 3), '#222222')
draw = ImageDraw.Draw(sheet)
for row, direction in enumerate(directions):
    for col, (label, vertices) in enumerate([('Safe bank base', before), ('CPU trial — unapproved', after)]):
        sheet.paste(render(vertices, direction), (col * size, row * (size + 28) + 28))
        draw.text((col * size + 6, row * (size + 28) + 5), label + (' / native angle' if row == 0 else ''), fill='white')
sheet.save(folder / 'cpu-anatomy-preview.png')
print(json.dumps(dict(preview=str(folder / 'cpu-anatomy-preview.png'), scope='CPU geometry only; does not validate saved materials, contacts or intersections.')))

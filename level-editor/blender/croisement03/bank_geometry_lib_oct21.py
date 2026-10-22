"""Pure-numpy helpers for the Croisement03 bank geometry revision (no bpy).

Source camera convention of the bank worker (Blender world, Z up):
  screen column  sx = x
  screen row     sy = -(y*S + z*C)      (S = sin 35deg, C = cos 35deg)
  view depth     d  =  y*C - z*S        (grows away from the camera)
Pixel (i, j) covers [i, i+1) x [j, j+1); its centre is (i + .5, j + .5).
Moving a vertex along VIEW = (0, C, -S) changes only its depth, so its source
footprint and every projection-derived UV stay identical.
"""
import numpy as np

S, C = 0.573576436351046, 0.819152044288992
VIEW = np.array([0.0, C, -S])
W, H = 1408, 960


def project(p):
    p = np.asarray(p, np.float64)
    return np.stack([p[..., 0], -(p[..., 1] * S + p[..., 2] * C), p[..., 1] * C - p[..., 2] * S], -1)


def unproject(sx, sy, d):
    # x = sx ; y*S + z*C = -sy ; y*C - z*S = d
    y = -sy * S + d * C
    z = -sy * C - d * S
    return np.stack([sx, y, z], -1)


def load(npz, name):
    z = np.load(npz)
    world = z[name + '|world']
    loops = z[name + '|loops']
    ls = z[name + '|loop_start']
    lt = z[name + '|loop_total']
    mi = z[name + '|material_index']
    uvkey = [k for k in z.files if k.startswith(name + '|uv|')]
    uv = z[uvkey[0]] if uvkey else None
    polys = [loops[s:s + t] for s, t in zip(ls, lt)]
    return {'world': world, 'polys': polys, 'mat': mi, 'uv': uv, 'loop_start': ls, 'loop_total': lt}


def triangulate(polys):
    """Fan triangulation; returns (tri vertex ids, owning polygon id, loop offsets in polygon)."""
    tris, owner, corner = [], [], []
    for f, p in enumerate(polys):
        for k in range(1, len(p) - 1):
            tris.append((p[0], p[k], p[k + 1]))
            owner.append(f)
            corner.append((0, k, k + 1))
    return np.array(tris, np.int64), np.array(owner, np.int64), np.array(corner, np.int64)


def rasterize(scr, tris, owner, shape=(H, W), cull_back=False, eps=1e-9):
    """Depth-buffered rasterization at pixel centres. Returns (face id map, depth map, bary-ready tri map)."""
    h, w = shape
    face = np.full((h, w), -1, np.int64)
    tri_id = np.full((h, w), -1, np.int64)
    depth = np.full((h, w), np.inf)
    a, b, c = scr[tris[:, 0]], scr[tris[:, 1]], scr[tris[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    x0 = np.clip(np.floor(np.minimum(np.minimum(a[:, 0], b[:, 0]), c[:, 0]) - 0.5).astype(int), 0, w - 1)
    x1 = np.clip(np.ceil(np.maximum(np.maximum(a[:, 0], b[:, 0]), c[:, 0]) - 0.5).astype(int), 0, w - 1)
    y0 = np.clip(np.floor(np.minimum(np.minimum(a[:, 1], b[:, 1]), c[:, 1]) - 0.5).astype(int), 0, h - 1)
    y1 = np.clip(np.ceil(np.maximum(np.maximum(a[:, 1], b[:, 1]), c[:, 1]) - 0.5).astype(int), 0, h - 1)
    for t in np.nonzero(np.abs(area) > 1e-12)[0]:
        if cull_back and area[t] > 0:
            continue
        ys, xs = np.mgrid[y0[t]:y1[t] + 1, x0[t]:x1[t] + 1]
        px, py = xs + 0.5, ys + 0.5
        A, B, Cc = a[t], b[t], c[t]
        w0 = ((B[0] - px) * (Cc[1] - py) - (B[1] - py) * (Cc[0] - px)) / area[t]
        w1 = ((Cc[0] - px) * (A[1] - py) - (Cc[1] - py) * (A[0] - px)) / area[t]
        w2 = 1 - w0 - w1
        inside = (w0 >= -eps) & (w1 >= -eps) & (w2 >= -eps)
        if not inside.any():
            continue
        dz = w0 * A[2] + w1 * B[2] + w2 * Cc[2]
        yy, xx = ys[inside], xs[inside]
        dd = dz[inside]
        closer = dd < depth[yy, xx]
        yy, xx, dd = yy[closer], xx[closer], dd[closer]
        depth[yy, xx] = dd
        face[yy, xx] = owner[t]
        tri_id[yy, xx] = t
    return face, depth, tri_id


def face_normals(world, tris):
    n = np.cross(world[tris[:, 1]] - world[tris[:, 0]], world[tris[:, 2]] - world[tris[:, 0]])
    a = np.linalg.norm(n, axis=1)
    return n / np.maximum(a, 1e-30)[:, None], a / 2


def preview_solid(meshes, cam_matrix, res=384, frame=None, light=(0.35, -0.55, 0.76), bg=(14, 30, 56)):
    """Quick CPU orthographic solid preview (not a review render): meshes = [(V, tris)], camera
    looks down its local -Z. frame = (cx, cy, size) in camera xy; default fits all meshes."""
    M = np.asarray(cam_matrix)
    Rm, t = M[:3, :3], M[:3, 3]
    pts = []
    for V, T in meshes:
        pc = (V - t) @ Rm
        pts.append(pc)
    allp = np.concatenate([p for p in pts])
    if frame is None:
        lo, hi = allp[:, :2].min(0), allp[:, :2].max(0)
        cx, cy = (lo + hi) / 2
        size = (hi - lo).max() * 1.08
    else:
        cx, cy, size = frame
    scale = res / size
    img = np.zeros((res, res, 3), np.uint8)
    img[:] = bg
    depth = np.full((res, res), np.inf)
    L = np.asarray(light, float)
    L /= np.linalg.norm(L)
    for (V, T), pc in zip(meshes, pts):
        scr = np.stack([(pc[:, 0] - cx) * scale + res / 2, -(pc[:, 1] - cy) * scale + res / 2, -pc[:, 2]], 1)
        n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
        own = np.arange(len(T))
        face, dep, _ = rasterize(scr, T, own, shape=(res, res))
        m = (face >= 0) & (dep < depth)
        depth[m] = dep[m]
        sh = np.abs(n[face[m]] @ L) * 0.75 + 0.18
        img[m] = (np.clip(sh, 0, 1)[:, None] * 205).astype(np.uint8)
    return img, (cx, cy, size)


def preview_classes(V, T, cls, palette, cam_matrix, res=384, frame=None, light=(0.35, -0.55, 0.76), bg=(14, 30, 56)):
    """CPU preview with per-triangle class tint (diagnostic only)."""
    M = np.asarray(cam_matrix)
    Rm, t = M[:3, :3], M[:3, 3]
    pc = (V - t) @ Rm
    if frame is None:
        lo, hi = pc[:, :2].min(0), pc[:, :2].max(0)
        cx, cy = (lo + hi) / 2
        size = (hi - lo).max() * 1.08
    else:
        cx, cy, size = frame
    scale = res / size
    scr = np.stack([(pc[:, 0] - cx) * scale + res / 2, -(pc[:, 1] - cy) * scale + res / 2, -pc[:, 2]], 1)
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    face, dep, _ = rasterize(scr, T, np.arange(len(T)), shape=(res, res))
    img = np.zeros((res, res, 3), np.uint8)
    img[:] = bg
    m = face >= 0
    L = np.asarray(light, float) / np.linalg.norm(light)
    sh = np.abs(n[face[m]] @ L) * 0.75 + 0.18
    img[m] = (np.clip(sh, 0, 1)[:, None] * np.asarray(palette)[cls[face[m]]]).astype(np.uint8)
    return img, (cx, cy, size)

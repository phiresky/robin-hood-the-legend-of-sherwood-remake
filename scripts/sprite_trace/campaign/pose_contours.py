"""Visible-surface contour constraints for fitting a rig to anchored sprites.

Lay out a local distance field for each view. The camera and the reference
share its origin, including for a figure partway up a ladder or on shoulders.
Only move the skeleton and root. Equipment can occlude visible skin without
contributing gradients to the underlying bones.
"""

import ctypes as ct
import subprocess
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter


def cameras(pitch=33.75):
    """Native campaign facing order. Rows map to right, down and depth."""
    ang = (8 - np.arange(16)) * np.pi / 8
    c, s = np.cos(ang), np.sin(ang)
    ct, st = np.cos(np.deg2rad(pitch)), np.sin(np.deg2rad(pitch))
    return np.stack(
        (
            np.column_stack([c, np.zeros(16), s]),
            np.column_stack([-st * s, np.full(16, -ct), st * c]),
            np.column_stack([-ct * s, np.full(16, st), ct * c]),
        ),
        axis=1,
    )


@cache
def library():
    with TemporaryDirectory() as work:
        lib = Path(work) / "outline.so"
        src = Path(__file__).with_suffix(".rs")
        subprocess.run(
            [
                "rustc",
                "--edition=2021",
                "-O",
                "--crate-type=cdylib",
                str(src),
                "-o",
                str(lib),
            ],
            check=True,
        )
        fn = ct.CDLL(str(lib)).outline
        fn.restype = ct.c_ssize_t
        fn.argtypes = [ct.c_void_p, ct.c_size_t] * 3 + [
            ct.c_void_p,
            ct.c_size_t,
            ct.c_size_t,
            ct.c_void_p,
            ct.c_size_t,
        ]
        return fn


def trace(vertices, faces, views, origins, width, rate=2):
    """Rasterize all surfaces and sample the exterior at subpixel spacing."""
    v = np.require(vertices, "f", ["A", "C"])
    f = np.asarray(faces)
    camera = np.require(views, "f", ["A", "C"])
    top_left = np.require(origins, "f", ["A", "C"])
    if (
        v.ndim != 2
        or v.shape[1] != 3
        or f.ndim != 2
        or f.shape[1] != 3
        or not len(v)
        or not len(f)
        or f.dtype.kind not in "iu"
        or f.min() < 0
        or f.max() >= len(v)
    ):
        raise ValueError("Invalid vertex or triangle arrays")
    if (
        camera.ndim != 3
        or camera.shape[1:] != (3, 3)
        or top_left.shape != (len(camera), 2)
        or not len(camera)
        or not all(np.isfinite(a).all() for a in (v, camera, top_left))
    ):
        raise ValueError("Invalid positions, cameras or origins")
    if not (1 <= rate <= 16 and 5 <= width * rate <= 2048):
        raise ValueError("Unsupported contour resolution")
    f = np.require(f, "u4", ["A", "C"])
    buf = np.empty((128000, 8), "f")
    count = library()(
        v.ctypes.data,
        len(v),
        f.ctypes.data,
        len(f),
        camera.ctypes.data,
        len(camera),
        top_left.ctypes.data,
        width * rate,
        rate,
        buf.ctypes.data,
        len(buf),
    )
    if count == -3:
        raise ValueError("A projected vertex lies outside the contour field")
    if count <= 0:
        raise ValueError(f"No valid contour samples ({count})")
    data = buf[:count]
    d, tri = data[:, :2].astype(int).T
    step = data[:, 4:6].astype(float)
    uv = (data[:, 2:4] + 0.5 + 0.5 * step) / rate
    bary = np.column_stack([1 - data[:, 6:].sum(1), data[:, 6:]]).astype(float)
    return d, f[tri], bary, uv, step


def distance_field(mask, blur):
    # The edge between adjacent covered and empty pixel centers has distance 0.
    depth = distance_transform_edt(mask)
    outside = distance_transform_edt(~mask)
    delta = outside - depth
    signed = gaussian_filter(delta - 0.5 * np.sign(delta), blur)
    gy, gx = np.gradient(signed)
    # Thin details often belong to equipment. Give them less leverage on skin.
    weight = np.clip(gaussian_filter((depth > 1.5).astype("f"), 1.8) * 3.0, 0.05, 1.0)
    return np.dstack([signed, gx, gy, weight])


class Contours:
    def __init__(self, frames, views=None, *, shift=(0.0, 0.0), margin=38, blur=0.52):
        self.views = cameras() if views is None else np.asarray(views)
        if not len(frames) or len(frames) != len(self.views) or margin < 2:
            raise ValueError("Each camera needs a reference frame and a padded field")
        self.width = max(max(mask.shape) for _, mask, _, _ in frames) + 2 * margin
        origins = []
        fields = []
        for _, mask, x, y in frames:
            if not np.any(mask):
                raise ValueError("Empty reference silhouette")
            h, w = mask.shape
            img = np.zeros((self.width, self.width), bool)
            left, top = (self.width - w) // 2, (self.width - h) // 2
            img[top : top + h, left : left + w] = mask
            fields.append(distance_field(img, blur))
            origins.append([x - left, y - top])
        self.fields = np.stack(fields)
        self.origins = np.asarray(origins) - np.asarray(shift)

    def sample(self, d, uv):
        z = uv - 0.5
        i, j = np.floor(z).astype(int).T
        if np.any((z < 0) | (z >= self.width - 1)):
            raise ValueError("Contour sample outside padded distance field")
        x, y = (z - np.floor(z)).T[:, :, None]
        f = self.fields
        return (f[d, j, i] * (1 - x) + f[d, j, i + 1] * x) * (1 - y) + (
            f[d, j + 1, i] * (1 - x) + f[d, j + 1, i + 1] * x
        ) * y

    def residuals(self, vertices, faces, body_count, *, rate=2, bias=0.18):
        """Return triangles, weights, world gradient, residual and confidence."""
        d, iv, bary, uv, step = trace(
            vertices, faces, self.views, self.origins, self.width, rate
        )
        active = np.all(iv < body_count, axis=1)
        if not active.any():
            raise ValueError("All skin is occluded")
        d, iv, bary, uv, step = (v[active] for v in (d, iv, bary, uv, step))
        field = self.sample(d, uv)
        dist = field[:, 0] + bias
        normals = field[:, 1:3]
        strength = np.linalg.norm(normals, axis=1)
        normal = np.sum(normals * step, 1)
        weights = (
            np.clip(normal + 0.17, 0, 1.0)
            * np.clip(strength * 1.35, 0, 1.0)
            * field[:, 3]
        )
        weights /= rate * np.sqrt(1.0 + (dist / 1.35) ** 2)
        world_gradient = np.einsum("ijk,ij->ik", self.views[d, :2], normals)
        return iv, bary, world_gradient, dist, weights


def jacobian(actor, triangles, bary, gradient, transforms, ancestors, pivots):
    """Differentiate distance under world-axis joint turns and root translation.

    The contribution of a single vertex is the weighted moment of the skin
    influences below each pivot. Interpolate those moments on the visible
    triangle before projecting them onto the observed contour normal.
    """
    ids, lookup = np.unique(triangles.ravel(), return_inverse=True)
    lookup = lookup.reshape(-1, 3)
    idx = actor.j[ids]
    weights = actor.w[ids, :, None] * ancestors[idx]
    positions = np.einsum("vijk,vk->vij", transforms[idx], actor.coords[ids])
    moments = np.einsum("ijk,ijl->ikl", weights, positions)
    moments -= weights.sum(1)[:, :, None] * pivots
    radius = sum(moments[lookup[:, i]] * bary[:, i, None, None] for i in range(3))
    turns = np.cross(radius, gradient[:, None]).reshape(len(gradient), -1)
    return np.column_stack([turns, gradient])

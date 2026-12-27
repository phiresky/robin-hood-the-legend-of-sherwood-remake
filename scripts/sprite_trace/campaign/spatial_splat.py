"""EGL compute-based multiview coverage and its point derivatives."""

from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt

from sequence_fit import cameras, silhouette_loss


def fields(images):
    refs = np.empty((*images.shape, 2), "f")
    refs[..., 0] = images
    for target, layer in zip(
        images.reshape(-1, *images.shape[-2:]),
        refs.reshape(-1, *images.shape[-2:], 2),
        strict=True,
    ):
        outside = distance_transform_edt(target == 0)
        inside = distance_transform_edt(target != 0)
        # Preserve thin equipment and one-pixel contours. Increase the penalty
        # for detached fragments, saturating at eight pixels.
        layer[..., 1] = (
            0.32 * np.minimum(outside, 8)
            + 0.8 * ((outside + inside) == 1)
            + 0.65 * ((inside > 0) & (inside < 2))
        )
    return refs


class Renderer:
    def __init__(self, spatial=1.0, directions=range(16)):
        import moderngl

        self.ctx = moderngl.create_standalone_context(require=430, backend="egl")
        self.shader = self.ctx.compute_shader(
            Path(__file__).with_suffix(".glsl").read_text()
        )
        self.directions = list(directions)
        self.spatial = spatial
        self.buffers = []
        self.previous = None

    def close(self):
        for buf in self.buffers:
            buf.release()
        self.shader.release()
        self.ctx.release()

    def __call__(self, points, weights, images):
        n, m, _ = points.shape
        size = images.shape[-1]
        if images.shape != (n, 16, size, size) or size % 4 or weights.shape != (m,):
            raise ValueError("Mismatched surface or masks")
        views = len(self.directions)
        count = n * views
        if images is not self.previous or self.m != m:
            for buf in self.buffers:
                buf.release()
            refs = fields(images[:, self.directions])
            axes = np.pad(cameras()[self.directions].reshape(-1, 3), ((0, 0), (0, 1)))
            pixels = count * size**2
            limit = self.ctx.info["GL_MAX_SHADER_STORAGE_BLOCK_SIZE"]
            if max(refs.nbytes, count * m * 16) > limit:
                raise ValueError("Clip exceeds GPU buffer limits")
            self.buffers = [
                self.ctx.buffer(reserve=n * m * 16),
                self.ctx.buffer(axes),
                self.ctx.buffer(refs),
                self.ctx.buffer(reserve=pixels * 4),
                self.ctx.buffer(reserve=pixels * 4),
                self.ctx.buffer(reserve=count * m * 16),
                self.ctx.buffer(reserve=count * 4),
            ]
            for j, buf in enumerate(self.buffers):
                buf.bind_to_storage_buffer(j)
            self.previous = images
            self.m = m
        pos = np.empty((n, m, 4), "f")
        pos[:, :, :3] = points
        pos[:, :, 3] = weights
        self.buffers[0].write(pos)
        for name, value in [
            ("size", size),
            ("count", m),
            ("views", views),
            ("spatial", self.spatial),
        ]:
            self.shader[name].value = value
        self.shader.run(count)
        self.ctx.memory_barrier()
        energy = np.frombuffer(self.buffers[6].read(), "f").sum(dtype=float)
        gradient = (
            np.frombuffer(self.buffers[5].read(), "f")
            .reshape(n, views, m, 4)[:, :, :, :3]
            .sum(1)
        )
        return energy * 16 / views, gradient * (16 / views)


def check(renderer):
    rng = np.random.default_rng(42)
    points = rng.uniform(-6, 6, (2, 180, 3)).astype("f")
    weights = rng.uniform(0.25, 0.7, 180).astype("f")
    masks = np.zeros((2, 16, 24, 24), "f")
    masks[:, :, 5:15, 7:17] = 1
    old = renderer.spatial
    renderer.spatial = 0.0
    a, b = silhouette_loss(points, weights, masks)
    u, v = renderer(points, weights, masks)
    np.testing.assert_allclose(a, u, rtol=2e-6)
    np.testing.assert_allclose(b, v, atol=2e-5)
    renderer.spatial = old
    u, v = renderer(points, weights, masks)
    h = 0.002
    q = points @ cameras().reshape(-1, 3).T - 0.5
    i, j = np.unravel_index(abs(q - q.round()).min(2).argmax(), points.shape[:2])
    for k in range(3):
        p = points.copy()
        p[i, j, k] += h
        hi = renderer(p, weights, masks)[0]
        p[i, j, k] -= 2 * h
        lo = renderer(p, weights, masks)[0]
        np.testing.assert_allclose((hi - lo) / (2 * h), v[i, j, k], atol=0.03)
    print(
        renderer.ctx.info["GL_RENDERER"],
        "CPU parity and spatial gradient passed",
        flush=True,
    )

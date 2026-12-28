"""Estimate diffuse color corrections from multiple times and facings.

Fit only the main skinned surface. Props and shadows act as occluders.
Leave every fourth facing and all non-training actions for evaluation.
"""

import ctypes as ct
import io
import subprocess
import tempfile
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd
from scipy import sparse

from carryfit import subset
from fastbake import STYLES, Fast, height
from fidelity import embedded_frames, load
from repair_cast import save

ASSETS = Path(__file__).resolve().parents[3] / "output/cast/CastViewer/assets"
POSES = {
    "WalkingUpright": 4,
    "RunningUpright": 3,
    "WaitingUpright": 1,
    "WaitingSword": 1,
}
CALIBRATED = {"RobinTown", "LittleJohn", "Friar Tuck", "Stuteley", "WillScarlet"}
# These banks have no standing gait cycle.
ALTERNATE_POSES = {
    "Mendicant": {
        "WaitingUprightBored": 3,
        "ReceivingPurse": 3,
        "BeggarShowingFace": 3,
    },
    "Longchamp Dead": {
        "BeingDead": 1,
        "BeingDeadFallenBack": 1,
        "BeingLiftedLittleJohn": 4,
        "BeingDroppedPeasantC": 3,
    },
}


@cache
def _projector():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "uv.so"
        subprocess.run(
            [
                "g++",
                "-std=c++17",
                "-O3",
                "-ffast-math",
                "-fopenmp",
                "-fPIC",
                "-shared",
                Path(__file__).with_suffix(".cpp"),
                "-o",
                path,
            ],
            check=True,
        )
        lib = ct.CDLL(str(path))
    i, p = ct.c_int, ct.c_void_p
    lib.project_surface.argtypes = [i, i, p, p, p, p, p, ct.c_float, i, p]
    lib.transfer_uv.argtypes = [i, p, p, p, i, i, p]
    lib.project_depth.argtypes = lib.project_surface.argtypes
    lib.project_depth.restype = None
    lib.project_surface.restype = lib.transfer_uv.restype = None
    return lib


def _sample(rgb, mask, y, x):
    # Mask-normalized prefiltering prevents background and cast shadow leakage.
    crop = mask.astype("f")
    mass = nd.gaussian_filter(crop, 0.72)
    value = nd.gaussian_filter(rgb.astype("f") * crop[:, :, None], (0.72, 0.72, 0))
    h, w = crop.shape
    valid = (y >= 0) & (x >= 0) & (y < h) & (x < w)
    coords = (y.clip(0, h - 1), x.clip(0, w - 1))
    weight = mass[coords]
    return value[coords] / np.maximum(0.01, weight[:, None]), valid * mask[
        coords
    ] * weight


def _observations(bank, ras, assets):
    nf = len(ras.m.faces)
    if not np.array_equal(ras.faces[:nf], ras.m.faces):
        raise ValueError(f"{bank}: unexpected body mesh order")
    side = 192
    hits = np.empty((16, side, side, 5), "f")
    for action, count in ALTERNATE_POSES.get(bank, POSES).items():
        if action not in ras.clips:
            continue
        extras = ras.clips[action].extras
        key = extras["actionId"]
        frames = embedded_frames(assets, bank, key)
        n = len(extras["frames"])
        train = set(np.arange(count) * n // count)
        for k, matrix in enumerate(ras.matrices(action, n)):
            if k not in train:
                continue
            _projector().project_surface(
                len(ras.v),
                len(ras.faces),
                ras.v.ctypes.data,
                ras.faces.ctypes.data,
                ras.bones.ctypes.data,
                ras.weights.ctypes.data,
                matrix.ctypes.data,
                ras.zoom / 2,
                side,
                hits.ctypes.data,
            )
            for d, (raw, w, h, x, y) in enumerate(ras.render(matrix)):
                if d % 4 == 1 or k >= len(frames[d]):
                    continue
                hit = hits[d]
                r, c = np.nonzero(
                    (hit[:, :, 0] > 0) & (hit[:, :, 0] <= nf) & (hit[:, :, 3] > 0.28)
                )
                rx, ry, _ = frames[d][k]
                rgba, mask = load((assets, bank, key, d, k, rx, ry))
                ref, wr = _sample(
                    rgba[:, :, :3],
                    mask,
                    r - side // 2 - round(ry),
                    c - side // 2 - round(rx),
                )
                rgb = np.frombuffer(raw, "u1").reshape(h, w, 3)
                solid = ~((rgb == [0, 251, 0]).all(2) | (rgb == [0, 0, 255]).all(2))
                pred, wp = _sample(rgb, solid, r - side // 2 - y, c - side // 2 - x)
                face, u, v, facing, shine = hit[r, c].T
                # Remove the additive highlight before dividing out the modeled
                # diffuse illumination. A noise floor limits gains in deep shade.
                delta = np.log(
                    (np.maximum(0, ref - shine[:, None]) + 16)
                    / (np.maximum(0, pred - shine[:, None]) + 16)
                )
                weight = wr * wp * facing / (1 + shine / 35)
                keep = weight > 0.15
                yield (
                    face[keep].astype("i") - 1,
                    np.stack([1 - u - v, u, v], 1)[keep],
                    delta[keep],
                    weight[keep],
                )


def _solve(actor, samples):
    face, uv, log_gain, weight = [np.concatenate(col) for col in zip(*samples)]
    # Weld split UVs before building the surface Laplacian.
    points, index = np.unique(actor.v.round(5), axis=0, return_inverse=True)
    index = index.ravel()
    n = len(points)
    tri = index[actor.faces]
    edges = sparse.csr_matrix(
        (np.ones(tri.size, "f"), (tri.ravel(), tri[:, [1, 2, 0]].ravel())), shape=(n, n)
    )
    edges += edges.T
    edges.data.fill(1)
    vertices = tri[face]
    sol = np.zeros((n, 3), "f")
    # Robust reweighting suppresses self-occlusion, pose mismatches and light
    # changes that occur in a minority of poses. A prior anchors unseen cloth.
    smooth = 2.0
    degree = np.asarray(edges.sum(axis=1))
    for _ in range(2):
        residual = log_gain - (sol[vertices] * uv[:, :, None]).sum(1)
        confidence = weight / (1 + np.mean(residual**2, 1) / 0.43**2)
        splat = sparse.csr_matrix(
            (
                (confidence[:, None] * uv).ravel(),
                (vertices.ravel(), np.repeat(np.arange(len(face)), 3)),
            ),
            shape=(n, len(face)),
        )
        obs = splat @ log_gain
        denom = np.asarray(splat.sum(axis=1)) + 0.12 + smooth * degree
        for _ in range(32):
            sol = (obs + smooth * (edges @ sol)) / denom
    # Be more conservative with brightness than with chromaticity.
    return np.ascontiguousarray(
        (sol - 0.25 * sol.mean(1, keepdims=True)).clip(-0.48, 0.48)[index], "f"
    )


def _recolor(actor, correction):
    pic = actor.pic
    w, h = [max(1, v // 4) for v in pic.size]
    image = np.zeros((h, w, 4), "f")
    faces = np.ascontiguousarray(actor.faces, "i4")
    coords = np.ascontiguousarray(actor.uv, "f")
    _projector().transfer_uv(
        len(faces),
        faces.ctypes.data,
        coords.ctypes.data,
        correction.ctypes.data,
        w,
        h,
        image.ctypes.data,
    )
    mapped = image[:, :, 3] > 0
    delta = image[:, :, :3] / np.maximum(1, image[:, :, 3:])
    distance, indices = nd.distance_transform_edt(~mapped, return_indices=True)
    pad = (~mapped) & (distance <= 4)
    delta[pad] = delta[tuple(indices[:, pad])]
    # Apply low frequency gains to the full resolution texture, preserving
    # grain, stitching, facial features and other unresolved detail.
    # Saturate experimental gain values before quantizing. Wrapping a
    # highlight to zero would darken the very pixels it should brighten.
    field = Image.fromarray(np.uint8(np.rint(128 + delta * 240).clip(0, 255))).resize(
        pic.size, Image.Resampling.BILINEAR
    )
    gain = np.exp((np.arange(256, dtype="f") - 128) / 240)
    out = np.array(pic.convert("RGB"))
    for data, scale in zip(
        np.array_split(out, 16), np.array_split(np.asarray(field), 16)
    ):
        data[:] = np.minimum(255, data * gain[scale] + 0.5)
    return Image.fromarray(out)


def _replace(actor, doc, pic, dest):
    pr = doc["meshes"][0]["primitives"][0]
    mat = doc["materials"][pr["material"]]["pbrMetallicRoughness"]
    tex = doc["textures"][mat["baseColorTexture"]["index"]]
    image = doc["images"][tex["source"]]
    view = doc["bufferViews"][image["bufferView"]]
    stream = io.BytesIO()
    fmt = {"image/png": "PNG", "image/jpeg": "JPEG"}[image["mimeType"]]
    pic.save(stream, fmt, compress_level=3, quality=95, subsampling=0)
    payload = stream.getvalue()
    start = view.get("byteOffset", 0)
    end = start + view["byteLength"]
    pad = (view["byteLength"] - len(payload)) % 4
    shift = len(payload) + pad - view["byteLength"]
    for item in doc["bufferViews"]:
        if item.get("byteOffset", 0) >= end:
            item["byteOffset"] += shift
    view["byteLength"] = len(payload)
    save(dest, doc, actor.data[:start] + payload + bytes(pad) + actor.data[end:])


def prepare(bank, src, dest, *, assets=ASSETS, style=None):
    """Write a new GLB with the main base color reconstructed in place in UV space."""
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve():
        raise ValueError("use a distinct destination for the reconstructed model")
    actor, doc = subset(src, tuple(ALTERNATE_POSES.get(bank, POSES)))
    if style is None:
        style = "calibrated" if bank in CALIBRATED else "sharp"
    ras = Fast(bank, height(bank), 1, style=STYLES[style], model=actor)
    correction = _solve(actor, _observations(bank, ras, Path(assets)))
    _replace(actor, doc, _recolor(actor, correction), dest)
    return dest

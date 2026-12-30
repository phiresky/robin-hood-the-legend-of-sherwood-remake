"""Broad-phase and exact triangle checks for equipment and skinned surfaces."""

import ctypes as ct
import subprocess
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np


@cache
def _auditor():
    """Compile the standalone auditor once per process."""
    with TemporaryDirectory() as work:
        lib = Path(work) / "contacts.so"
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
        auditor = ct.CDLL(str(lib))
        fn = auditor.contact_pair
        fn.argtypes = (
            [ct.c_void_p, ct.c_size_t] * 2
            + [ct.c_void_p]
            + [ct.c_void_p, ct.c_size_t] * 2
        )
        fn.restype = ct.c_int64
        auditor.self_contact.argtypes = [ct.c_void_p, ct.c_size_t] * 2
        auditor.self_contact.restype = ct.c_int64
        return auditor


def library():
    return _auditor().contact_pair


def mesh_arrays(v, f):
    if np.asarray(f).dtype.kind not in "iu":
        raise TypeError("Triangle indices must be integers")
    if (
        np.asarray(f).dtype.itemsize > 4
        and len(f)
        and (np.min(f) < 0 or np.max(f) > np.iinfo(np.uint32).max)
    ):
        raise ValueError("Triangle index outside the supported range")
    v = np.require(v, dtype=np.float64, requirements=["C", "A"])
    f = np.require(f, dtype=np.uint32, requirements=["C", "A"])
    if (
        v.ndim != 2
        or f.ndim != 2
        or v.shape[1] != 3
        or f.shape[1] != 3
        or not np.isfinite(v).all()
    ):
        raise ValueError("Expected finite 3D positions and triangular faces")
    if not len(v) and len(f):
        raise ValueError("Faces without vertices")
    return v, f


def first_pair(vertices, faces, axes, points, candidates):
    """Return one pair of crossing triangle indices, or None for disjoint surfaces."""
    v, f = mesh_arrays(vertices, faces)
    p, t = mesh_arrays(points, candidates)
    frame = np.require(np.asarray(axes).T, dtype=np.float64, requirements=["C", "A"])
    if frame.shape != (3, 3) or not np.isfinite(frame).all():
        raise ValueError("Expected a finite 3-by-3 frame")
    pair = library()(
        v.ctypes.data,
        len(v),
        f.ctypes.data,
        len(f),
        frame.ctypes.data,
        p.ctypes.data,
        len(p),
        t.ctypes.data,
        len(t),
    )
    return _decode(pair)


def first_self_pair(vertices, faces):
    """Find a crossing between two facets with no common vertex index.

    Weld duplicated UV seam indices in the bind pose before using this check.
    """
    v, f = mesh_arrays(vertices, faces)
    return _decode(
        _auditor().self_contact(v.ctypes.data, len(v), f.ctypes.data, len(f))
    )


def _decode(pair):
    if pair < -1:
        raise ValueError("Bad face index or excessive triangle count")
    return None if pair == -1 else (pair & 0xFFFFFFFF, pair >> 32)


def intersects(vertices, faces, axes, points, candidates):
    return first_pair(vertices, faces, axes, points, candidates) is not None

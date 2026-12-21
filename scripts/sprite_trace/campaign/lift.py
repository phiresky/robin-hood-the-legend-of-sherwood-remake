"""Brighten campaign sprites without touching the chroma and shadow keys."""

import argparse
import ctypes as ct
import os
import subprocess
import tempfile
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from io import BytesIO
from itertools import islice
from pathlib import Path

from PIL import Image


@cache
def curve(lift):
    """Raise middle gray by the requested fraction, retaining both endpoints."""
    if not 0 <= lift <= 0.45:
        raise ValueError("lift must be between 0 and 0.45")
    values = [round(x + 2 * lift * x * (1 - x / 255)) for x in range(256)]
    values[1:255] = [min(254, v) for v in values[1:255]]
    # Only the green channel has an interior key value. Ensure no other
    # input reaches it, while preserving the original (0, 251, 0) exactly.
    green = [251 if x == 251 else 250 if v == 251 else v for x, v in enumerate(values)]
    return values + green + values


def lift_png(raw: bytes, lift: float = 0.18) -> bytes:
    """Apply the tonal curve to one RGB sprite PNG."""
    with Image.open(BytesIO(raw)) as im:
        if im.format != "PNG" or im.mode != "RGB":
            raise ValueError("expected an RGB sprite PNG")
        result = im.point(curve(lift))
        out = BytesIO()
        result.save(out, format="PNG", compress_level=1)
        return out.getvalue()


def load_codec():
    with tempfile.TemporaryDirectory() as tmp:
        lib = Path(tmp) / "lift.so"
        subprocess.run(
            [
                "g++",
                "-std=c++17",
                "-O3",
                "-shared",
                "-fPIC",
                str(Path(__file__).with_suffix(".cpp")),
                "-o",
                str(lib),
                "-lpng",
            ],
            check=True,
        )
        fn = ct.CDLL(str(lib)).lift_rgb
        fn.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_void_p, ct.c_void_p, ct.c_size_t]
        fn.restype = ct.c_size_t
        return fn


def transform(batch, lift, fn):
    table = bytes(curve(lift))
    out = ct.create_string_buffer(256 * 1024)

    def apply(raw):
        size = fn(raw, len(raw), table, out, len(out))
        return out[:size] if size else lift_png(raw, lift)

    return [
        (
            name,
            apply(raw)
            if name.startswith("Data/Characters/")
            and ".rhs.d/frames/" in name
            and name.endswith(".png")
            else raw,
            codec,
        )
        for name, raw, codec in batch
    ]


def batches(archive):
    """Bound queued data, including the 83 large manifests."""
    chunk = []
    size = 0
    for info in archive.infolist():
        raw = archive.read(info)
        chunk.append((info.filename, raw, info.compress_type))
        size += len(raw)
        if len(chunk) >= 192 or size >= 2**20:
            yield chunk
            size = 0
            chunk = []
    if chunk:
        yield chunk


def build(source, destination, jobs, lift):
    curve(lift)
    fn = load_codec()
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        package = Path(tmp) / destination.name
        with (
            zipfile.ZipFile(source) as src,
            zipfile.ZipFile(package, "x", allowZip64=True) as dst,
            ThreadPoolExecutor(jobs) as pool,
        ):
            todo = deque()
            count = 0
            # Preserve file order and bound memory for pending PNGs.
            it = iter(batches(src))
            for batch in islice(it, 2 * jobs):
                todo.append(pool.submit(transform, batch, lift, fn))
            while todo:
                for name, raw, codec in todo.popleft().result():
                    dst.writestr(name, raw, compress_type=codec, compresslevel=2)
                    count += 1
                    if count % 25000 == 0:
                        print(f"{count:,} / {len(src.filelist):,}", flush=True)
                batch = next(it, None)
                if batch:
                    todo.append(pool.submit(transform, batch, lift, fn))
            if count != len(src.filelist):
                raise ValueError("archive entry count changed")
        destination.hardlink_to(package)
    print(f"{destination}: {count:,} entries", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--jobs", default=min(6, os.cpu_count() or 1), type=int)
    parser.add_argument(
        "--lift",
        default=0.18,
        type=float,
        help="fractional increase at middle gray (0 to 0.45)",
    )
    args = parser.parse_args()
    build(args.source, args.destination, args.jobs, args.lift)


if __name__ == "__main__":
    main()

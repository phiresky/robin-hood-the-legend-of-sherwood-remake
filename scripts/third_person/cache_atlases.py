"""Bake optional lossless texture sidecars for fast native campaign loading."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import struct
import tempfile
import time

from PIL import Image

try:
    from compression import zstd
except ImportError:
    import zstandard as zstd


def bake(path):
    dest = path.with_suffix(".rgba.zst")
    if dest.exists() and dest.stat().st_mtime_ns >= path.stat().st_mtime_ns:
        return 0
    with Image.open(path) as image:
        if image.mode != "RGBA" or max(image.size) > 4096:
            raise ValueError(f"Expected RGBA8 atlas up to 4096 square in {path}")
        data = image.tobytes()
        compressed = zstd.compress(data, level=1)
        if zstd.decompress(compressed) != data:
            raise ValueError(f"Texture round trip failed for {path}")
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
            out.write(struct.pack("<4sII", b"RHA1", *image.size))
            out.write(compressed)
        Path(out.name).replace(dest)
    return len(compressed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", nargs="*", help="Map names, defaults to all baked maps")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2] / "output/third-person")
    args = parser.parse_args()
    maps = args.root / "maps"
    folders = [maps / name for name in args.maps] or sorted(maps.iterdir())
    with ThreadPoolExecutor(max_workers=3) as pool:
        for folder in [args.root / "cast", *folders]:
            start = time.monotonic()
            sizes = list(pool.map(bake, sorted(folder.glob("*.png"))))
            print(f"{folder.name}: {sum(bool(s) for s in sizes)} updated, "
                  f"{sum(sizes)/2**20:.1f} MiB in {time.monotonic()-start:.1f}s", flush=True)

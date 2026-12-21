"""Render a campaign GLB into cropped sprite frames with native row metadata."""

import argparse
import ctypes as ct
import json
import os
import subprocess
import tempfile
import time
from collections import defaultdict
from functools import cache
from pathlib import Path

import numpy as np
from batches import actors
from PIL import Image
from roster import source
from scipy.spatial.transform import Rotation as Rot
from skin import Actor

# Native renderer flags. The two independent switches support matched
# comparisons of the light model and final texture/edge filtering.
STYLES = {"baseline": 0, "light": 1, "detail": 2, "sharp": 3}


@cache
def renderer():
    """Build from the adjacent source in a private directory once per invocation."""
    os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
    with tempfile.TemporaryDirectory() as tmp:
        lib = Path(tmp) / "fastbake.so"
        subprocess.run(
            [
                "g++",
                "-std=c++17",
                "-O3",
                "-march=native",
                "-ffast-math",
                "-fopenmp",
                "-fPIC",
                "-shared",
                str(Path(__file__).with_suffix(".cpp")),
                "-o",
                str(lib),
            ],
            check=True,
        )
        bake = ct.CDLL(str(lib)).bake
        I = ct.c_int
        P = ct.c_void_p
        bake.argtypes = [I, I, P, P, P, P, P, P, I, I, ct.c_float, I, I, P, P, I]
        bake.restype = I
        return bake


class Fast:
    def __init__(self, who, px, threads, style=STYLES["sharp"], model=None):
        self.style = style
        self.bake = renderer()
        m = self.m = model or Actor("models/" + who + ".glb")
        self.px = px
        self.threads = threads
        self.zoom = 2 * px / np.ptp(m.skin(m.transforms())[:, 1])
        self.clips = {clip.name: clip for clip in m.a.animations}
        atlas, coordinates = m.render_atlas()
        vs = []
        fs = []
        js = []
        ws = []
        offset = 0
        for i, node in enumerate(m.nodes):
            if node.mesh is None:
                continue
            for pr in m.a.meshes[node.mesh].primitives:
                t = pr.attributes
                v = m.get(t.POSITION)
                n = m.get(t.NORMAL)
                if t.TEXCOORD_0 is not None:
                    uv = coordinates(pr)
                    rgb = np.zeros_like(v)
                else:
                    uv = -np.ones((len(v), 2))
                    rgb = m.get(t.COLOR_0)[:, :3] ** (1 / 2.2)
                if t.JOINTS_0 is None:
                    joints = np.full((len(v), 4), i + len(m.ids))
                    weights = np.zeros_like(joints)
                    weights[:, 0] = 1
                else:
                    joints = m.get(t.JOINTS_0)
                    weights = m.get(t.WEIGHTS_0)
                vs.append(np.column_stack((v, n, uv, rgb)))
                js.append(joints)
                ws.append(weights)
                triangles = m.get(pr.indices).reshape(-1, 3)
                if triangles.min() < 0 or triangles.max() >= len(v):
                    raise ValueError("invalid triangle indices")
                fs.append(triangles.astype("i4") + offset)
                offset += len(v)
        self.v = np.vstack(vs).astype("f")
        self.faces = np.vstack(fs).astype("i4")
        self.bones = np.vstack(js).astype("i4")
        self.weights = np.vstack(ws).astype("f")
        if (
            self.v.shape[1] != 11
            or self.bones.shape != self.weights.shape
            or self.weights.shape != (offset, 4)
        ):
            raise ValueError("invalid vertex layout")
        if not all(np.isfinite(arr).all() for arr in (self.v, self.weights)):
            raise ValueError("invalid vertex data")
        self.used = np.unique(self.bones[self.weights != 0])
        if self.used.min() < 0 or self.used.max() >= len(m.ids) + len(m.nodes):
            raise ValueError("invalid skin indices")
        im = atlas.convert("RGB")
        self.dims = im.size
        mips = [im.tobytes()]
        while im.size != (1, 1):
            im = im.resize(tuple(max(1, x // 2) for x in im.size), Image.Resampling.BOX)
            mips.append(im.tobytes())
        self.img = b"".join(mips)
        self.alloc(216)

    def alloc(self, side):
        self.side = side
        self.out = np.empty((16, side, side, 3), "u1")
        self.boxes = np.empty((16, 4), "i4")

    def matrices(self, action, n):
        m = self.m
        clip = self.clips[action]
        tracks = {
            (m.nodes[c.target.node].name, c.target.path): m.get(
                clip.samplers[c.sampler].output
            )
            for c in clip.channels
        }
        for k in range(n):
            over = {key: val[k] for key, val in tracks.items()}
            M = m.transforms(over)
            for j, node in enumerate(m.nodes):
                if (node.name, "scale") in over:
                    M[j, :3, :3] = (
                        Rot.from_quat(
                            over.get(
                                (node.name, "rotation"), node.rotation or [0, 0, 0, 1]
                            )
                        ).as_matrix()
                        * over[node.name, "scale"]
                    )
                    if not np.any(over[node.name, "scale"]):
                        M[j, :3, 3] = 0
            yield np.concatenate([M[m.ids] @ m.inv, M]).astype("f")

    def render(self, M):
        if not np.isfinite(M).all():
            raise ValueError("nonfinite joint transform")
        while self.bake(
            len(self.v),
            len(self.faces),
            self.v.ctypes.data,
            self.faces.ctypes.data,
            self.bones.ctypes.data,
            self.weights.ctypes.data,
            M.ctypes.data,
            self.img,
            *self.dims,
            self.zoom,
            self.side * 2,
            self.threads,
            self.out.ctypes.data,
            self.boxes.ctypes.data,
            self.style,
        ):
            if self.side >= 1024:
                raise ValueError("geometry out of bounds")
            self.alloc(self.side + 64)
        for d, (l, t, r, b) in enumerate(self.boxes.tolist()):
            if r <= l or b <= t:
                raise ValueError("empty pose")
            yield (
                self.out[d, t:b, l:r].tobytes(),
                r - l,
                b - t,
                l - self.side // 2,
                t - self.side // 2,
            )


def run(who, px, threads, out, style=STYLES["sharp"]):
    start = time.monotonic()
    actor = Fast(who, px, threads, style)

    (out / "frames").mkdir(exist_ok=True, parents=True)
    data = json.loads((source(who) / "manifest.json").read_bytes())
    p = data["profiles"][0]
    actions = defaultdict(list)
    for r in p["rows"]:
        r["path"] = "frames"
        actions[r["action"]].append(r)
    if actions.keys() - actor.clips.keys():
        raise ValueError(actions.keys() - actor.clips.keys())
    poses = {}
    images = {}
    count = 0
    for action, rows in actions.items():
        n = max(len(r["frames"]) for r in rows)
        for k, M in enumerate(actor.matrices(action, n)):
            key = M[actor.used].tobytes()
            if key not in poses:
                result = []
                for raw, w, h, x, y in actor.render(M):
                    ident = w, h, raw
                    if ident not in images:
                        name = str(len(images)) + ".png"
                        images[ident] = name
                        Image.frombytes("RGB", (w, h), raw).save(
                            out / "frames" / name, compress_level=1
                        )
                    result.append((images[ident], x, y))
                poses[key] = result
            for row in rows:
                if k >= len(row["frames"]):
                    continue
                name, x, y = poses[key][row["direction"] % 16]
                row["frames"][k].update(
                    file=name, offset_x=p["center_x"] + x, offset_y=p["center_y"] + y
                )
                count += 1
        print(
            action,
            len(poses),
            len(images),
            count,
            round(time.monotonic() - start, 2),
            flush=True,
        )
    tmp = out / "manifest.tmp"
    tmp.write_text(json.dumps(data))
    tmp.replace(out / "manifest.json")


def height(name):
    defaults = {
        "Knight01": 80,
        "Knight02": 80,
        "Knight03": 80,
        "LadyMarian": 54,
        "Friar Tuck": 47,
        "RobinHood": 63,
        "LittleJohn": 72,
        "Stuteley": 49,
        "WillScarlet": 56,
    }
    if name in defaults:
        return defaults[name]
    template = name[:-2] + "03" if name[-2:].isdigit() else name
    return round(32 * actors[template])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+", help="GLB stems or all")
    parser.add_argument(
        "--height", type=float, help="override standing height in pixels"
    )
    parser.add_argument("--threads", type=int, default=4, choices=range(1, 17))
    parser.add_argument("--output", type=Path, default=Path("fastcompact"))
    parser.add_argument(
        "--style",
        choices=STYLES,
        default="sharp",
        help="lighting and detail preset (default sharp)",
    )
    args = parser.parse_args()
    if args.height is not None and not 0 < args.height <= 512:
        parser.error("height must be in (0, 512]")
    banks = (
        sorted(p.stem for p in Path("models").glob("*.glb"))
        if args.banks == ["all"]
        else args.banks
    )
    if not banks:
        parser.error("no GLBs found")
    args.output.mkdir(parents=True, exist_ok=True)
    for name in dict.fromkeys("Sherif" if n == "sherif" else n for n in banks):
        if Path(name).name != name:
            parser.error("expected a bank name")
        out = args.output / f"Cast {name}.rhs.d"
        if out.exists():
            raise FileExistsError(out)
        with tempfile.TemporaryDirectory(dir=args.output) as tmp:
            stage = Path(tmp) / out.name
            run(
                name,
                args.height or height(name),
                args.threads,
                stage,
                STYLES[args.style],
            )
            stage.rename(out)


if __name__ == "__main__":
    main()

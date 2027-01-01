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
from PIL import Image

from batches import height, reference_height
from roster import source
from skin import Actor
from sprite_clock import game_keys
from sprite_origin import marker_index, origin_index, relative
from sprite_props import bow_projector, sprite_positions, sprite_view

# Values 0–3 retain the original renderer flags. The calibrated preset uses
# a separate entry point so callers of bake keep their original ABI.
STYLES = {"baseline": 0, "light": 1, "detail": 2, "sharp": 3, "calibrated": 7}


@cache
def _library():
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
        return ct.CDLL(str(lib))


@cache
def renderer(
    calibrated=False, projected=False, fitted=False, profiled=False, surface=False
):
    lib = _library()
    bake = lib.bake_calibrated if calibrated else lib.bake
    I = ct.c_int
    P = ct.c_void_p
    profile = ct.POINTER(ct.c_float) if calibrated else I
    args = [I, I, P, P, P, P, P, P, I, I, ct.c_float, I, I, P, P]
    if profiled or surface:
        fitted = True
    if projected or fitted:
        bake = lib.bake_fitted if fitted else lib.bake_shadow
        args.extend([I, ct.POINTER(ct.c_float), ct.c_float, ct.c_float, I])
    else:
        args.append(profile)
    if profiled:
        bake = lib.bake_profile
    if fitted:
        args.append(ct.POINTER(ct.c_float))
    if surface:
        bake = lib.bake_surface
        args.extend([I, ct.POINTER(ct.c_float)])
    bake.argtypes = args
    bake.restype = I
    return bake


@cache
def _gains():
    """Per-bank RGB factors from the 16 views of one stationary pose.

    Compare the mean foreground channel values of matching reference and
    sharp views. Clamp ((reference + 6) / (sharp + 6)) ** 1.05 to [0.72, 1.6]
    to keep near-black material and extreme palette differences bounded.
    Use the same factors on every frame to avoid changing exposure in motion.
    """
    return json.loads(Path(__file__).with_name("bake_gains.json").read_text())


def _gain(who):
    if who not in _gains():
        raise ValueError(f"No calibrated sprite colors for {who!r}")
    rgb = _gains()[who]
    if len(rgb) != 3 or not all(0.72 <= x <= 1.60 for x in rgb):
        raise ValueError(f"Invalid sprite gains for {who!r}")
    return (ct.c_float * 3)(*rgb)


def tint_attribute(slot=None):
    if slot is None:
        return "_SPRITE_TINT"
    if type(slot) is not int or slot < 0:
        raise ValueError(f"Invalid spriteTintSlot {slot!r}")
    return f"_SPRITE_TINT_{slot}"


def sprite_tint(model, attributes, count, *, material=None):
    """Optional sprite RGB factors in display space. Byte 128 is neutral."""
    extras = model.a.materials[material].extras if material is not None else None
    slot = (extras or {}).get("spriteTintSlot")
    key = tint_attribute(slot)
    index = getattr(attributes, key, None)
    if index is None:
        if slot is not None:
            raise ValueError(f"Material requests missing {key}")
        return None
    meta = model.a.accessors[index]
    if (
        meta.type != "VEC4"
        or meta.componentType != 5121
        or meta.normalized
        or meta.count != count
    ):
        raise ValueError(
            "Expected one unnormalized _SPRITE_TINT byte vector per vertex"
        )
    values = model.get(index)
    if np.any(values[:, 3] != 255):
        raise ValueError("_SPRITE_TINT cannot change coverage")
    return values[:, :3].astype("f") / 128


class Fast:
    def __init__(self, who, px, threads, style=STYLES["sharp"], model=None):
        self.style = style
        calibrated = style == STYLES["calibrated"]
        self.gain = _gain(who) if calibrated else None
        self.bake = renderer(calibrated)
        m = self.m = model or Actor("models/" + who + ".glb")
        self.origin = origin_index(m)
        self.floor = marker_index(m, "spriteFloor")
        self.ledge = marker_index(m, "spriteLedge")
        self.bow = bow_projector(m)
        extras = m.a.asset.extras or {}
        self.view = extras.get("spriteView")
        if self.view is None and "spriteView" in extras:
            raise ValueError("Invalid spriteView")
        self.px = px
        self.threads = threads
        self.zoom = (
            2
            * px
            / reference_height(m.a.asset.extras, np.ptp(m.skin(m.transforms())[:, 1]))
        )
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
                material = getattr(pr, "material", None)
                if material is not None:
                    v = sprite_positions(v, n, m.a.materials[material].extras)
                if t.TEXCOORD_0 is not None:
                    uv = coordinates(pr)
                    rgb = np.ones_like(v)
                else:
                    uv = -np.ones((len(v), 2))
                    rgb = m.get(t.COLOR_0)[:, :3] ** (1 / 2.2)
                gain = sprite_tint(m, t, len(v), material=material)
                if gain is not None:
                    rgb = rgb * gain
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
        for marker in (self.origin, self.floor, self.ledge):
            if marker is not None:
                self.used = np.union1d(self.used, [marker])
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
        """Return the first n sprite poses, skipping smooth playback samples."""
        m = self.m
        clip = self.clips[action]
        indices = range(n)
        extras = getattr(clip, "extras", None)
        if extras and "frames" in extras:
            if not 0 <= n <= len(extras["frames"]):
                raise ValueError(f"{action} has no such sprite frame count: {n}")
            clock = clip.samplers[0].input
            times = m.get(clock).ravel()
            for sampler in clip.samplers[1:]:
                if sampler.input != clock and not np.array_equal(
                    m.get(sampler.input).ravel(), times
                ):
                    raise ValueError(f"{action} needs one shared sample clock")
            indices = game_keys(extras, times)[:n]
        tracks = {
            (m.nodes[c.target.node].name, c.target.path): m.get(
                clip.samplers[c.sampler].output
            )
            for c in clip.channels
        }
        for k in indices:
            over = {key: val[k] for key, val in tracks.items()}
            M = m.transforms(over)
            skin = M[m.ids] @ m.inv
            # The rasterizer bounds every vertex, including collapsed triangles.
            # Ignore distant hidden attachments only after composing their children
            # and recording the actual transforms of any skinned joints.
            hidden = ~M[:, :3, :3].any(axis=(1, 2))
            M[hidden, :3, 3] = 0
            yield np.concatenate([skin, M]).astype("f")

    def render(self, M, *, shadow=None, grounded=None, edge=None):
        """Render one pose with the same light in all views.

        The legacy shadow tuple holds horizontal slope, depth slope and
        dilation flags (X=1, Y=2). An inverse fit appends horizontal and
        vertical spread, vertical bias, fill, edge response and coverage.
        A full profile also specifies camera elevation, horizontal and
        vertical pixel offsets, key light azimuth and elevation, minimum
        shadow coverage, rotated sampling and texture level bias. The
        optional floor flag and ledge (Y, Z in metres) default to the
        model's animated markers or an unbroken ground plane. A model's
        spriteView replaces the camera and key light across its uniforms.
        Set self.view to None when measuring a new camera or light.
        """
        if not np.isfinite(M).all():
            raise ValueError("nonfinite joint transform")
        M = relative(M, self.origin)
        if self.bow is not None:
            M = self.bow(M)
        if grounded is None:
            grounded = self.floor is None or M[self.floor, :3, :3].any()
        if edge is None and self.ledge is not None and M[self.ledge, :3, :3].any():
            edge = M[self.ledge, 1:3, 3]
        if edge is not None and (
            not grounded or np.shape(edge) != (2,) or not np.isfinite(edge).all()
        ):
            raise ValueError(f"Invalid floor edge {edge!r}")
        bake = self.bake
        options = (self.gain if self.gain is not None else self.style,)
        special = not grounded or edge is not None
        if self.view is not None:
            shadow = sprite_view(self.view, shadow, self.gain is not None)
        if special and shadow is None:
            shadow = (0, 0.065, 0)
        if shadow is not None:
            dx, dz, dilation, *fit = shadow
            if not (-1 <= dx <= 1 and -1 <= dz <= 1 and dilation in range(4)):
                raise ValueError(f"Invalid shadow projection {shadow!r}")
            bake = renderer(projected=True, fitted=bool(fit), profiled=len(fit) == 14)
            options = (self.style, self.gain, dx, dz, dilation)
            if fit:
                if len(fit) not in (6, 14):
                    raise ValueError(f"Invalid render fit {fit!r}")
                width, depth, offset, fill, edge_gain, coverage = fit[:6]
                if not (
                    abs(width) <= 0.25
                    and abs(depth) <= 0.25
                    and abs(offset) <= 2
                    and -0.25 <= fill <= 0.5
                    and -1 <= edge_gain <= 1
                    and coverage in (1, 2, 3)
                ):
                    raise ValueError(f"Invalid render fit {fit!r}")
                if len(fit) == 14:
                    pitch, x, y, azimuth, elevation, threshold, rotate, lod = fit[6:]
                    if not (
                        25 <= pitch <= 42
                        and abs(x) <= 1
                        and abs(y) <= 1
                        and abs(azimuth) <= 180
                        and 0 <= elevation <= 90
                        and threshold in (1, 2, 3, 4)
                        and rotate in (0, 1)
                        and lod in (-1, 0, 1)
                    ):
                        raise ValueError(f"Invalid render profile {fit!r}")
                options += ((ct.c_float * len(fit))(*fit),)
            if special:
                bake = renderer(surface=True)
                if not fit:
                    options += (None,)
                options += (
                    int(len(fit) == 14),
                    None if edge is None else (ct.c_float * 2)(*edge),
                )
        # A different canvas center can round a sample across a triangle edge.
        # Keep the larger buffer local to the pose that needs it so a tall
        # carry or ladder frame cannot change later renders.
        side, out = self.side, self.out
        while bake(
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
            side * 2,
            self.threads,
            out.ctypes.data,
            self.boxes.ctypes.data,
            *options,
        ):
            if side >= 1024:
                raise ValueError("geometry out of bounds")
            side += 64
            out = np.empty((16, side, side, 3), "u1")
        for d, (l, t, r, b) in enumerate(self.boxes.tolist()):
            if r <= l or b <= t:
                raise ValueError("empty pose")
            yield (
                out[d, t:b, l:r].tobytes(),
                r - l,
                b - t,
                l - side // 2,
                t - side // 2,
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

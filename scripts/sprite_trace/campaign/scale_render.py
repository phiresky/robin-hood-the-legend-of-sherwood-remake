"""Render close-ups and sprite sheets at the same native poses from a campaign GLB.

Use scale_gallery.py to publish the result. The graphics context is only
needed for the close-ups. The comparison sheets use the campaign rasterizer.
"""

import json
from contextlib import ExitStack

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import VARIANTS, material_index, variant_names

from carryfit import subset
from cast_export import game_keys
from guard_restore_playback import read_tracks
from scale_gallery import safe_name
from stock_playback import world_matrices

VERTEX = """#version 330
in vec3 p;
in vec3 N;
in vec3 tint;
in vec2 uv;
out vec3 normal;
out vec3 rgb;
out vec2 v;
void main() {
    normal = N;
    rgb = tint;
    v = uv;
    gl_Position = vec4(p.x * 1.5, p.y, -p.z * .5, 1.);
}
"""

FRAGMENT = """#version 330
in vec3 normal;
in vec3 rgb;
uniform sampler2D col;
in vec2 v;
out vec4 frag;
void main() {
    vec3 n = normalize(normal);
    float key = max(0., dot(n, normalize(vec3(-.56, .74, .57))));
    float fill = max(0., dot(n, normalize(vec3(.86, .61, -.95))));
    float rim = pow(1. - clamp(n.z, 0., 1.), 3.);
    float f = .555 + .526 * key + .136 * fill + .071 * rim;
    frag = vec4(texture(col,v).rgb * rgb * f, 1.);
}
"""


def select_materials(a, doc, slot):
    """Use the stored default for an unmapped primitive, even after another slot."""
    for mesh, raw in zip(a.a.meshes, doc["meshes"], strict=True):
        for part, source in zip(mesh.primitives, raw["primitives"], strict=True):
            part.material = material_index(doc, source, slot)


def default_name(doc, names):
    """Identify a default only if all mapped primitives match one uniform."""
    parts = [p for m in doc["meshes"] for p in m["primitives"]]
    return next(
        (
            name
            for slot, name in enumerate(names)
            if all(material_index(doc, p, slot) == p["material"] for p in parts)
        ),
        None,
    )


def views_for(clips, family):
    usual = ["WaitingUpright", "WalkingUpright", "WaitingSword"]
    if family == "Archer":
        picks = ["AimingWithBow", "WalkingUpright"]
    elif family == "Crossbowman":
        picks = ["WaitingUpright", "AimingWithBow"]
    elif family == "LittleJohn":
        picks = ["WaitingUpright", "Whistling", "WaitingSword", "WalkingUpright"]
    elif family in (
        "Guard A",
        "Guard B",
        "Soldier A",
        "Soldier B",
        "RobinHood",
        "RobinTown",
    ):
        picks = ["WaitingUpright", "WaitingSword", "WalkingUpright", "AimingWithBow"]
    else:
        picks = []
    order = (
        picks
        + usual
        + [
            "WaitingAlerted",
            "WalkingSword",
            "WalkingStairs",
            "WaitingUprightBored",
            "BeingDead",
        ]
        + list(clips)
    )
    choices = list(dict.fromkeys(action for action in order if action in clips))
    if not choices:
        raise ValueError(f"No campaign clips on {family}")
    first, second = choices[0], choices[min(1, len(choices) - 1)]
    extra = clips[second]["extras"]
    k = len(extra["frames"]) // 3 if second != first else 0
    if second == "Whistling" and first != second:
        # Show both hands at the lips on the sound cue.
        k = extra["actionDone"]
        if not 0 <= k < len(extra["frames"]):
            raise ValueError(f"Invalid whistle cue on {family}")
    return [[first, 0, 22.5], [first, 0, -135], [second, k, -22.5]]


def frame_world(actor, clip, k):
    times, tracks, _ = read_tracks(actor, clip)
    native = game_keys(clip["extras"], times)[:-1]
    i = native[k]
    return world_matrices(actor, {key: t[i : i + 1] for key, t in tracks.items()})[0]


def model_parts(a, world):
    """Transform skinned body, clothing, attachments and rigid equipment."""
    parts = []
    bones = world[a.ids] @ a.inv
    images = {}
    for i, node in enumerate(a.nodes):
        if node.mesh is None:
            continue
        for p in a.a.meshes[node.mesh].primitives:
            attrs = p.attributes
            v = a.get(attrs.POSITION)
            n = a.get(attrs.NORMAL)
            if attrs.JOINTS_0 is not None:
                weights = a.get(attrs.WEIGHTS_0).astype("f")
                weights /= weights.sum(1, keepdims=True)
                m = np.einsum("vijk,vi->vjk", bones[a.get(attrs.JOINTS_0), :3], weights)
                n = np.einsum("vjk,vk->vj", m[:, :, :3], n)
                v = np.einsum("vjk,vk->vj", m[:, :, :3], v) + m[:, :, 3]
            else:
                m = world[i, :3, :3]
                if np.linalg.norm(m) < 1e-6:
                    continue
                n = n @ m.T
                v = v @ m.T + world[i, :3, 3]
            mat = a.a.materials[p.material].pbrMetallicRoughness
            uv = np.zeros((len(v), 2))
            if mat.baseColorTexture:
                uv = a.get(attrs.TEXCOORD_0)
                src = a.a.textures[mat.baseColorTexture.index].source
                if src not in images:
                    images[src] = a._texture(src)
                image = images[src]
            else:
                image = Image.new("RGB", (1, 1), "white")
            color = np.ones((len(v), 3))
            if attrs.COLOR_0 is not None:
                raw = a.get(attrs.COLOR_0)[:, :3]
                color = raw / (np.iinfo(raw.dtype).max if raw.dtype.kind == "u" else 1)
            color *= np.asarray(mat.baseColorFactor or [1] * 4)[:3]
            tint = np.clip(color, 0, 1) ** (1 / 2.2)
            parts.append((v, n, np.column_stack([uv, tint]), a.get(p.indices), image))
    if not parts:
        raise ValueError("Nothing visible in the selected pose")
    return parts


class Studio:
    size = (512, 768)

    def __enter__(self):
        import moderngl

        with ExitStack() as stack:
            self.ctx = moderngl.create_standalone_context(backend="egl")
            stack.callback(self.ctx.release)
            self.ctx.enable(moderngl.DEPTH_TEST)
            self.shader = self.ctx.program(
                vertex_shader=VERTEX, fragment_shader=FRAGMENT
            )
            stack.callback(self.shader.release)
            self.fb = self.ctx.simple_framebuffer(tuple(2 * i for i in self.size))
            stack.callback(self.fb.release)
            self.fb.use()
            self.cleanup = stack.pop_all()
        return self

    def __exit__(self, *args):
        self.cleanup.close()

    def view(self, parts, angle):
        rot = Rotation.from_euler("xy", [6, angle], degrees=True).as_matrix().T
        points = np.vstack([q[0] for q in parts]) @ rot
        span = np.ptp(points, axis=0)
        center = (points.max(0) + points.min(0)) / 2
        scale = 1.835 / max(span[0] * 1.5, span[1], span[2] * 0.5)
        self.fb.clear(0.1, 0.11, 0.13, 1)
        for v, n, attrs, indices, image in parts:
            with ExitStack() as stack:
                tex = self.ctx.texture(image.size, 3, image.tobytes())
                stack.callback(tex.release)
                tex.build_mipmaps()
                tex.use(0)
                vertices = np.column_stack([(v @ rot - center) * scale, n @ rot, attrs])
                vb = self.ctx.buffer(vertices.astype("f").tobytes())
                stack.callback(vb.release)
                ib = self.ctx.buffer(indices.astype("i").tobytes())
                stack.callback(ib.release)
                vao = self.ctx.vertex_array(
                    self.shader,
                    [(vb, "3f 3f 2f 3f", "p", "N", "uv", "tint")],
                    index_buffer=ib,
                )
                stack.callback(vao.release)
                vao.render()
        pic = Image.frombytes("RGB", self.fb.size, self.fb.read(components=3))
        return pic.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize(
            self.size, Image.Resampling.LANCZOS
        )


def sprite_rows(a, name, poses, colors, profiles):
    import contour_grade
    from batches import height
    from fastbake import STYLES, Fast
    from pixel_cast import read, transform
    from reconstruct_score import _reference, _rendered

    params = read(colors, name, "light")
    apply = transform(params, read(colors, name, "surface")["lighting"]["lut"])
    shadow = json.loads((profiles / "profiles" / (name + ".json")).read_bytes())[
        "shadow"
    ]
    coeff = json.loads((profiles / "edge" / (name + ".json")).read_bytes())["coeff"]
    renderer = Fast(name, height(name), 1, model=a, style=STYLES[params["style"]])
    for key, k, world in poses:
        yield [_reference(name, key, i, k) for i in range(16)]
        matrices = np.concatenate([world[a.ids] @ a.inv, world]).astype("f")
        row = []
        for frame in renderer.render(matrices, shadow=shadow):
            rgb, mask, x, y = _rendered(apply(frame) if apply else frame)
            if coeff is not None:
                rgb = contour_grade.apply(rgb, mask, coeff)
            row.append((rgb.copy(), mask.copy(), int(x), int(y)))
        yield row


def sheet(rows):
    """Use one pixel origin for both poses, both sources and every direction."""
    if len(rows) != 4 or any(len(row) != 16 for row in rows):
        raise ValueError("Expected two sprite pairs with 16 facings each")
    bounds = []
    for row in rows:
        for _, mask, x, y in row:
            iy, ix = np.nonzero(mask)
            if len(ix):
                bounds.append((ix.min() + x, iy.min() + y, ix.max() + x, iy.max() + y))
    if not bounds:
        raise ValueError("No visible sprites in either pose")
    left, top = np.min(bounds, axis=0)[:2]
    right, bottom = np.max(bounds, axis=0)[2:]
    w, h = max(40, int(right - left) + 6), max(53, int(bottom - top) + 6)
    if max(w, h) > 512:
        raise ValueError(f"Unexpected sprite extent {w} x {h}")
    image = Image.new("RGBA", (w * 16, h * len(rows)))
    for j, row in enumerate(rows):
        for i, (rgb, mask, x, y) in enumerate(row):
            cut = Image.new("RGBA", (w, h))
            cut.paste(
                Image.fromarray(rgb),
                (int(x - left) + 2, int(y - top) + 2),
                Image.fromarray(mask),
            )
            image.paste(cut, (w * i, j * h))
    return image, [w, h]


def render_bank(studio, src, tmp, colors, profiles, preview):
    family = safe_name(src.stem)
    actor, doc = subset(src, ())
    names = (
        variant_names(doc, family)
        if VARIANTS in doc.get("extensions", {})
        else [family]
    )
    clips = {c["name"]: c for c in doc["animations"]}
    if len(clips) != len(doc["animations"]):
        raise ValueError(f"Repeated clip name on {family}")
    views = views_for(clips, family)
    poses = [
        (clips[act]["extras"]["actionId"], k, frame_world(actor, clips[act], k))
        for act, k, _ in (views[0], views[2])
    ]
    info = {
        "key": family,
        "names": names,
        "default": default_name(doc, names),
        "kind": "preview" if preview else "work",
        "clips": len(clips),
        "actions": list(clips),
        "views": views,
        "size": src.stat().st_size,
        "native": sum(len(c["extras"]["frames"]) for c in clips.values()),
        "samples": sum(
            len(actor.get(c["samplers"][0]["input"])) for c in clips.values()
        ),
    }
    for slot, name in enumerate(names):
        select_materials(actor, doc, slot)
        for i, (_, _, angle) in enumerate(views):
            if i != 1:
                parts = model_parts(actor, poses[i // 2][2])
            pic = studio.view(parts, angle)
            pic.save(tmp / f"{name}-{i}.webp", quality=92, method=4)
        image, size = sheet(list(sprite_rows(actor, name, poses, colors, profiles)))
        image.save(tmp / (name + "-pixels.png"))
        (tmp / (name + "-size.json")).write_text(json.dumps(size))
        (tmp / (name + ".json")).write_text(json.dumps(dict(**info, name=name)))
    return names

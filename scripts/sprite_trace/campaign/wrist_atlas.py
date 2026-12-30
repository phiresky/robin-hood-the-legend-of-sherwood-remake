"""Fit small patches into unused space on Robin's existing 4K material maps."""

import shutil
import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, JpegImagePlugin
from scipy.ndimage import maximum_filter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


@dataclass
class Island:
    uv: np.ndarray
    indices: np.ndarray
    lo: np.ndarray
    hi: np.ndarray

    @property
    def size(self):
        return self.hi - self.lo


def charts(uv, faces, size):
    edges = np.column_stack([faces.ravel(), np.roll(faces, 1, axis=1).ravel()])
    graph = coo_matrix((np.ones(len(edges)), edges.T), shape=(len(uv),) * 2)
    count, labels = connected_components(graph, directed=False)
    for i in range(count):
        ids = np.flatnonzero(labels == i)
        pixels = uv[ids] * size
        lo = np.floor(pixels.min(0)).astype(int) - 8
        hi = np.ceil(pixels.max(0)).astype(int) + 8
        if np.any(lo < 0) or np.any(hi > size):
            raise ValueError("Hand chart too close to the texture border")
        yield Island(uv, ids, lo, hi)


def occupancy(uv, faces, size):
    # Rasterize conservatively in four-texel cells. Include the fringe across
    # the wrapped texture borders and a gutter around every retained island.
    shape = np.asarray(size) // 4
    image = Image.new("L", tuple(shape))
    draw = ImageDraw.Draw(image)
    for tri in (uv[faces] * shape).reshape(-1, 6).tolist():
        draw.polygon(tri, fill=1)
    return maximum_filter(np.asarray(image), 9, mode="wrap")


def layout(mask, islands):
    """Update UVs in place. Keep tangent axes aligned on all three maps."""
    boxes = []
    used = mask.copy()
    for part in sorted(islands, key=lambda x: -np.prod(x.size)):
        # Keep each chart upright with the same pixel aspect as the source.
        extent = np.ceil(part.size * 0.67).astype(int)
        w, h = (extent + 3) // 4
        sat = np.pad(
            used.cumsum(0, dtype=np.int32).cumsum(1, dtype=np.int32), ((1, 0), (1, 0))
        )
        overlap = sat[h:, w:] + sat[:-h, :-w] - sat[h:, :-w] - sat[:-h, w:]
        if not overlap.size or overlap.min():
            raise ValueError("No unused space for the hand textures")
        y, x = np.unravel_index(overlap.argmin(), overlap.shape)
        used[y : y + h, x : x + w] = 1
        start = np.array([x, y]) * 4
        size = np.array(mask.shape[::-1]) * 4
        local = (part.uv[part.indices] * size - part.lo) / part.size
        part.uv[part.indices] = (local * extent + start) / size
        boxes.append((tuple(np.r_[part.lo, part.hi]), tuple(start), tuple(extent)))
    return boxes


def sources(actor):
    model = actor.a
    mat = model.materials[model.meshes[0].primitives[0].material]
    maps = mat.pbrMetallicRoughness
    for tex in (
        maps.baseColorTexture,
        mat.normalTexture,
        maps.metallicRoughnessTexture,
    ):
        yield model.textures[tex.index].source


def encode_map(original, image, boxes):
    """Keep JPEG blocks outside the donor islands byte-for-byte quantized."""
    tool = shutil.which("jpegtran")
    if (
        tool
        and original.startswith(b"\xff\xd8")
        and b"-drop"
        in subprocess.run(
            [tool, "-help"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ).stdout
    ):
        with Image.open(BytesIO(original)) as decoded:
            sampling = JpegImagePlugin.get_sampling(decoded)
            tables = decoded.quantization
        # Chroma subsampling determines the minimum block we can replace.
        # The 16-texel occupancy gutter keeps every block clear of the body.
        w, h = {0: (8, 8), 1: (16, 8), 2: (16, 16)}[sampling]
        data = original
        with TemporaryDirectory() as work:
            file = Path(work) / "patch.jpg"
            for _, (x, y), (width, height) in boxes:
                left, top = x // w * w, y // h * h
                right, bottom = (
                    (x + width + w - 1) // w * w,
                    (y + height + h - 1) // h * h,
                )
                patch = image.crop((left, top, right, bottom))
                patch.save(file, format="JPEG", subsampling=sampling, qtables=tables)
                data = subprocess.run(
                    [tool, "-copy", "none", "-drop", f"+{left}+{top}", str(file)],
                    input=data,
                    stdout=subprocess.PIPE,
                    check=True,
                ).stdout
        return "image/jpeg", data

    # Without block replacement, store the decoded data losslessly. A second
    # JPEG encode would change the material on the entire model.
    buffer = BytesIO()
    image.save(buffer, format="PNG", compress_level=2)
    return "image/png", buffer.getvalue()


def transfer(recipient, donor, doc, binary, boxes):
    """Copy identical UV rectangles across base color, normals and roughness."""
    for k, (dst, src) in enumerate(
        zip(sources(recipient), sources(donor), strict=True)
    ):
        image = recipient.pic.copy() if k == 0 else recipient._texture(dst)
        source = donor.pic if k == 0 else donor._texture(src)
        if image.size != recipient.pic.size or source.size != recipient.pic.size:
            raise ValueError("Texture sizes differ from the UV packing grid")
        for region, origin, extent in boxes:
            piece = source.crop(region).resize(extent, Image.Resampling.LANCZOS)
            if k == 0:
                # Match the saturation of the visible skin under the bracers.
                color = np.array(
                    [[0.91, 0.083, 0.01], [0.094, 0.84, 0.062], [0.058, 0.191, 0.819]]
                )
                rgb = np.asarray(piece) @ color.T
                piece = Image.fromarray(rgb.clip(0, 255).astype("uint8"))
            image.paste(piece, origin)

        original = recipient.view(recipient.a.images[dst].bufferView)
        mime, data = encode_map(original, image, boxes)
        doc["images"][dst].update(bufferView=len(doc["bufferViews"]), mimeType=mime)
        doc["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
        )
        binary.extend(data)
        binary.extend(bytes(-len(binary) % 4))
        del data, original, image, source

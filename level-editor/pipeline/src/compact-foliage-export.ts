/** Offline production export of a compact hybrid foliage asset.
 *
 * Input is the baked result of a hybrid foliage recipe: one self-contained GLB
 * whose materials are tagged with `extras.fullAssetRegion`
 * (`wood-protected`, `wood-editable`, `foliage-editable`,
 * `source-patch-protected`) and whose inferred leaves are one
 * `EXT_mesh_gpu_instancing` node with an `RLE_compact_foliage` v1 material.
 * That file is an authoring export, not a library asset: it has no asset group,
 * no part nodes and no ownership metadata.
 *
 * Output is a GLB under the published static-asset contract:
 *
 * - `default` scene -> `map` (Z-up wrapper) -> asset group -> part nodes, with
 *   the group and part extras the projection library checks;
 * - every region carries the material metadata the editor's existing display
 *   policies read, so the source-only display neutralises exactly the inferred
 *   surfaces and each texture keeps its required sampling;
 * - textures are lossless WebP, geometry is losslessly meshopt-compressed.
 *
 * Geometry, instance transforms, chart rectangles and texture RGB are copied
 * byte for byte. Anything the recipe export does not state explicitly throws.
 *
 * TODO: the recipe bake itself (recipe package -> tagged GLB) still runs in a
 * browser because the recipes use canvas image access; only this stage is
 * offline.
 * TODO: animation phases are not handled; a recipe export with animations or
 * morph targets is rejected. */
import { createHash } from "node:crypto";
import sharp from "sharp";
import { compressGlb, decodeGlb, parseGlb } from "./meshopt-glb.ts";
import {
  COMPACT_FOLIAGE_CHART_ATTRIBUTES,
  COMPACT_FOLIAGE_EXTENSION,
  COMPACT_FOLIAGE_PLANE_ATTRIBUTE,
  COMPACT_FOLIAGE_PLANES,
  GPU_INSTANCING_EXTENSION,
  assertCompactFoliageChart,
  parseCompactFoliageContract,
  parseCompactFoliageViewFade,
  type CompactFoliageViewFade,
} from "../../shared/src/compact-foliage-contract.ts";

export const COMPACT_FOLIAGE_EXPORT_VERSION = 1;

// glTF JSON is validated field by field below; a nominal type adds nothing.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>;

export type CompactFoliageRegion =
  | "wood-protected"
  | "wood-native-projection"
  | "wood-editable"
  | "foliage-editable"
  | "foliage-backfill"
  | "source-patch-protected";

export interface CompactFoliagePart {
  /** Part node name, e.g. `building-052`; the descriptor's `parts[].node`. */
  node: string;
  /** Extras of the part node exactly as the published model exposes them. */
  extras: Record<string, unknown>;
  /** Recipe wood nodes (matched on `extras.name`, else `name`) this part owns. */
  wood: string[];
}

export interface CompactFoliageExportOptions {
  /** Library asset id; becomes the group's `asset_group`. */
  assetId: string;
  /** Display name of the asset group node. */
  groupName: string;
  parts: CompactFoliagePart[];
  /** Part node that owns the observed source patches and the inferred leaves. */
  foliagePart: string;
  nodeNames: { sourcePatches: string; leaves: string };
  materialNames: { sourcePatches: string; leaves: string; hiddenWoodSuffix: string };
  /** `nearest-required` locks the original pixels to nearest, unmipmapped
   * sampling; `display-preference` leaves them to the viewer's smoothing choice. */
  sourceSampling: "nearest-required" | "display-preference";
  /** Extra provenance extras merged into the generated (leaf and hidden wood)
   * materials and the source patch material. Keys must not collide with the
   * contract keys this exporter writes. */
  provenance: {
    generated: Record<string, string | number | boolean>;
    sourcePatches: Record<string, string | number | boolean>;
  };
  /** Recipe-only attributes that are intentionally not published, per region. */
  dropAttributes: { leaves: string[] };
  /** Source painting pinned on hidden wood that has no protected wood (on its mesh
   * or anywhere in the asset) to take it from. */
  sourcePaintingSha256?: string;
  /** Opt-in. Absent: protected wood images and UVs are copied unchanged. */
  /** Opt-in view-dependent hand-over. Requires source patches and exactly one recipe
   * `foliage-backfill` instanced node (and a back-fill node requires this option). The source
   * patches fade out and the back-fill fades in as the view leaves `nativeDirection` (the native
   * camera's projection ray in the recipe's Y-up frame, pointing away from the camera); see
   * `CompactFoliageViewFade`. Back-fill reuses the leaves' atlas and base map. */
  viewFade?: {
    nativeDirection: [number, number, number];
    band: { start: number; end: number };
    nodeName: string;
    materialName: string;
  };
  woodTextures?: {
    /** Keep only the texels the protected wood faces reference, moved by whole
     * texels into a smaller image. `marginTexels` of the original surrounding
     * texels travel with each island so bilinear taps read what they read before;
     * islands are placed on multiples of `alignTexels`. */
    repack: { marginTexels: number; alignTexels: number };
  };
}

export interface CompactFoliageExportReceipt {
  version: typeof COMPACT_FOLIAGE_EXPORT_VERSION;
  input_sha256: string;
  output_sha256: string;
  output_bytes: number;
  uncompressed_bytes: number;
  source_sampling: CompactFoliageExportOptions["sourceSampling"];
  extensions_required: string[];
  nodes: { name: string; part?: string; region?: string; triangles?: number; instances?: number }[];
  materials: { index: number; name: string; region: CompactFoliageRegion }[];
  images: {
    index: number;
    role: string;
    width: number;
    height: number;
    rgb_sha256: string;
    alpha: string;
    input_bytes: number;
    webp_bytes: number;
  }[];
  dropped_attributes: { region: string; attribute: string; count: number }[];
  wood_repack?: {
    image: number;
    before: [number, number];
    after: [number, number];
    islands: number;
    triangles: number;
    referenced_texels_with_margin: number;
    margin_texels: number;
    align_texels: number;
    max_texel_coordinate_error: number;
  }[];
  /** Recipe content no scene node draws, left out of the published model. */
  dropped_unreferenced?: { meshes: number; materials: number; textures: number; images: number; samplers: number };
  /** Present only for a recipe without observed source patches (an entirely inferred crown). */
  source_patches?: "none";
  /** Present only with the `viewFade` option. */
  view_fade?: { fade: Omit<CompactFoliageViewFade, "role">; back_fill_instances: number; back_fill_material: number };
  /** Images the option left unchanged because repacking would not shrink them. */
  wood_repack_kept?: { image: number; size: [number, number]; reason: string }[];
  added_attributes: { region: string; attribute: string; count: number; value: number[] }[];
  expanded_triangles: number;
  decoded_buffer_views_exact: true;
}

const REGIONS: readonly CompactFoliageRegion[] = [
  "wood-protected",
  "wood-native-projection",
  "wood-editable",
  "foliage-editable",
  "foliage-backfill",
  "source-patch-protected",
];
/** Recipe-private material extras that never reach a published model. */
const PRIVATE_MATERIAL_EXTRAS = ["fullAssetRegion", "rleSampling", "rleCompactKind"];
const MAP_ROTATION = [-Math.SQRT1_2, 0, 0, Math.SQRT1_2];
/** Inverse of the map wrapper: places Y-up recipe geometry below a Z-up part. */
const Y_UP_BELOW_MAP = [1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1];
const NEAREST = 9728,
  LINEAR = 9729,
  LINEAR_MIPMAP_LINEAR = 9987,
  CLAMP = 33071;
const OWNERSHIP_ALPHA = "one=observed,zero=inferred;material remains opaque";
const FOLIAGE_EXTRAS = {
  foliage_physical_opacity: true,
  foliage_alpha_cutoff: 0.5,
  opacity_semantics: "physical-coverage",
  projection_preserve: true,
  source_ownership_semantics: "separate-mask",
  source_ownership_channel: "vertex-color-r",
};

function fail(message: string): never {
  throw new Error(`Compact foliage export: ${message}`);
}
const sha256 = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");

const COMPONENT_BYTES: Record<number, number> = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const TYPE_SIZES: Record<string, number> = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };

/** Tightly packed accessor bytes. Sparse, offset or interleaved layouts throw. */
function accessorBytes(json: Json, bin: Uint8Array, index: unknown, what: string): Uint8Array {
  const accessor = json.accessors?.[index as number];
  if (!accessor) fail(`${what} has no accessor`);
  const width = COMPONENT_BYTES[accessor.componentType],
    size = TYPE_SIZES[accessor.type];
  const view = json.bufferViews?.[accessor.bufferView];
  if (!width || !size || !view || accessor.sparse || (accessor.byteOffset ?? 0) !== 0)
    fail(`${what} has an unsupported accessor layout`);
  if (view.byteStride !== undefined && view.byteStride !== width * size)
    fail(`${what} is interleaved`);
  const length = accessor.count * width * size,
    offset = view.byteOffset ?? 0;
  if (view.buffer !== 0 || length > view.byteLength || offset + length > bin.length)
    fail(`${what} lies outside its buffer`);
  return bin.subarray(offset, offset + length);
}

function floats(json: Json, bin: Uint8Array, index: unknown, size: number, what: string) {
  const accessor = json.accessors?.[index as number];
  if (!accessor || accessor.componentType !== 5126 || TYPE_SIZES[accessor.type] !== size)
    fail(`${what} must be float${size}`);
  const bytes = accessorBytes(json, bin, index, what);
  // Copy: the BIN chunk is not guaranteed to be 4-byte aligned in memory.
  return new Float32Array(Uint8Array.from(bytes).buffer);
}

function nodeMatrix(node: Json): number[] {
  if (node.matrix) return node.matrix as number[];
  const [x, y, z, w] = (node.rotation ?? [0, 0, 0, 1]) as number[],
    [sx, sy, sz] = (node.scale ?? [1, 1, 1]) as number[],
    [tx, ty, tz] = (node.translation ?? [0, 0, 0]) as number[];
  return [
    (1 - 2 * (y! * y! + z! * z!)) * sx!,
    2 * (x! * y! + z! * w!) * sx!,
    2 * (x! * z! - y! * w!) * sx!,
    0,
    2 * (x! * y! - z! * w!) * sy!,
    (1 - 2 * (x! * x! + z! * z!)) * sy!,
    2 * (y! * z! + x! * w!) * sy!,
    0,
    2 * (x! * z! + y! * w!) * sz!,
    2 * (y! * z! - x! * w!) * sz!,
    (1 - 2 * (x! * x! + y! * y!)) * sz!,
    0,
    tx!,
    ty!,
    tz!,
    1,
  ];
}
const multiply = (a: number[], b: number[]) =>
  Array.from({ length: 16 }, (_, i) => {
    const column = Math.floor(i / 4),
      row = i % 4;
    let sum = 0;
    for (let k = 0; k < 4; k++) sum += a[k * 4 + row]! * b[column * 4 + k]!;
    return sum;
  });
const IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
/** The recipe stores wrapper rotations in single precision. */
const near = (a: number[], b: number[]) => a.every((value, i) => Math.abs(value - b[i]!) <= 1e-6);

type Decoded = { width: number; height: number; rgba: Buffer };
async function decodeImage(bytes: Uint8Array, what: string): Promise<Decoded> {
  const { data, info } = await sharp(bytes).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  if (info.channels !== 4 || data.length !== info.width * info.height * 4)
    fail(`${what} did not decode to 8-bit RGBA`);
  return { width: info.width, height: info.height, rgba: data };
}
/** Lossless WebP keeping RGB below zero alpha; the round trip is verified. */
async function encodeWebp(image: Decoded, what: string): Promise<Buffer> {
  const encoded = await sharp(image.rgba, {
    raw: { width: image.width, height: image.height, channels: 4 },
  })
    .webp({ lossless: true, exact: true, effort: 6 })
    .toBuffer();
  const back = await decodeImage(encoded, what);
  if (back.width !== image.width || back.height !== image.height || !back.rgba.equals(image.rgba))
    fail(`${what} did not survive lossless WebP encoding`);
  return encoded;
}
function rgbHash(image: Decoded): string {
  const rgb = Buffer.alloc(image.width * image.height * 3);
  for (let i = 0, o = 0; i < image.rgba.length; i += 4) {
    rgb[o++] = image.rgba[i]!;
    rgb[o++] = image.rgba[i + 1]!;
    rgb[o++] = image.rgba[i + 2]!;
  }
  return sha256(rgb);
}

/** SHA-256 of an embedded image's decoded 8-bit RGB, ignoring its alpha channel. */
export async function imageRgbSha256(bytes: Uint8Array): Promise<string> {
  return rgbHash(await decodeImage(bytes, "image"));
}

function mergeExtras(base: Json, extra: Record<string, unknown>, what: string): Json {
  for (const key of Object.keys(extra))
    if (key in base) fail(`${what} provenance overrides contract field ${key}`);
  return { ...base, ...extra };
}

/** Remove meshes no scene node draws and the materials, textures, images and samplers only
 * they use, renumbering references. A recipe without such leftovers is not touched. */
function pruneUnreferenced(json: Json): CompactFoliageExportReceipt["dropped_unreferenced"] {
  const nodes = new Set<number>();
  const visit = (n: number) => {
    if (nodes.has(n)) return;
    nodes.add(n);
    for (const child of json.nodes[n].children ?? []) visit(child);
  };
  for (const scene of json.scenes ?? []) for (const n of scene.nodes ?? []) visit(n);
  const keep = { meshes: new Set<number>(), materials: new Set<number>(), textures: new Set<number>(), images: new Set<number>(), samplers: new Set<number>() };
  for (const n of nodes) if (json.nodes[n].mesh !== undefined) keep.meshes.add(json.nodes[n].mesh);
  for (const m of keep.meshes) for (const primitive of json.meshes[m].primitives) if (primitive.material !== undefined) keep.materials.add(primitive.material);
  for (const m of keep.materials) {
    const material = json.materials[m];
    for (const slot of [material.pbrMetallicRoughness?.baseColorTexture, material.pbrMetallicRoughness?.metallicRoughnessTexture, material.emissiveTexture, material.normalTexture, material.occlusionTexture])
      if (slot) keep.textures.add(slot.index);
    const atlas = material.extensions?.[COMPACT_FOLIAGE_EXTENSION]?.atlas?.index;
    if (atlas !== undefined) keep.textures.add(atlas);
  }
  for (const t of keep.textures) {
    const texture = json.textures?.[t];
    if (!texture) fail(`material references missing texture ${t}`);
    if (texture.source !== undefined) keep.images.add(texture.source);
    if (texture.sampler !== undefined) keep.samplers.add(texture.sampler);
  }
  const dropped = {
    meshes: (json.meshes ?? []).length - keep.meshes.size,
    materials: (json.materials ?? []).length - keep.materials.size,
    textures: (json.textures ?? []).length - keep.textures.size,
    images: (json.images ?? []).length - keep.images.size,
    samplers: (json.samplers ?? []).length - keep.samplers.size,
  };
  if (!Object.values(dropped).some((count) => count > 0)) return undefined;
  const renumber = (table: string, kept: Set<number>) => {
    const map = new Map<number, number>();
    json[table] = (json[table] ?? []).filter((_: unknown, index: number) => {
      if (!kept.has(index)) return false;
      map.set(index, map.size);
      return true;
    });
    return map;
  };
  const meshes = renumber("meshes", keep.meshes),
    materials = renumber("materials", keep.materials),
    textures = renumber("textures", keep.textures),
    images = renumber("images", keep.images),
    samplers = renumber("samplers", keep.samplers);
  for (const node of json.nodes) if (node.mesh !== undefined && nodes.has(json.nodes.indexOf(node))) node.mesh = meshes.get(node.mesh);
  // Nodes outside every scene keep nothing drawable.
  for (const [index, node] of (json.nodes as Json[]).entries()) if (!nodes.has(index)) delete node.mesh;
  for (const mesh of json.meshes) for (const primitive of mesh.primitives) if (primitive.material !== undefined) primitive.material = materials.get(primitive.material);
  for (const material of json.materials) {
    for (const slot of [material.pbrMetallicRoughness?.baseColorTexture, material.pbrMetallicRoughness?.metallicRoughnessTexture, material.emissiveTexture, material.normalTexture, material.occlusionTexture])
      if (slot) slot.index = textures.get(slot.index);
    const contract = material.extensions?.[COMPACT_FOLIAGE_EXTENSION];
    if (contract?.atlas?.index !== undefined) contract.atlas.index = textures.get(contract.atlas.index);
  }
  for (const texture of json.textures) {
    if (texture.source !== undefined) texture.source = images.get(texture.source);
    if (texture.sampler !== undefined) texture.sampler = samplers.get(texture.sampler);
  }
  return dropped;
}

type WoodRepack = {
  image: Decoded;
  /** Replacement bytes of each rewritten TEXCOORD_0 accessor. */
  accessors: Map<number, Uint8Array>;
  record: NonNullable<CompactFoliageExportReceipt["wood_repack"]>[number];
};

/** Move the texel islands that `faces` reference into a smaller image.
 *
 * Every island is an axis-aligned block of ORIGINAL texels (referenced texels
 * plus `margin` texels around them), translated by a whole number of texels, so
 * a bilinear tap inside a face reads exactly the texels it read before. New UVs
 * are the old texel coordinates plus that translation, divided by the new size;
 * the only change is float32 rounding of the quotient, reported as
 * `max_texel_coordinate_error`. Texels outside every island get alpha 0, which
 * the ownership convention reads as "not observed" and which keeps lossy runtime
 * block compression away from native-visible wood.
 *
 * TODO: mip levels above 0 are not preserved (blocks have new neighbours and new
 * alignment). Views that minify this texture can differ; the native camera view
 * is checked by the browser proof, not by this function. */
function repackProtectedWood(
  imageIndex: number,
  source: Decoded,
  faces: { uvAccessor: number; uv: Float32Array; indices: Uint32Array }[],
  foreignVertices: Map<number, Set<number>>,
  options: { marginTexels: number; alignTexels: number },
): WoodRepack | null {
  const { marginTexels: margin, alignTexels: align } = options;
  if (!Number.isInteger(margin) || margin < 1 || margin > 64 || !Number.isInteger(align) || align < 1 || align > 64)
    fail("wood repack margin and alignment must be integers in 1..64");
  const W = source.width,
    H = source.height;
  // Texels any face can touch: conservative rasterisation, grown by the margin.
  type Tri = { face: number; t: number; cx: number; cy: number; x0: number; y0: number; x1: number; y1: number };
  const tris: Tri[] = [];
  const base = new Uint8Array(W * H);
  for (const [f, face] of faces.entries()) {
    for (const value of face.uv) if (!(value >= 0 && value <= 1)) fail(`wood image ${imageIndex} is addressed outside [0, 1]; it cannot be repacked`);
    for (let t = 0; t < face.indices.length; t += 3) {
      const x: number[] = [],
        y: number[] = [];
      for (let k = 0; k < 3; k++) {
        const i = face.indices[t + k]!;
        if (foreignVertices.get(face.uvAccessor)?.has(i)) fail(`wood image ${imageIndex}: a vertex is shared with another texture`);
        x.push(face.uv[i * 2]! * W);
        y.push(face.uv[i * 2 + 1]! * H);
      }
      const top = Math.min(H - 1, Math.floor(Math.min(...y))),
        bottom = Math.min(H - 1, Math.floor(Math.max(...y)));
      let left = W,
        right = -1;
      for (let row = top; row <= bottom; row++) {
        // Horizontal extent of the triangle within the texel row [row, row + 1].
        let lo = Infinity,
          hi = -Infinity;
        for (let e = 0; e < 3; e++) {
          const ax = x[e]!,
            ay = y[e]!,
            bx = x[(e + 1) % 3]!,
            by = y[(e + 1) % 3]!;
          const ya = Math.max(row, Math.min(ay, by)),
            yb = Math.min(row + 1, Math.max(ay, by));
          if (ya > yb) continue;
          for (const yy of [ya, yb]) {
            const xx = ay === by ? ax : ax + ((yy - ay) / (by - ay)) * (bx - ax);
            lo = Math.min(lo, xx, ay === by ? bx : xx);
            hi = Math.max(hi, xx, ay === by ? bx : xx);
          }
        }
        if (lo > hi) continue;
        const from = Math.min(W - 1, Math.floor(lo)),
          to = Math.min(W - 1, Math.floor(hi));
        base.fill(1, row * W + from, row * W + to + 1);
        left = Math.min(left, from);
        right = Math.max(right, to);
      }
      if (right < 0) fail(`wood image ${imageIndex}: a degenerate face covers no texel`);
      tris.push({ face: f, t, cx: (x[0]! + x[1]! + x[2]!) / 3, cy: (y[0]! + y[1]! + y[2]!) / 3, x0: left, x1: right, y0: top, y1: bottom });
    }
  }
  const triangles = tris.length;
  if (!triangles) fail(`wood image ${imageIndex} has no faces`);
  const wide = new Uint8Array(W * H),
    mask = new Uint8Array(W * H);
  for (let row = 0; row < H; row++)
    for (let col = 0; col < W; col++)
      if (base[row * W + col]) wide.fill(1, row * W + Math.max(0, col - margin), row * W + Math.min(W - 1, col + margin) + 1);
  for (let row = 0; row < H; row++)
    for (let col = 0; col < W; col++)
      if (wide[row * W + col]) for (let r = Math.max(0, row - margin); r <= Math.min(H - 1, row + margin); r++) mask[r * W + col] = 1;
  // Connected islands; each travels as its bounding block of original texels. Blocks may
  // overlap in the source image: both copies then hold the same original texels.
  const label = new Int32Array(W * H).fill(-1);
  const rects: { x0: number; y0: number; x1: number; y1: number }[] = [];
  const stack: number[] = [];
  for (let start = 0; start < mask.length; start++) {
    if (!mask[start] || label[start] !== -1) continue;
    const rect = { x0: W, y0: H, x1: -1, y1: -1 };
    label[start] = rects.length;
    stack.push(start);
    while (stack.length) {
      const at = stack.pop()!,
        px = at % W,
        py = (at - px) / W;
      rect.x0 = Math.min(rect.x0, px);
      rect.x1 = Math.max(rect.x1, px);
      rect.y0 = Math.min(rect.y0, py);
      rect.y1 = Math.max(rect.y1, py);
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]] as const) {
        const nx = px + dx,
          ny = py + dy;
        if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
        const next = ny * W + nx;
        if (mask[next] && label[next] === -1) {
          label[next] = rects.length;
          stack.push(next);
        }
      }
    }
    rects.push(rect);
  }
  // Shelf packing, tallest first; the best of a few widths. Deterministic.
  const up = (value: number) => Math.ceil(value / align) * align;
  const order = rects
    .map((r, island) => ({ ...r, island, w: r.x1 - r.x0 + 1, h: r.y1 - r.y0 + 1, nx: 0, ny: 0 }))
    .sort((a, b) => b.h - a.h || b.w - a.w || a.y0 - b.y0 || a.x0 - b.x0);
  const area = order.reduce((n, r) => n + up(r.w) * up(r.h), 0);
  const widest = Math.max(...order.map((r) => up(r.w)));
  let best: { width: number; height: number; placed: [number, number][] } | undefined;
  for (const factor of [0.7, 0.85, 1, 1.2, 1.45, 1.75, 2.1]) {
    const width = Math.max(widest, up(Math.ceil(Math.sqrt(area) * factor)));
    let cx = 0,
      cy = 0,
      shelf = 0;
    const placed: [number, number][] = [];
    for (const r of order) {
      if (cx + r.w > width) {
        cy += shelf;
        cx = 0;
        shelf = 0;
      }
      placed.push([cx, cy]);
      cx += up(r.w);
      shelf = Math.max(shelf, up(r.h));
    }
    const height = cy + shelf;
    if (!best || width * height < best.width * best.height) best = { width, height, placed };
  }
  const { width, height } = best!;
  const sized = order.map((r, i) => ({ ...r, nx: best!.placed[i]![0], ny: best!.placed[i]![1] }));
  if (width * height >= W * H) return null;
  const rgba = Buffer.alloc(width * height * 4); // alpha 0 outside the islands
  let copied = 0;
  for (const r of sized)
    for (let row = 0; row < r.h; row++) {
      source.rgba.copy(rgba, ((r.ny + row) * width + r.nx) * 4, ((r.y0 + row) * W + r.x0) * 4, ((r.y0 + row) * W + r.x0 + r.w) * 4);
      copied += r.w;
    }
  // UVs: same texel coordinates, translated.
  const accessors = new Map<number, Uint8Array>();
  const byIsland = new Map(sized.map((r) => [r.island, r]));
  const triAt = new Map(tris.map((m) => [`${m.face}:${m.t}`, m]));
  const rewritten = new Map<number, { uv: Float32Array; done: Uint8Array }>();
  let error = 0;
  for (const face of faces) {
    let target = rewritten.get(face.uvAccessor);
    if (!target) rewritten.set(face.uvAccessor, (target = { uv: Float32Array.from(face.uv), done: new Uint8Array(face.uv.length / 2) }));
    for (let t = 0; t < face.indices.length; t += 3) {
      const corners = [0, 1, 2].map((k) => face.indices[t + k]!);
      const xs = corners.map((i) => face.uv[i * 2]! * W),
        ys = corners.map((i) => face.uv[i * 2 + 1]! * H);
      const tri = triAt.get(`${faces.indexOf(face)}:${t}`)!;
      const rect = byIsland.get(label[Math.min(H - 1, Math.floor(tri.cy)) * W + Math.min(W - 1, Math.floor(tri.cx))]!);
      if (!rect) fail(`wood image ${imageIndex}: a face lies outside every island`);
      // The island holds every texel a bilinear tap inside this face reads.
      if (tri.x0 - 1 < rect.x0 && tri.x0 > 0 || tri.x1 + 1 > rect.x1 && tri.x1 < W - 1 || tri.y0 - 1 < rect.y0 && tri.y0 > 0 || tri.y1 + 1 > rect.y1 && tri.y1 < H - 1)
        fail(`wood image ${imageIndex}: a face reaches outside its island`);
      for (const [k, i] of corners.entries()) {
        const tx = xs[k]! - rect.x0 + rect.nx,
          ty = ys[k]! - rect.y0 + rect.ny;
        const u = Math.fround(tx / width),
          v = Math.fround(ty / height);
        if (target.done[i]) {
          if (target.uv[i * 2] !== u || target.uv[i * 2 + 1] !== v) fail(`wood image ${imageIndex}: a vertex belongs to two islands`);
          continue;
        }
        target.done[i] = 1;
        target.uv[i * 2] = u;
        target.uv[i * 2 + 1] = v;
        error = Math.max(error, Math.abs(u * width - tx), Math.abs(v * height - ty));
      }
    }
  }
  for (const [accessor, { uv }] of rewritten) accessors.set(accessor, new Uint8Array(uv.buffer, uv.byteOffset, uv.byteLength));
  return {
    image: { width, height, rgba },
    accessors,
    record: {
      image: imageIndex,
      before: [W, H],
      after: [width, height],
      islands: sized.length,
      triangles,
      referenced_texels_with_margin: copied,
      margin_texels: margin,
      align_texels: align,
      max_texel_coordinate_error: error,
    },
  };
}

export async function exportCompactFoliageGlb(
  recipeGlb: Uint8Array,
  options: CompactFoliageExportOptions,
): Promise<{ glb: Uint8Array; receipt: CompactFoliageExportReceipt }> {
  const { json, bin } = parseGlb(await decodeGlb(recipeGlb)) as { json: Json; bin: Uint8Array };
  if (json.buffers?.length !== 1 || json.buffers[0].uri !== undefined)
    fail("recipe export must be one embedded GLB buffer");
  if (json.animations?.length || json.skins?.length) fail("animated recipe exports are unsupported");
  for (const name of [COMPACT_FOLIAGE_EXTENSION, GPU_INSTANCING_EXTENSION])
    if (!json.extensionsRequired?.includes(name)) fail(`recipe export does not require ${name}`);
  for (const name of json.extensionsUsed ?? [])
    if (!["KHR_materials_unlit", COMPACT_FOLIAGE_EXTENSION, GPU_INSTANCING_EXTENSION].includes(name))
      fail(`recipe export uses unsupported extension ${name}`);
  if (!/^[a-z0-9][a-z0-9-]*$/.test(options.assetId)) fail("invalid asset id");
  if (!options.parts.length || new Set(options.parts.map((p) => p.node)).size !== options.parts.length)
    fail("parts must be unique and nonempty");
  if (!options.parts.some((part) => part.node === options.foliagePart))
    fail(`foliage part ${options.foliagePart} is not a declared part`);

  const droppedUnreferenced = pruneUnreferenced(json);

  // --- classify materials -------------------------------------------------
  const materials = (json.materials ?? []) as Json[];
  const region = materials.map((material, index) => {
    const value = material.extras?.fullAssetRegion;
    if (!REGIONS.includes(value)) fail(`material ${index} has no known fullAssetRegion`);
    if (!material.extensions?.KHR_materials_unlit) fail(`material ${index} is not unlit`);
    if (material.pbrMetallicRoughness?.baseColorFactor?.some((v: number) => v !== 1))
      fail(`material ${index} has a colour factor`);
    if (material.pbrMetallicRoughness?.baseColorTexture?.extensions || material.emissiveTexture)
      fail(`material ${index} has unsupported texture slots`);
    // A recipe kit tags every native-visible wood face "wood-protected"; the required nearest
    // sampling is what distinguishes a native projection from a bark atlas.
    if (value === "wood-protected" && material.extras.export_rgb_sampling === "nearest-required") return "wood-native-projection";
    return value as CompactFoliageRegion;
  });
  const only = (wanted: CompactFoliageRegion) => {
    const found = region.flatMap((value, index) => (value === wanted ? [index] : []));
    if (found.length !== 1) fail(`recipe export needs exactly one ${wanted} material`);
    return found[0]!;
  };
  const leafMaterial = only("foliage-editable");
  // A tree whose crown is entirely inferred has no observed source patches: the recipe then
  // carries neither the material nor the node, and none is emitted.
  const sourceMaterial = region.includes("source-patch-protected") ? only("source-patch-protected") : undefined;
  const contract = parseCompactFoliageContract(
    materials[leafMaterial]!.extensions[COMPACT_FOLIAGE_EXTENSION],
  );
  if (contract.viewFade) fail("recipe leaves must not carry a view fade; the exporter adds it");
  // Opt-in back-fill: a second instanced leaf node drawn only away from the native camera.
  const backFillMaterial = region.includes("foliage-backfill") ? only("foliage-backfill") : undefined;
  if ((backFillMaterial === undefined) !== (options.viewFade === undefined))
    fail(backFillMaterial === undefined ? "viewFade needs a foliage-backfill node" : "back-fill needs the viewFade option");
  if (options.viewFade && sourceMaterial === undefined) fail("viewFade needs source patches to hand over from");
  const fade = options.viewFade && {
    version: 1 as const,
    nativeDirection: options.viewFade.nativeDirection,
    band: { kind: "view-angle-smoothstep-deg" as const, start: options.viewFade.band.start, end: options.viewFade.band.end },
    dither: "bayer4x4-screen" as const,
  };
  if (fade) {
    parseCompactFoliageViewFade({ ...fade, role: "shell" });
    const own = parseCompactFoliageContract(materials[backFillMaterial!]!.extensions?.[COMPACT_FOLIAGE_EXTENSION]);
    if (JSON.stringify(own) !== JSON.stringify(contract)) fail("back-fill must carry the leaves' contract (same atlas)");
  }
  for (const [index, material] of materials.entries())
    if (index !== leafMaterial && index !== backFillMaterial && material.extensions[COMPACT_FOLIAGE_EXTENSION])
      fail(`material ${index} carries the leaf contract outside the leaf region`);
  const baseTexture = (index: number): number => {
    const texture = materials[index]!.pbrMetallicRoughness?.baseColorTexture;
    if (!texture || (texture.texCoord ?? 0) !== 0 || !json.textures?.[texture.index])
      fail(`material ${index} has no base colour texture on TEXCOORD_0`);
    return texture.index as number;
  };
  const atlasTexture = contract.atlas.index;
  if (!json.textures?.[atlasTexture]) fail("missing compact foliage atlas texture");
  const mask = (index: number, sided: boolean) => {
    const material = materials[index]!;
    if (material.alphaMode !== "MASK" || material.alphaCutoff !== 0.5 || material.doubleSided !== sided)
      fail(`material ${index} must be a ${sided ? "double" : "single"}-sided MASK 0.5 cutout`);
  };
  mask(leafMaterial, true);
  if (sourceMaterial !== undefined) mask(sourceMaterial, true);
  if (backFillMaterial !== undefined) {
    mask(backFillMaterial, true);
    if (baseTexture(backFillMaterial) !== baseTexture(leafMaterial)) fail("back-fill must reuse the leaves' base map");
  }
  for (const [index, value] of region.entries()) {
    if (value !== "wood-protected" && value !== "wood-editable" && value !== "wood-native-projection") continue;
    if ((materials[index]!.alphaMode ?? "OPAQUE") !== "OPAQUE") fail(`wood material ${index} is not opaque`);
    if (value === "wood-native-projection" && baseTexture(index) === atlasTexture)
      fail(`native-projection wood material ${index} uses the generated atlas`);
    if (value === "wood-editable" && baseTexture(index) !== atlasTexture)
      fail(`hidden wood material ${index} does not use the generated atlas`);
    if (value === "wood-protected" && baseTexture(index) === atlasTexture)
      fail(`protected wood material ${index} uses the generated atlas`);
  }
  if ((sourceMaterial !== undefined && baseTexture(sourceMaterial) === atlasTexture) || baseTexture(leafMaterial) === atlasTexture)
    fail("foliage base maps must be separate from the generated atlas");

  // --- locate nodes and their recipe world transforms ----------------------
  const nodes = (json.nodes ?? []) as Json[];
  const world = new Map<number, number[]>();
  const visit = (index: number, parent: number[]) => {
    if (world.has(index)) fail(`node ${index} has several parents`);
    const matrix = multiply(parent, nodeMatrix(nodes[index]!));
    world.set(index, matrix);
    for (const child of nodes[index]!.children ?? []) visit(child, matrix);
  };
  if (json.scenes?.length !== 1) fail("recipe export must have exactly one scene");
  for (const root of json.scenes[0].nodes) visit(root, IDENTITY);
  const meshNodes = nodes.flatMap((node, index) => (node.mesh === undefined ? [] : [index]));
  for (const index of meshNodes) if (!world.has(index)) fail(`mesh node ${index} is outside the scene`);
  const meshUsers = new Map<number, number>();
  for (const index of meshNodes) meshUsers.set(nodes[index]!.mesh, (meshUsers.get(nodes[index]!.mesh) ?? 0) + 1);
  if ([...meshUsers.values()].some((count) => count !== 1)) fail("recipe meshes must not be shared");
  const regionsOf = (node: Json) =>
    new Set<CompactFoliageRegion>(
      (json.meshes[node.mesh].primitives as Json[]).map((primitive) => {
        if ((primitive.mode ?? 4) !== 4 || primitive.targets) fail("recipe primitives must be static triangles");
        const value = region[primitive.material];
        if (!value) fail("recipe primitive has no material");
        return value;
      }),
    );
  let leafNode: number | undefined, sourceNode: number | undefined, backFillNode: number | undefined;
  const woodNodes = new Map<string, number>();
  for (const index of meshNodes) {
    const node = nodes[index]!,
      found = regionsOf(node);
    const instanced = node.extensions?.[GPU_INSTANCING_EXTENSION] !== undefined;
    if (found.has("foliage-editable")) {
      if (found.size !== 1 || !instanced || leafNode !== undefined || json.meshes[node.mesh].primitives.length !== 1)
        fail("inferred leaves must be exactly one instanced single-primitive node");
      leafNode = index;
    } else if (found.has("foliage-backfill")) {
      if (found.size !== 1 || !instanced || backFillNode !== undefined || json.meshes[node.mesh].primitives.length !== 1)
        fail("back-fill must be exactly one instanced single-primitive node");
      backFillNode = index;
    } else if (instanced) fail(`node ${index} instances ordinary geometry`);
    else if (found.has("source-patch-protected")) {
      if (found.size !== 1 || sourceNode !== undefined || json.meshes[node.mesh].primitives.length !== 1)
        fail("source patches must be exactly one single-primitive node");
      sourceNode = index;
    } else {
      const key = node.extras?.name ?? node.name;
      if (typeof key !== "string" || !key || woodNodes.has(key)) fail(`wood node ${index} has no unique name`);
      woodNodes.set(key, index);
    }
  }
  if (leafNode === undefined) fail("recipe export lacks leaves");
  if ((sourceNode === undefined) !== (sourceMaterial === undefined))
    fail(sourceNode === undefined ? "recipe export lacks source patches" : "source patch node without a source patch material");
  // Leaves and source patches were built directly in the Y-up display frame.
  for (const [what, index] of [["leaf", leafNode], ["source patch", sourceNode], ["back-fill", backFillNode]] as const)
    if (index !== undefined && !world.get(index)!.every((value, i) => value === IDENTITY[i]))
      fail(`${what} node has an unbaked recipe transform`);
  const mapMatrix = nodeMatrix({ rotation: MAP_ROTATION });
  const claimed = new Set<string>();
  for (const part of options.parts)
    for (const name of part.wood) {
      const index = woodNodes.get(name);
      if (index === undefined || claimed.has(name)) fail(`part ${part.node} names unknown or reused wood ${name}`);
      claimed.add(name);
      // Wood vertices are already Z-up part-local below the map wrapper.
      if (!near(world.get(index)!, mapMatrix)) fail(`wood ${name} is not in the map wrapper frame`);
    }
  for (const name of woodNodes.keys()) if (!claimed.has(name)) fail(`wood ${name} is not assigned to a part`);

  // --- output assembly -----------------------------------------------------
  const out: Json = {
    asset: { version: "2.0", generator: `RLE compact foliage export v${COMPACT_FOLIAGE_EXPORT_VERSION}` },
    scene: 0,
    scenes: [{ name: "default", nodes: [0] }],
    nodes: [],
    meshes: [],
    materials: [],
    textures: [],
    images: [],
    samplers: [],
    accessors: [],
    bufferViews: [],
    buffers: [],
  };
  const payloads: Uint8Array[] = [];
  const addView = (data: Uint8Array, target?: number): number => {
    payloads.push(data);
    out.bufferViews.push({ buffer: 0, byteOffset: 0, byteLength: data.length, ...(target ? { target } : {}) });
    return out.bufferViews.length - 1;
  };
  const copied = new Map<number, number>();
  const copyAccessor = (index: unknown, what: string, target?: number): number => {
    const known = copied.get(index as number);
    if (known !== undefined) return known;
    const source = json.accessors?.[index as number];
    const data = replacedAccessors.get(index as number) ?? accessorBytes(json, bin, index, what);
    const accessor: Json = {
      bufferView: addView(data, target),
      componentType: source.componentType,
      count: source.count,
      type: source.type,
    };
    // Rewritten coordinates no longer have the recipe's bounds.
    const keys = replacedAccessors.has(index as number) ? ["normalized"] : ["normalized", "min", "max"];
    for (const key of keys) if (source[key] !== undefined) accessor[key] = source[key];
    out.accessors.push(accessor);
    copied.set(index as number, out.accessors.length - 1);
    return out.accessors.length - 1;
  };
  const constantAccessor = (data: Uint8Array | Float32Array, normalized: boolean): number => {
    out.accessors.push({
      bufferView: addView(new Uint8Array(data.buffer, data.byteOffset, data.byteLength), 34962),
      componentType: data instanceof Float32Array ? 5126 : 5121,
      count: data.length / 4,
      type: "VEC4",
      ...(normalized ? { normalized: true } : {}),
    });
    return out.accessors.length - 1;
  };
  const receipt: CompactFoliageExportReceipt = {
    version: COMPACT_FOLIAGE_EXPORT_VERSION,
    input_sha256: sha256(recipeGlb),
    output_sha256: "",
    output_bytes: 0,
    uncompressed_bytes: 0,
    source_sampling: options.sourceSampling,
    extensions_required: [],
    nodes: [],
    materials: [],
    images: [],
    dropped_attributes: [],
    added_attributes: [],
    expanded_triangles: 0,
    decoded_buffer_views_exact: true,
  };

  if (droppedUnreferenced) receipt.dropped_unreferenced = droppedUnreferenced;
  // Images and textures keep their recipe indices so the leaf contract's atlas
  // index and every material slot stay valid.
  const sourceTexture = sourceMaterial === undefined ? undefined : baseTexture(sourceMaterial),
    leafTexture = baseTexture(leafMaterial);
  const imageRole = new Map<number, string>();
  const role = (texture: number, value: string) => {
    const image = json.textures[texture].source;
    if (json.textures[texture].extensions || image === undefined || !json.images?.[image])
      fail(`texture ${texture} has no plain image source`);
    const prior = imageRole.get(image);
    if (prior && prior !== value) fail(`image ${image} is shared between ${prior} and ${value}`);
    imageRole.set(image, value);
  };
  role(atlasTexture, "generated-atlas");
  if (sourceTexture !== undefined) role(sourceTexture, "source-patches");
  else receipt.source_patches = "none";
  role(leafTexture, "leaf-coverage");
  for (const [index, value] of region.entries()) if (value === "wood-protected") role(baseTexture(index), "protected-wood");
  for (const [index, value] of region.entries())
    if (value === "wood-native-projection") role(baseTexture(index), "wood-native-projection");
  const replacedAccessors = new Map<number, Uint8Array>();
  const repackedImages = new Set<number>();
  for (const [index, image] of (json.images as Json[]).entries()) {
    const what = `image ${index}`;
    const use = imageRole.get(index);
    if (!use) fail(`${what} is not referenced by any region`);
    if (image.uri !== undefined || !json.bufferViews?.[image.bufferView]) fail(`${what} is not embedded`);
    const view = json.bufferViews[image.bufferView];
    const bytes = bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength);
    let decoded = await decodeImage(bytes, what);
    const rgb = rgbHash(decoded);
    const alphas = new Set<number>();
    for (let i = 3; i < decoded.rgba.length; i += 4) alphas.add(decoded.rgba[i]!);
    let alpha: string;
    if (use === "generated-atlas") {
      // The whole generated atlas is inferred. Opaque ownership alpha is zero
      // for inferred texels; leaves read only RGB and wood stays opaque.
      if (alphas.size !== 1 || !alphas.has(255)) fail(`${what}: generated atlas alpha already carries data`);
      for (let i = 3; i < decoded.rgba.length; i += 4) decoded.rgba[i] = 0;
      if (rgbHash(decoded) !== rgb) fail(`${what}: ownership alpha changed atlas RGB`);
      alpha = "0 everywhere (inferred ownership)";
    } else if (use === "protected-wood") {
      alpha = `unchanged, ${alphas.size} distinct value(s)`;
      const repack = options.woodTextures?.repack;
      if (repack) {
        const faces: Parameters<typeof repackProtectedWood>[2] = [];
        const foreign = new Map<number, Set<number>>();
        for (const mesh of json.meshes as Json[])
          for (const primitive of mesh.primitives as Json[]) {
            const uvAccessor = primitive.attributes.TEXCOORD_0 as number;
            if (primitive.indices === undefined || uvAccessor === undefined) fail("wood repack needs indexed, textured primitives");
            const accessor = json.accessors[primitive.indices];
            const raw = accessorBytes(json, bin, primitive.indices, "wood indices");
            const indices =
              accessor.componentType === 5125
                ? new Uint32Array(Uint8Array.from(raw).buffer)
                : accessor.componentType === 5123
                  ? Uint32Array.from(new Uint16Array(Uint8Array.from(raw).buffer))
                  : fail("wood indices must be 16 or 32 bit");
            const own =
              region[primitive.material] === "wood-protected" &&
              json.textures[baseTexture(primitive.material)].source === index;
            if (own) faces.push({ uvAccessor, uv: floats(json, bin, uvAccessor, 2, "wood TEXCOORD_0"), indices });
            else {
              const set = foreign.get(uvAccessor) ?? new Set<number>();
              for (const i of indices) set.add(i);
              foreign.set(uvAccessor, set);
            }
          }
        const result = repackProtectedWood(index, decoded, faces, foreign, repack);
        if (!result) (receipt.wood_repack_kept ??= []).push({ image: index, size: [decoded.width, decoded.height], reason: "islands with their margins do not pack smaller than the image" });
        else {
          for (const [accessor, data] of result.accessors) {
            if (replacedAccessors.has(accessor)) fail("a wood UV accessor addresses two protected images");
            replacedAccessors.set(accessor, data);
          }
          decoded = result.image;
          repackedImages.add(index);
          (receipt.wood_repack ??= []).push(result.record);
          alpha = "original inside the kept islands, 0 in unreferenced padding";
        }
      }
    } else if (use === "wood-native-projection") {
      // One texel per native pixel: alpha 255 where a protected wood face is the native first
      // hit, 0 for colour that is only ever seen off-camera.
      if ([...alphas].some((value) => value !== 0 && value !== 255)) fail(`${what}: native projection ownership is not binary`);
      alpha = "unchanged binary ownership (255 observed at the native camera, 0 inferred)";
    } else {
      // Physical coverage is a binary cutout; a soft edge would move with filtering.
      if ([...alphas].some((value) => value !== 0 && value !== 255)) fail(`${what}: physical coverage is not binary`);
      alpha = "unchanged binary physical coverage";
    }
    const webp = await encodeWebp(decoded, what);
    out.images.push({
      mimeType: "image/webp",
      bufferView: addView(webp),
      ...(image.name ? { name: image.name } : {}),
    });
    receipt.images.push({
      index,
      role: use,
      width: decoded.width,
      height: decoded.height,
      rgb_sha256: rgb,
      alpha,
      input_bytes: bytes.length,
      webp_bytes: webp.length,
    });
  }
  const samplerFor = (texture: number): Json => {
    const sampler = json.samplers?.[json.textures[texture].sampler];
    if (!sampler) fail(`texture ${texture} has no explicit sampler`);
    return sampler;
  };
  for (const [index, texture] of (json.textures as Json[]).entries()) {
    let sampler = { ...samplerFor(index) };
    if (index === atlasTexture) {
      if (sampler.magFilter !== LINEAR || sampler.minFilter !== LINEAR || sampler.wrapS !== CLAMP || sampler.wrapT !== CLAMP)
        fail("generated atlas must be clamped, linear and unmipmapped");
    } else if (index === sourceTexture) {
      if (sampler.wrapS !== CLAMP || sampler.wrapT !== CLAMP) fail("source patch texture must clamp");
      // Original pixels: alpha readers and raw viewers sample the base level.
      sampler = { magFilter: NEAREST, minFilter: NEAREST, wrapS: CLAMP, wrapT: CLAMP };
    } else if (index === leafTexture) {
      if (sampler.magFilter !== LINEAR || sampler.minFilter !== LINEAR_MIPMAP_LINEAR || sampler.wrapS !== CLAMP || sampler.wrapT !== CLAMP)
        fail("leaf coverage map must be clamped with trilinear filtering");
    }
    if (imageRole.get(texture.source) === "wood-native-projection") {
      if (sampler.wrapS !== CLAMP || sampler.wrapT !== CLAMP) fail("native-projection wood texture must clamp");
      // A texel is a native pixel; any filtering would mix neighbouring pixels.
      sampler = { magFilter: NEAREST, minFilter: NEAREST, wrapS: CLAMP, wrapT: CLAMP };
    }
    // Repacked islands sit beside unrelated ones; no UV leaves [0, 1], so clamp.
    if (repackedImages.has(texture.source)) sampler = { ...sampler, wrapS: CLAMP, wrapT: CLAMP };
    out.samplers.push(sampler);
    out.textures.push({
      sampler: index,
      extensions: { EXT_texture_webp: { source: texture.source } },
      ...(texture.name ? { name: texture.name } : {}),
    });
  }

  // --- materials -----------------------------------------------------------
  const cleaned = (extras: Json) =>
    Object.fromEntries(Object.entries(extras).filter(([key]) => !PRIVATE_MATERIAL_EXTRAS.includes(key)));
  const surface = (index: number) => {
    const pbr = materials[index]!.pbrMetallicRoughness;
    return {
      baseColorTexture: { index: pbr.baseColorTexture.index, texCoord: 0 },
      metallicFactor: pbr.metallicFactor ?? 1,
      roughnessFactor: pbr.roughnessFactor ?? 1,
    };
  };
  /** Hidden wood follows the painting of the visible wood on the same mesh; a mesh with only
   * hidden faces takes the asset's single wood painting, or the stated one. */
  const paintingOf = (index: number, required: boolean): string | undefined => {
    const painting = materials[index]!.extras?.reprojection_source_sha256;
    if (painting === undefined && !required) return undefined;
    if (!/^[a-f0-9]{64}$/.test(painting ?? "")) fail("protected wood does not pin its source painting");
    return painting as string;
  };
  const visibleWood = (index: number) => region[index] === "wood-protected" || region[index] === "wood-native-projection";
  const assetPaintings = new Set<string>();
  for (const index of materials.keys()) {
    if (!visibleWood(index)) continue;
    const painting = paintingOf(index, region[index] === "wood-protected");
    if (painting) assetPaintings.add(painting);
  }
  if (options.sourcePaintingSha256 !== undefined && !/^[a-f0-9]{64}$/.test(options.sourcePaintingSha256)) fail("invalid sourcePaintingSha256 option");
  // A native projection replaces the bark paintings; its own recipe image is then the pin.
  const projectionPins = new Set<string>();
  for (const index of materials.keys()) {
    if (region[index] !== "wood-native-projection") continue;
    const image = json.images[json.textures[baseTexture(index)].source];
    const view = json.bufferViews?.[image?.bufferView];
    if (!view) fail(`native-projection wood material ${index} has no embedded image`);
    const pin = sha256(bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength));
    const stated = materials[index]!.extras?.heavy_wood_projection_texture_sha256;
    if (stated !== undefined && stated !== pin) fail(`native-projection wood material ${index} states another texture hash than it embeds`);
    projectionPins.add(pin);
  }
  const hiddenWood = new Map<number, { name: string; painting: string }>();
  for (const node of nodes) {
    if (node.mesh === undefined) continue;
    const used = (json.meshes[node.mesh].primitives as Json[]).map((primitive) => primitive.material as number);
    const hidden = used.filter((index) => region[index] === "wood-editable"),
      shown = used.filter(visibleWood);
    if (!hidden.length) continue;
    if (hidden.length !== 1 || shown.length > 1) fail("a wood mesh takes at most one visible and one hidden material");
    let painting = shown.length ? paintingOf(shown[0]!, region[shown[0]!] === "wood-protected") : undefined;
    if (!painting) {
      if (options.sourcePaintingSha256) painting = options.sourcePaintingSha256;
      else if (assetPaintings.size === 1) painting = [...assetPaintings][0]!;
      else if (!assetPaintings.size && projectionPins.size === 1) painting = [...projectionPins][0]!;
      else fail("hidden wood has no visible wood to take its source painting from; state sourcePaintingSha256");
    }
    if (hiddenWood.has(hidden[0]!)) fail("hidden wood material is shared between meshes");
    hiddenWood.set(hidden[0]!, { name: (node.extras?.name ?? node.name) as string, painting });
  }
  for (const [index, material] of materials.entries()) {
    const value = region[index]!;
    let result: Json;
    if (value === "wood-protected") {
      result = { ...material, extras: cleaned(material.extras) };
    } else if (value === "wood-native-projection") {
      const painting = paintingOf(index, false);
      const contractExtras: Json = {
        export_rgb_sampling: "nearest-required",
        source_ownership_fill: "synthesized",
        source_ownership_alpha: OWNERSHIP_ALPHA,
        projection_preserve: true,
        wood_texture_projection: "native-camera",
        ...(painting ? { reprojection_source_sha256: painting } : {}),
      };
      const recipeExtras = cleaned(material.extras);
      for (const [key, expected] of Object.entries(contractExtras))
        if (recipeExtras[key] !== undefined && recipeExtras[key] !== expected) fail(`native-projection wood material ${index} contradicts ${key}`);
      result = {
        ...(material.name ? { name: material.name } : {}),
        pbrMetallicRoughness: surface(index),
        doubleSided: material.doubleSided === true,
        extensions: { KHR_materials_unlit: {} },
        extras: { ...recipeExtras, ...contractExtras },
      };
    } else if (value === "wood-editable") {
      const wood = hiddenWood.get(index);
      if (!wood) fail(`hidden wood material ${index} is not drawn`);
      result = {
        name: `${wood.name} / ${options.materialNames.hiddenWoodSuffix}`,
        pbrMetallicRoughness: surface(index),
        doubleSided: material.doubleSided === true,
        extensions: { KHR_materials_unlit: {} },
        extras: mergeExtras(
          {
            source_ownership_bake: true,
            source_ownership_fill: "synthesized",
            source_ownership_alpha: OWNERSHIP_ALPHA,
            export_rgb_sampling: "linear-no-mipmap-required",
            projection_preserve: true,
            reprojection_source_sha256: wood.painting,
          },
          options.provenance.generated,
          "hidden wood",
        ),
      };
    } else if (value === "foliage-editable") {
      result = {
        name: options.materialNames.leaves,
        pbrMetallicRoughness: surface(index),
        alphaMode: "MASK",
        alphaCutoff: 0.5,
        doubleSided: true,
        extensions: { KHR_materials_unlit: {}, [COMPACT_FOLIAGE_EXTENSION]: contract },
        extras: mergeExtras(
          { ...FOLIAGE_EXTRAS, source_ownership_backface: "inferred", foliage_observed: false },
          options.provenance.generated,
          "leaf",
        ),
      };
    } else if (value === "foliage-backfill") {
      result = {
        name: options.viewFade!.materialName,
        pbrMetallicRoughness: surface(index),
        alphaMode: "MASK",
        alphaCutoff: 0.5,
        doubleSided: true,
        extensions: { KHR_materials_unlit: {}, [COMPACT_FOLIAGE_EXTENSION]: { ...contract, viewFade: { ...fade!, role: "back-fill" } } },
        extras: mergeExtras(
          { ...FOLIAGE_EXTRAS, source_ownership_backface: "inferred", foliage_observed: false, compact_foliage_view_fade: "back-fill" },
          options.provenance.generated,
          "back-fill",
        ),
      };
    } else {
      result = {
        name: options.materialNames.sourcePatches,
        pbrMetallicRoughness: surface(index),
        alphaMode: "MASK",
        alphaCutoff: 0.5,
        doubleSided: true,
        extensions: {
          KHR_materials_unlit: {},
          // Appended last, so a consumer that removes them restores the plain material exactly.
          ...(fade ? { [COMPACT_FOLIAGE_EXTENSION]: { version: 1, kind: "observed-shell", ownership: "observed", viewFade: { ...fade, role: "shell" } } } : {}),
        },
        extras: mergeExtras(
          {
            ...FOLIAGE_EXTRAS,
            foliage_observed: true,
            ...(options.sourceSampling === "nearest-required" ? { export_rgb_sampling: "nearest-required" } : {}),
            ...(fade ? { compact_foliage_view_fade: "shell" } : {}),
          },
          options.provenance.sourcePatches,
          "source patch",
        ),
      };
    }
    out.materials.push(result);
    receipt.materials.push({ index, name: result.name ?? "", region: value });
  }

  // --- meshes --------------------------------------------------------------
  const triangles = (primitive: Json) =>
    json.accessors[primitive.indices ?? primitive.attributes.POSITION].count / 3;
  const copyPrimitive = (primitive: Json, what: string, drop: string[] = []): Json => {
    const attributes: Json = {};
    for (const [name, accessor] of Object.entries(primitive.attributes as Json)) {
      if (drop.includes(name)) continue;
      attributes[name] = copyAccessor(accessor, `${what} ${name}`, 34962);
    }
    if (primitive.indices === undefined) fail(`${what} is not indexed`);
    return {
      mode: 4,
      attributes,
      indices: copyAccessor(primitive.indices, `${what} indices`, 34963),
      material: primitive.material,
    };
  };
  const addMesh = (primitives: Json[], name: string): number => {
    out.meshes.push({ name, primitives });
    return out.meshes.length - 1;
  };

  const partChildren = new Map<string, Json[]>(options.parts.map((part) => [part.node, []]));
  for (const part of options.parts)
    for (const name of part.wood) {
      const node = nodes[woodNodes.get(name)!]!;
      const primitives = (json.meshes[node.mesh].primitives as Json[]).map((primitive, p) => {
        const what = `wood ${name} primitive ${p}`;
        if (primitive.attributes.COLOR_0 !== undefined) {
          // A coloured COLOR_0 would tint the unlit wood in every viewer.
          const accessor = json.accessors[primitive.attributes.COLOR_0];
          const bytes = accessorBytes(json, bin, primitive.attributes.COLOR_0, `${what} COLOR_0`);
          const white =
            accessor.componentType === 5126
              ? new Float32Array(Uint8Array.from(bytes).buffer).every((v) => v === 1)
              : accessor.normalized === true && bytes.every((v) => v === 255);
          if (!white) fail(`${what} has a non-white COLOR_0`);
        }
        if (region[primitive.material] === "wood-native-projection") {
          // Coordinates are native pixels over the frame size; nothing may wrap.
          const uv = floats(json, bin, primitive.attributes.TEXCOORD_0, 2, `${what} TEXCOORD_0`);
          if (uv.some((value) => !(value >= 0 && value <= 1))) fail(`${what} projects outside the native frame`);
        }
        return copyPrimitive(primitive, what);
      });
      const count = (json.meshes[node.mesh].primitives as Json[]).reduce((n, p) => n + triangles(p), 0);
      partChildren.get(part.node)!.push({ name, mesh: addMesh(primitives, name) });
      receipt.nodes.push({ name, part: part.node, region: "wood", triangles: count });
      receipt.expanded_triangles += count;
    }

  // Source patches: observed on both sides of the same physical patch.
  if (sourceNode !== undefined) {
    const primitive = json.meshes[nodes[sourceNode]!.mesh].primitives[0] as Json;
    if (primitive.attributes.COLOR_0 !== undefined) fail("source patches already carry COLOR_0");
    const vertices = json.accessors[primitive.attributes.POSITION].count as number;
    const result = copyPrimitive(primitive, "source patches");
    result.attributes.COLOR_0 = constantAccessor(new Uint8Array(vertices * 4).fill(255), true);
    receipt.added_attributes.push({ region: "source-patch-protected", attribute: "COLOR_0", count: vertices, value: [1, 1, 1, 1] });
    partChildren.get(options.foliagePart)!.push({
      name: options.nodeNames.sourcePatches,
      mesh: addMesh([result], options.nodeNames.sourcePatches),
      matrix: Y_UP_BELOW_MAP,
    });
    receipt.nodes.push({ name: options.nodeNames.sourcePatches, part: options.foliagePart, region: "source-patch-protected", triangles: triangles(primitive) });
    receipt.expanded_triangles += triangles(primitive);
  }

  // Inferred leaves (and opt-in back-fill): the instanced contract geometry.
  const instancedLeaves = (index: number, what: "leaf" | "back-fill", name: string, regionName: CompactFoliageRegion, ownershipFor?: { position: unknown; accessor: number }) => {
    const node = nodes[index]!;
    const primitive = json.meshes[node.mesh].primitives[0] as Json;
    const allowed = ["POSITION", "NORMAL", "TEXCOORD_0", COMPACT_FOLIAGE_PLANE_ATTRIBUTE];
    for (const name of Object.keys(primitive.attributes)) {
      if (allowed.includes(name)) continue;
      if (!options.dropAttributes.leaves.includes(name)) fail(`${what} primitive has unexpected attribute ${name}`);
      receipt.dropped_attributes.push({ region: regionName, attribute: name, count: json.accessors[primitive.attributes[name]].count });
    }
    for (const name of options.dropAttributes.leaves)
      if (primitive.attributes[name] === undefined) fail(`${what} attribute ${name} to drop is absent`);
    const vertices = json.accessors[primitive.attributes.POSITION].count as number;
    const plane = floats(json, bin, primitive.attributes[COMPACT_FOLIAGE_PLANE_ATTRIBUTE], 1, `${what} plane`);
    const uv = floats(json, bin, primitive.attributes.TEXCOORD_0, 2, `${what} TEXCOORD_0`);
    if (plane.length !== vertices || uv.length !== vertices * 2) fail(`${what} vertex attributes have mismatched counts`);
    if (plane.some((value) => !Number.isInteger(value) || value < 0 || value >= COMPACT_FOLIAGE_PLANES))
      fail(`invalid ${what} plane number`);
    if (uv.some((value) => value < 0 || value > 1)) fail(`${what} base UV lies outside the unit card`);
    const instancing = node.extensions[GPU_INSTANCING_EXTENSION].attributes as Json;
    const expected = ["TRANSLATION", "ROTATION", "SCALE", ...COMPACT_FOLIAGE_CHART_ATTRIBUTES];
    if (Object.keys(instancing).sort().join() !== [...expected].sort().join())
      fail(`${what} instance attributes differ from the contract`);
    const instances = json.accessors[instancing.TRANSLATION].count as number;
    floats(json, bin, instancing.TRANSLATION, 3, `${what} instance TRANSLATION`);
    floats(json, bin, instancing.SCALE, 3, `${what} instance SCALE`);
    floats(json, bin, instancing.ROTATION, 4, `${what} instance ROTATION`);
    for (const name of COMPACT_FOLIAGE_CHART_ATTRIBUTES) {
      const chart = floats(json, bin, instancing[name], 4, `${what} instance ${name}`);
      if (chart.length !== instances * 4) fail(`${what} instance ${name} count differs from its transforms`);
      for (let i = 0; i < chart.length; i += 4)
        assertCompactFoliageChart(chart[i]!, chart[i + 1]!, chart[i + 2]!, chart[i + 3]!);
    }
    for (const name of ["ROTATION", "SCALE"])
      if (json.accessors[instancing[name]].count !== instances) fail(`${what} instance ${name} count differs`);
    const result = copyPrimitive(primitive, what, options.dropAttributes.leaves);
    // Whole-primitive provenance: inferred, never a tint. Shared base cards share it too.
    if (ownershipFor && ownershipFor.position === primitive.attributes.POSITION) result.attributes.COLOR_0 = ownershipFor.accessor;
    else {
      const ownership = new Float32Array(vertices * 4);
      for (let i = 3; i < ownership.length; i += 4) ownership[i] = 1;
      result.attributes.COLOR_0 = constantAccessor(ownership, false);
      receipt.added_attributes.push({ region: regionName, attribute: "COLOR_0", count: vertices, value: [0, 0, 0, 1] });
    }
    partChildren.get(options.foliagePart)!.push({
      name,
      mesh: addMesh([result], name),
      matrix: Y_UP_BELOW_MAP,
      extensions: {
        [GPU_INSTANCING_EXTENSION]: {
          attributes: Object.fromEntries(expected.map((name) => [name, copyAccessor(instancing[name], `${what} instance ${name}`)])),
        },
      },
    });
    receipt.nodes.push({ name, part: options.foliagePart, region: regionName, triangles: triangles(primitive), instances });
    receipt.expanded_triangles += triangles(primitive) * instances;
    return { position: primitive.attributes.POSITION as unknown, accessor: result.attributes.COLOR_0 as number, instances };
  };
  const leafOwnership = instancedLeaves(leafNode, "leaf", options.nodeNames.leaves, "foliage-editable");
  if (backFillNode !== undefined) {
    // Appended after everything else, so removing it leaves every other index in place.
    const { instances } = instancedLeaves(backFillNode, "back-fill", options.viewFade!.nodeName, "foliage-backfill", leafOwnership);
    const { version, nativeDirection, band, dither } = fade!;
    receipt.view_fade = { fade: { version, nativeDirection, band, dither }, back_fill_instances: instances, back_fill_material: backFillMaterial! };
  }

  // --- node hierarchy: map -> group -> parts -> meshes ---------------------
  out.nodes.push({ name: "map", rotation: MAP_ROTATION, children: [1] });
  out.nodes.push({ name: options.groupName, extras: { asset_group: options.assetId }, children: [] });
  for (const part of options.parts) {
    const children = partChildren.get(part.node)!;
    if (!children.length) fail(`part ${part.node} has no mesh`);
    const index = out.nodes.length;
    out.nodes[1].children.push(index);
    out.nodes.push({ name: part.node, extras: { ...part.extras }, children: [] });
    for (const child of children) {
      out.nodes[index].children.push(out.nodes.length);
      out.nodes.push(child);
    }
  }

  out.extensionsUsed = ["KHR_materials_unlit", COMPACT_FOLIAGE_EXTENSION, GPU_INSTANCING_EXTENSION, "EXT_texture_webp"];
  out.extensionsRequired = [COMPACT_FOLIAGE_EXTENSION, GPU_INSTANCING_EXTENSION, "EXT_texture_webp"];

  // --- binary layout, lossless geometry compression ------------------------
  let length = 0;
  const pieces: Uint8Array[] = [];
  for (const [index, data] of payloads.entries()) {
    out.bufferViews[index].byteOffset = length;
    pieces.push(data, new Uint8Array((4 - (data.length % 4)) % 4));
    length += Math.ceil(data.length / 4) * 4;
  }
  const body = Buffer.concat(pieces);
  out.buffers = [{ byteLength: body.length }];
  const text = Buffer.from(JSON.stringify(out));
  const paddedText = Buffer.alloc(Math.ceil(text.length / 4) * 4, 32);
  text.copy(paddedText);
  const header = Buffer.alloc(20),
    binHeader = Buffer.alloc(8);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + paddedText.length + body.length, 8);
  header.writeUInt32LE(paddedText.length, 12);
  header.writeUInt32LE(0x4e4f534a, 16);
  binHeader.writeUInt32LE(body.length, 0);
  binHeader.writeUInt32LE(0x004e4942, 4);
  const plain = Buffer.concat([header, paddedText, binHeader, body]);
  const glb = await compressGlb(plain);
  const before = parseGlb(plain),
    after = parseGlb(await decodeGlb(glb));
  if (before.json.bufferViews!.length !== after.json.bufferViews!.length) fail("compression changed the buffer views");
  for (const [index, a] of before.json.bufferViews!.entries()) {
    const b = after.json.bufferViews![index]!;
    const x = before.bin.subarray(a.byteOffset ?? 0, (a.byteOffset ?? 0) + a.byteLength),
      y = after.bin.subarray(b.byteOffset ?? 0, (b.byteOffset ?? 0) + b.byteLength);
    if (!Buffer.from(x).equals(Buffer.from(y))) fail(`compression changed buffer view ${index}`);
  }
  receipt.uncompressed_bytes = plain.length;
  receipt.output_bytes = glb.length;
  receipt.output_sha256 = sha256(glb);
  receipt.extensions_required = (parseGlb(glb).json.extensionsRequired ?? []) as string[];
  return { glb, receipt };
}

/** Offline expansion of a compact-foliage GLB (`EXT_mesh_gpu_instancing` +
 * `RLE_compact_foliage` v1) into conventional glTF the map compiler reads.
 *
 * The compact delivery draws every leaf cluster as one instanced crossed-card
 * mesh whose shader (a) cuts each card with `base-map alpha x radial oval`,
 * (b) colours the front and back of each card from two independent per-instance
 * atlas rectangles. None of that exists for a consumer that walks ordinary
 * primitives, so this adapter resolves it explicitly:
 *
 * - every instance becomes real triangles in the instanced node's local space
 *   (the node, its name, extras, parents and transform are kept);
 * - each card is emitted as a paired one-sided front and back primitive. The
 *   back primitive has reversed winding and its own atlas rectangle, which is
 *   what `gl_FrontFacing ? front : back` selects on a double-sided material;
 * - the physical cutout is baked into a nearest-sampled MASK alpha texture
 *   addressed by the unchanged base-card TEXCOORD_0 (base colour slot, so
 *   existing alpha readers see it);
 * - atlas colour is addressed by TEXCOORD_1 through the emissive slot, because
 *   core glTF has no second base-colour coordinate set;
 * - COLOR_0 = (0,0,0,1) and the foliage material extras declare inferred
 *   ownership and physical-coverage opacity.
 *
 * Everything that is not a compact leaf keeps its accessor bytes and JSON.
 * Unknown contract versions, extensions, attributes or layouts throw.
 *
 * TODO: the expanded leaf material is not the editor's unlit base-colour
 * foliage material (colour lives in the emissive slot). It is a compiler/offline
 * master only; an editor-renderable expanded master needs a per-card colour
 * bake, which nothing requires yet.
 * TODO: baked coverage follows the base mip level. A GPU that minifies cards
 * samples lower mips of the base map, which no static texture reproduces. */
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import sharp from "sharp";
import { decodeGlb, parseGlb } from "./meshopt-glb.ts";
import {
  COMPACT_FOLIAGE_CHART_ATTRIBUTES,
  COMPACT_FOLIAGE_EXTENSION,
  COMPACT_FOLIAGE_PLANE_ATTRIBUTE,
  COMPACT_FOLIAGE_PLANES,
  GPU_INSTANCING_EXTENSION,
  assertCompactFoliageChart,
  compactFoliageChartAttribute,
  compactFoliageCutoutAlpha,
  parseCompactFoliageContract,
  parseCompactFoliageMaterialContract,
  sameCompactFoliageViewFade,
  type CompactFoliageContract,
  type CompactFoliageViewFade,
} from "../../shared/src/compact-foliage-contract.ts";

export const COMPACT_FOLIAGE_EXPANSION_VERSION = 1;
/** Baked texels per base-map texel edge. See `measureCompactFoliageCutout`. */
export const DEFAULT_CUTOUT_SCALE = 4;

// glTF JSON is validated field by field below; a nominal type adds nothing.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>;

const NEAREST = 9728,
  LINEAR = 9729,
  CLAMP = 33071;
/** Extensions whose accessor/texture references this adapter understands. */
const KNOWN_EXTENSIONS = new Set([
  "KHR_materials_unlit",
  "EXT_texture_webp",
  COMPACT_FOLIAGE_EXTENSION,
  GPU_INSTANCING_EXTENSION,
]);
/** Authoring-only instance data the exporter leaves on the base primitive. The
 * contract shader never reads it. TODO: stop exporting it. */
const IGNORED_PRIMITIVE_ATTRIBUTES = new Set(["_SAFEFILL"]);

export type AlphaImage = { width: number; height: number; alpha: Uint8Array };
export type CutoutFilter = "nearest" | "linear";

export type CompactFoliageExpansionReport = {
  version: number;
  cutoutScale: number;
  nodes: {
    node: number;
    name: string | null;
    material: number;
    instances: number;
    baseTriangles: number;
    /** Instances x base triangles: what the double-sided compact draw submits. */
    resolvedTriangles: number;
    /** Paired one-sided output: twice the resolved count. */
    outputTriangles: number;
  }[];
  cutouts: {
    material: number;
    sourceTexture: number;
    filter: CutoutFilter;
    width: number;
    height: number;
    coveredTexels: number;
  }[];
  ignoredAttributes: string[];
  passthroughTriangles: number;
  /** Pass-through plus resolved triangles, counting double-sided cards once. */
  renderEquivalentTriangles: number;
  /** Triangles actually stored in the expanded file. */
  outputTriangles: number;
  bytes: number;
  /** Present only for an input with a view-dependent hand-over: the expansion is the native
   * static phase, so the shell stays as plain observed patches and back-fill is dropped. */
  viewFade?: {
    shellMaterials: number[];
    droppedBackFill: { name: string | null; material: number; instances: number }[];
  };
};

function fail(message: string): never {
  throw new Error(`Compact foliage expansion: ${message}`);
}

function exactKeys(value: unknown, allowed: readonly string[], what: string): Json {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail(`${what} is not an object`);
  for (const key of Object.keys(value))
    if (!allowed.includes(key)) fail(`${what} has unsupported field ${key}`);
  return value as Json;
}

const COMPONENTS: Record<
  number,
  { bytes: number; read: (view: DataView, offset: number) => number; max?: number }
> = {
  5120: { bytes: 1, read: (v, o) => v.getInt8(o), max: 127 },
  5121: { bytes: 1, read: (v, o) => v.getUint8(o), max: 255 },
  5122: { bytes: 2, read: (v, o) => v.getInt16(o, true), max: 32767 },
  5123: { bytes: 2, read: (v, o) => v.getUint16(o, true), max: 65535 },
  5125: { bytes: 4, read: (v, o) => v.getUint32(o, true) },
  5126: { bytes: 4, read: (v, o) => v.getFloat32(o, true) },
};
const TYPE_SIZES: Record<string, number> = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };

type Values = { data: Float64Array; size: number; count: number; float: boolean };

function readAccessor(json: Json, bin: Uint8Array, index: unknown, what: string): Values {
  const accessor = Number.isSafeInteger(index) ? json.accessors?.[index as number] : undefined;
  if (!accessor) fail(`${what} references a missing accessor`);
  if (accessor.sparse) fail(`${what} uses an unsupported sparse accessor`);
  const component = COMPONENTS[accessor.componentType];
  const size = TYPE_SIZES[accessor.type];
  const view = json.bufferViews?.[accessor.bufferView];
  if (!component || !size || !view || view.buffer !== 0 || view.extensions)
    fail(`${what} has an unsupported accessor layout`);
  const count = accessor.count;
  if (!Number.isSafeInteger(count) || count < 1) fail(`${what} has an invalid accessor count`);
  const stride = view.byteStride ?? component.bytes * size;
  const start = (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0);
  const end = start + stride * (count - 1) + component.bytes * size;
  if (
    stride < component.bytes * size ||
    end > (view.byteOffset ?? 0) + view.byteLength ||
    end > bin.length
  )
    fail(`${what} accessor lies outside its buffer`);
  const bytes = new DataView(bin.buffer, bin.byteOffset, bin.byteLength);
  const data = new Float64Array(count * size);
  const normalized = accessor.normalized === true;
  if (normalized && !component.max) fail(`${what} has an invalid normalized accessor`);
  for (let i = 0; i < count; i++)
    for (let c = 0; c < size; c++) {
      const value = component.read(bytes, start + i * stride + c * component.bytes);
      if (!Number.isFinite(value)) fail(`${what} holds a non-finite value`);
      data[i * size + c] = normalized ? Math.max(value / component.max!, -1) : value;
    }
  return { data, size, count, float: accessor.componentType === 5126 };
}

function floatAttribute(
  json: Json,
  bin: Uint8Array,
  index: unknown,
  size: number,
  what: string,
): Values {
  const values = readAccessor(json, bin, index, what);
  if (!values.float || values.size !== size) fail(`${what} must be float${size}`);
  return values;
}

/** Base-map alpha in 0..1 at a card coordinate, clamp-to-edge. */
export function compactFoliageMapAlpha(
  map: AlphaImage,
  filter: CutoutFilter,
  u: number,
  v: number,
): number {
  const texel = (x: number, y: number) =>
    map.alpha[
      Math.max(0, Math.min(map.height - 1, y)) * map.width + Math.max(0, Math.min(map.width - 1, x))
    ]! / 255;
  if (filter === "nearest") return texel(Math.floor(u * map.width), Math.floor(v * map.height));
  const x = u * map.width - 0.5,
    y = v * map.height - 0.5;
  const x0 = Math.floor(x),
    y0 = Math.floor(y),
    fx = x - x0,
    fy = y - y0;
  return (
    (texel(x0, y0) * (1 - fx) + texel(x0 + 1, y0) * fx) * (1 - fy) +
    (texel(x0, y0 + 1) * (1 - fx) + texel(x0 + 1, y0 + 1) * fx) * fy
  );
}

/** The contract shader keeps a fragment when `map alpha x oval >= threshold`. */
export function compactFoliageCovered(
  map: AlphaImage,
  filter: CutoutFilter,
  cutout: CompactFoliageContract["cutout"],
  u: number,
  v: number,
): boolean {
  return (
    compactFoliageMapAlpha(map, filter, u, v) * compactFoliageCutoutAlpha(cutout, u, v) >=
    cutout.threshold
  );
}

/** Binary physical coverage, `scale` texels per base-map texel edge. */
export function bakeCompactFoliageCutout(
  map: AlphaImage,
  filter: CutoutFilter,
  cutout: CompactFoliageContract["cutout"],
  scale: number,
): AlphaImage {
  if (!Number.isSafeInteger(scale) || scale < 1 || scale > 16)
    fail("cutout scale must be an integer from 1 to 16");
  if (map.alpha.length !== map.width * map.height) fail("base-map alpha has the wrong size");
  const width = map.width * scale,
    height = map.height * scale;
  if (width > 8192 || height > 8192) fail("baked cutout would exceed 8192 texels");
  const alpha = new Uint8Array(width * height);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++)
      if (compactFoliageCovered(map, filter, cutout, (x + 0.5) / width, (y + 0.5) / height))
        alpha[y * width + x] = 255;
  return { width, height, alpha };
}

/** Card-area error of a nearest-sampled baked cutout against the continuous
 * contract coverage, estimated on a `resolution` x `resolution` grid over the
 * card. A predicate may substitute another candidate representation. */
export function measureCompactFoliageCutout(
  map: AlphaImage,
  filter: CutoutFilter,
  cutout: CompactFoliageContract["cutout"],
  candidate: AlphaImage | ((u: number, v: number) => boolean),
  resolution: number,
) {
  if (!Number.isSafeInteger(resolution) || resolution < 1) fail("invalid measurement resolution");
  const covered =
    typeof candidate === "function"
      ? candidate
      : (u: number, v: number) =>
          candidate.alpha[
            Math.min(candidate.height - 1, Math.floor(v * candidate.height)) * candidate.width +
              Math.min(candidate.width - 1, Math.floor(u * candidate.width))
          ]! >= 128;
  let reference = 0,
    represented = 0,
    extra = 0,
    missing = 0;
  for (let y = 0; y < resolution; y++)
    for (let x = 0; x < resolution; x++) {
      const u = (x + 0.5) / resolution,
        v = (y + 0.5) / resolution;
      const a = compactFoliageCovered(map, filter, cutout, u, v),
        b = covered(u, v);
      if (a) reference++;
      if (b) represented++;
      if (b && !a) extra++;
      if (a && !b) missing++;
    }
  const total = resolution * resolution;
  return {
    samples: total,
    referenceCoverage: reference / total,
    representedCoverage: represented / total,
    extraCoverage: extra / total,
    missingCoverage: missing / total,
    /** Mismatched area as a fraction of the true covered area. */
    relativeError: reference ? (extra + missing) / reference : fail("empty reference coverage"),
  };
}

function textureImage(json: Json, index: number, what: string): number {
  const texture = json.textures?.[index];
  if (!texture) fail(`${what} references a missing texture`);
  const source = texture.source ?? texture.extensions?.EXT_texture_webp?.source;
  if (!Number.isSafeInteger(source) || !json.images?.[source])
    fail(`${what} texture has no supported image`);
  return source;
}

async function decodeAlpha(json: Json, bin: Uint8Array, image: number): Promise<AlphaImage> {
  const view = json.bufferViews?.[json.images[image].bufferView];
  if (!view || view.buffer !== 0 || view.extensions)
    fail("base-map image must be embedded in the GLB");
  const start = view.byteOffset ?? 0;
  const { data, info } = await sharp(Buffer.from(bin.subarray(start, start + view.byteLength)))
    .toColourspace("srgb")
    .ensureAlpha()
    .raw()
    .toBuffer({ resolveWithObject: true });
  if (info.channels !== 4) fail("base-map image needs RGBA channels");
  const alpha = new Uint8Array(info.width * info.height);
  for (let i = 0; i < alpha.length; i++) alpha[i] = data[i * 4 + 3]!;
  return { width: info.width, height: info.height, alpha };
}

type Expanded = {
  instances: number;
  baseVertices: number;
  baseTriangles: number;
  position: Float32Array;
  uv: Float32Array;
  sideUv: [Float32Array, Float32Array];
  normal: [Float32Array, Float32Array] | null;
  indices: [Uint32Array, Uint32Array];
};

function expandInstances(json: Json, bin: Uint8Array, node: Json, primitive: Json): Expanded {
  const attributes = exactKeys(
    primitive.attributes,
    [
      "POSITION",
      "NORMAL",
      "TEXCOORD_0",
      "COLOR_0",
      COMPACT_FOLIAGE_PLANE_ATTRIBUTE,
      ...IGNORED_PRIMITIVE_ATTRIBUTES,
    ],
    "compact leaf primitive attributes",
  );
  if ((primitive.mode ?? 4) !== 4 || primitive.targets)
    fail("compact leaf primitive must be static triangles");
  const position = floatAttribute(json, bin, attributes.POSITION, 3, "leaf POSITION");
  const uv = floatAttribute(json, bin, attributes.TEXCOORD_0, 2, "leaf TEXCOORD_0");
  const plane = floatAttribute(
    json,
    bin,
    attributes[COMPACT_FOLIAGE_PLANE_ATTRIBUTE],
    1,
    "leaf plane attribute",
  );
  const normal =
    attributes.NORMAL === undefined
      ? null
      : floatAttribute(json, bin, attributes.NORMAL, 3, "leaf NORMAL");
  const vertices = position.count;
  if (uv.count !== vertices || plane.count !== vertices || (normal && normal.count !== vertices))
    fail("leaf vertex attributes have mismatched counts");
  for (const value of plane.data)
    if (!Number.isInteger(value) || value < 0 || value >= COMPACT_FOLIAGE_PLANES)
      fail("invalid leaf plane number");
  // The cutout and chart addressing are only defined on the unit card; wrap
  // modes would otherwise become part of the physical shape.
  for (const value of uv.data)
    if (value < 0 || value > 1) fail("leaf base UV lies outside the unit card");
  if (attributes.COLOR_0 !== undefined) {
    const color = readAccessor(json, bin, attributes.COLOR_0, "leaf COLOR_0");
    if (color.count !== vertices || ![3, 4].includes(color.size))
      fail("invalid leaf ownership attribute");
    for (let i = 0; i < color.count; i++)
      for (let c = 0; c < color.size; c++)
        if (color.data[i * color.size + c] !== (c === 3 ? 1 : 0))
          fail("compact inferred foliage cannot claim observed ownership");
  }
  let baseIndices: number[];
  if (primitive.indices === undefined) baseIndices = Array.from({ length: vertices }, (_, i) => i);
  else {
    const indices = readAccessor(json, bin, primitive.indices, "leaf indices");
    if (indices.size !== 1 || indices.float) fail("invalid leaf indices");
    baseIndices = Array.from(indices.data);
  }
  if (!baseIndices.length || baseIndices.length % 3) fail("leaf has incomplete triangles");
  for (let i = 0; i < baseIndices.length; i += 3) {
    const corners = baseIndices.slice(i, i + 3);
    if (corners.some((index) => !Number.isInteger(index) || index < 0 || index >= vertices))
      fail("leaf index outside its vertices");
    // A triangle spanning planes would interpolate between unrelated charts.
    if (new Set(corners.map((index) => plane.data[index])).size !== 1)
      fail("leaf triangle spans more than one chart plane");
  }

  const instanceAttributes = exactKeys(
    node.extensions[GPU_INSTANCING_EXTENSION]?.attributes,
    ["TRANSLATION", "ROTATION", "SCALE", ...COMPACT_FOLIAGE_CHART_ATTRIBUTES],
    "compact leaf instance attributes",
  );
  const instanced = (name: string, size: number) => {
    if (instanceAttributes[name] === undefined) fail(`missing instance attribute ${name}`);
    return floatAttribute(json, bin, instanceAttributes[name], size, `instance ${name}`);
  };
  // glTF defines omitted TRS instance attributes as identity, but the contract
  // exporter always writes all three; require them rather than assume.
  const translation = instanced("TRANSLATION", 3),
    rotation = instanced("ROTATION", 4),
    scale = instanced("SCALE", 3);
  const instances = translation.count;
  if (rotation.count !== instances || scale.count !== instances)
    fail("instance transforms have mismatched counts");
  const charts = Array.from({ length: COMPACT_FOLIAGE_PLANES }, (_, p) =>
    (["FRONT", "BACK"] as const).map((side) => {
      const chart = instanced(compactFoliageChartAttribute(side, p), 4);
      if (chart.count !== instances) fail("instance chart count does not match its transforms");
      for (let i = 0; i < instances; i++)
        assertCompactFoliageChart(
          chart.data[i * 4]!,
          chart.data[i * 4 + 1]!,
          chart.data[i * 4 + 2]!,
          chart.data[i * 4 + 3]!,
        );
      return chart.data;
    }),
  );
  if (instances * vertices > 0x7fffffff / 16) fail("expanded leaf geometry is too large");

  const total = instances * vertices;
  const out: Expanded = {
    instances,
    baseVertices: vertices,
    baseTriangles: baseIndices.length / 3,
    position: new Float32Array(total * 3),
    uv: new Float32Array(total * 2),
    sideUv: [new Float32Array(total * 2), new Float32Array(total * 2)],
    normal: normal ? [new Float32Array(total * 3), new Float32Array(total * 3)] : null,
    indices: [
      new Uint32Array(instances * baseIndices.length),
      new Uint32Array(instances * baseIndices.length),
    ],
  };
  const rotate = (q: Float64Array, o: number, x: number, y: number, z: number) => {
    const qx = q[o]!,
      qy = q[o + 1]!,
      qz = q[o + 2]!,
      qw = q[o + 3]!;
    // v + 2 * qv x (qv x v + w v)
    const cx = qy * z - qz * y + qw * x,
      cy = qz * x - qx * z + qw * y,
      cz = qx * y - qy * x + qw * z;
    return [
      x + 2 * (qy * cz - qz * cy),
      y + 2 * (qz * cx - qx * cz),
      z + 2 * (qx * cy - qy * cx),
    ] as const;
  };
  for (let i = 0; i < instances; i++) {
    const length = Math.hypot(
      rotation.data[i * 4]!,
      rotation.data[i * 4 + 1]!,
      rotation.data[i * 4 + 2]!,
      rotation.data[i * 4 + 3]!,
    );
    if (Math.abs(length - 1) > 1e-4) fail(`instance ${i} rotation is not a unit quaternion`);
    const sx = scale.data[i * 3]!,
      sy = scale.data[i * 3 + 1]!,
      sz = scale.data[i * 3 + 2]!;
    // A mirrored instance would flip which face is front without the renderer
    // flipping its winding test; the contract does not define that case.
    if (!(sx > 0 && sy > 0 && sz > 0)) fail(`instance ${i} has a non-positive scale`);
    for (let j = 0; j < vertices; j++) {
      const k = i * vertices + j;
      const [x, y, z] = rotate(
        rotation.data,
        i * 4,
        position.data[j * 3]! * sx,
        position.data[j * 3 + 1]! * sy,
        position.data[j * 3 + 2]! * sz,
      );
      out.position[k * 3] = x + translation.data[i * 3]!;
      out.position[k * 3 + 1] = y + translation.data[i * 3 + 1]!;
      out.position[k * 3 + 2] = z + translation.data[i * 3 + 2]!;
      const u = uv.data[j * 2]!,
        v = uv.data[j * 2 + 1]!;
      out.uv[k * 2] = u;
      out.uv[k * 2 + 1] = v;
      for (const side of [0, 1] as const) {
        const chart = charts[plane.data[j]!]![side]!;
        out.sideUv[side][k * 2] = chart[i * 4]! + u * chart[i * 4 + 2]!;
        out.sideUv[side][k * 2 + 1] = chart[i * 4 + 1]! + v * chart[i * 4 + 3]!;
      }
      if (normal && out.normal) {
        // Normals transform by the inverse-transpose of the instance matrix.
        const [nx, ny, nz] = rotate(
          rotation.data,
          i * 4,
          normal.data[j * 3]! / sx,
          normal.data[j * 3 + 1]! / sy,
          normal.data[j * 3 + 2]! / sz,
        );
        const n = Math.hypot(nx, ny, nz);
        if (!(n > 0)) fail("leaf has a zero normal");
        for (const [c, value] of [nx, ny, nz].entries()) {
          out.normal[0][k * 3 + c] = value / n;
          out.normal[1][k * 3 + c] = -value / n;
        }
      }
    }
    for (let t = 0; t < baseIndices.length; t += 3) {
      const o = i * baseIndices.length + t,
        base = i * vertices;
      const a = base + baseIndices[t]!,
        b = base + baseIndices[t + 1]!,
        c = base + baseIndices[t + 2]!;
      out.indices[0].set([a, b, c], o);
      out.indices[1].set([a, c, b], o);
    }
  }
  for (const value of out.position) if (!Number.isFinite(value)) fail("non-finite leaf position");
  return out;
}

const FOLIAGE_EXTRAS = {
  foliage_physical_opacity: true,
  opacity_semantics: "physical-coverage",
  source_ownership_semantics: "separate-mask",
  source_ownership_channel: "vertex-color-r",
  source_ownership_backface: "inferred",
  foliage_card_sides: "paired-one-sided",
} as const;

function validateCompactMaterial(json: Json, material: Json): CompactFoliageContract {
  exactKeys(
    material,
    [
      "name",
      "pbrMetallicRoughness",
      "alphaMode",
      "alphaCutoff",
      "doubleSided",
      "extras",
      "extensions",
    ],
    "compact leaf material",
  );
  exactKeys(
    material.extensions,
    ["KHR_materials_unlit", COMPACT_FOLIAGE_EXTENSION],
    "compact leaf material extensions",
  );
  const contract = parseCompactFoliageContract(material.extensions[COMPACT_FOLIAGE_EXTENSION]);
  const pbr = exactKeys(
    material.pbrMetallicRoughness,
    ["baseColorTexture", "baseColorFactor", "metallicFactor", "roughnessFactor"],
    "compact leaf material surface",
  );
  const map = exactKeys(pbr.baseColorTexture, ["index", "texCoord"], "compact leaf base map");
  if (
    material.alphaMode !== "MASK" ||
    material.alphaCutoff !== contract.cutout.threshold ||
    material.doubleSided !== true ||
    (map.texCoord ?? 0) !== 0 ||
    (pbr.baseColorFactor !== undefined &&
      (!Array.isArray(pbr.baseColorFactor) ||
        pbr.baseColorFactor.length !== 4 ||
        pbr.baseColorFactor.some((value: unknown) => value !== 1)))
  )
    fail("invalid compact leaf physical material");
  if (!json.textures?.[contract.atlas.index]) fail("missing compact foliage atlas");
  for (const [key, value] of Object.entries(FOLIAGE_EXTRAS))
    if (
      material.extras?.[key] !== undefined &&
      material.extras[key] !== value &&
      // The compact material is double-sided; its expansion is paired.
      !(key === "foliage_card_sides" && material.extras[key] === "double-sided")
    )
      fail(`compact leaf material contradicts ${key}`);
  return contract;
}

function mapFilter(json: Json, texture: number): CutoutFilter {
  const sampler = json.samplers?.[json.textures[texture].sampler];
  if (!sampler) fail("compact leaf base map has no explicit sampler");
  // Card UVs stay inside [0, 1]; only clamp keeps edge filtering inside the card.
  if (sampler.wrapS !== CLAMP || sampler.wrapT !== CLAMP)
    fail("compact leaf base map must clamp to its edge");
  if (sampler.magFilter === NEAREST) return "nearest";
  if (sampler.magFilter === LINEAR) return "linear";
  fail("compact leaf base map has an unsupported magnification filter");
}

function writeGlb(json: Json, bin: Uint8Array): Uint8Array {
  const text = Buffer.from(JSON.stringify(json)),
    padded = Buffer.alloc(Math.ceil(text.length / 4) * 4, 32);
  text.copy(padded);
  const body = Buffer.alloc(Math.ceil(bin.length / 4) * 4);
  body.set(bin);
  const header = Buffer.alloc(20),
    binHeader = Buffer.alloc(8);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + padded.length + body.length, 8);
  header.writeUInt32LE(padded.length, 12);
  header.writeUInt32LE(0x4e4f534a, 16);
  binHeader.writeUInt32LE(body.length, 0);
  binHeader.writeUInt32LE(0x004e4942, 4);
  return Buffer.concat([header, padded, binHeader, body]);
}

/** Drop accessors and buffer views nothing references any more and lay the
 * binary chunk out again. Retained views keep their bytes verbatim. */
function repack(json: Json, bin: Uint8Array, added: Map<Json, Uint8Array>): Uint8Array {
  const accessors = new Set<number>();
  for (const mesh of json.meshes ?? [])
    for (const primitive of mesh.primitives) {
      for (const index of Object.values(primitive.attributes)) accessors.add(index as number);
      if (primitive.indices !== undefined) accessors.add(primitive.indices);
      for (const target of primitive.targets ?? [])
        for (const index of Object.values(target)) accessors.add(index as number);
    }
  for (const skin of json.skins ?? [])
    if (skin.inverseBindMatrices !== undefined) accessors.add(skin.inverseBindMatrices);
  for (const animation of json.animations ?? [])
    for (const sampler of animation.samplers) accessors.add(sampler.input).add(sampler.output);
  const accessorMap = new Map<number, number>();
  json.accessors = (json.accessors as Json[]).filter((accessor, index) => {
    if (!accessors.has(index)) return false;
    if (accessor.sparse) fail("sparse accessors are not supported");
    accessorMap.set(index, accessorMap.size);
    return true;
  });
  const accessor = (index: number) => accessorMap.get(index) ?? fail("lost accessor reference");
  for (const mesh of json.meshes ?? [])
    for (const primitive of mesh.primitives) {
      for (const key of Object.keys(primitive.attributes))
        primitive.attributes[key] = accessor(primitive.attributes[key]);
      if (primitive.indices !== undefined) primitive.indices = accessor(primitive.indices);
      for (const target of primitive.targets ?? [])
        for (const key of Object.keys(target)) target[key] = accessor(target[key]);
    }
  for (const skin of json.skins ?? [])
    if (skin.inverseBindMatrices !== undefined)
      skin.inverseBindMatrices = accessor(skin.inverseBindMatrices);
  for (const animation of json.animations ?? [])
    for (const sampler of animation.samplers) {
      sampler.input = accessor(sampler.input);
      sampler.output = accessor(sampler.output);
    }

  const views = new Set<number>();
  for (const item of json.accessors) if (item.bufferView !== undefined) views.add(item.bufferView);
  for (const image of json.images ?? [])
    if (image.bufferView !== undefined) views.add(image.bufferView);
  const viewMap = new Map<number, number>();
  const parts: Uint8Array[] = [];
  let length = 0;
  json.bufferViews = (json.bufferViews as Json[]).filter((view, index) => {
    if (!views.has(index)) return false;
    if (view.buffer !== 0 || view.extensions) fail("unsupported buffer view layout");
    const start = view.byteOffset ?? 0;
    const bytes = added.get(view) ?? bin.subarray(start, start + view.byteLength);
    if (bytes.length !== view.byteLength) fail("buffer view lies outside its buffer");
    view.byteOffset = length;
    parts.push(bytes);
    length += bytes.length;
    const pad = (4 - (length % 4)) % 4;
    parts.push(new Uint8Array(pad));
    length += pad;
    viewMap.set(index, viewMap.size);
    return true;
  });
  const view = (index: number) => viewMap.get(index) ?? fail("lost buffer view reference");
  for (const item of json.accessors)
    if (item.bufferView !== undefined) item.bufferView = view(item.bufferView);
  for (const image of json.images ?? [])
    if (image.bufferView !== undefined) image.bufferView = view(image.bufferView);
  json.buffers = [{ byteLength: length }];
  return Buffer.concat(parts);
}

/** Resolve the view-dependent hand-over for the native camera, where its weight is zero:
 * shell materials lose their fade (they become the plain observed patches they were
 * exported from) and back-fill nodes, meshes and materials are removed. Indices of
 * everything else are renumbered; the exporter appends back-fill last, so they stay put. */
function resolveViewFadeForNative(json: Json): CompactFoliageExpansionReport["viewFade"] {
  const fades: CompactFoliageViewFade[] = [];
  const shells: number[] = [],
    backFill = new Set<number>();
  for (const [index, material] of ((json.materials ?? []) as Json[]).entries()) {
    const value = material.extensions?.[COMPACT_FOLIAGE_EXTENSION];
    if (value === undefined) continue;
    const contract = parseCompactFoliageMaterialContract(value);
    if (contract.kind === "observed-shell") {
      fades.push(contract.viewFade);
      shells.push(index);
    } else if (contract.viewFade) {
      fades.push(contract.viewFade);
      backFill.add(index);
    }
  }
  if (!fades.length) return undefined;
  if (!shells.length || !backFill.size || !fades.every((fade) => sameCompactFoliageViewFade(fade, fades[0]!)))
    fail("a view fade needs a shell and back-fill with one native camera and band");
  if (json.skins?.length || json.animations?.length) fail("view-faded input must not be skinned or animated");
  const report: NonNullable<CompactFoliageExpansionReport["viewFade"]> = { shellMaterials: shells, droppedBackFill: [] };
  const nodes = (json.nodes ?? []) as Json[];
  const uses = (mesh: Json, set: Set<number> | number[]) =>
    (mesh.primitives as Json[]).filter((primitive) => [...set].includes(primitive.material)).length;
  const dropNodes = new Set<number>(),
    dropMeshes = new Set<number>();
  for (const [index, node] of nodes.entries()) {
    if (node.mesh === undefined) continue;
    const mesh = json.meshes[node.mesh];
    if (uses(mesh, shells) && node.extensions?.[GPU_INSTANCING_EXTENSION] !== undefined)
      fail(`instanced node ${index} draws a compact foliage shell`);
    if (!uses(mesh, backFill)) continue;
    if (mesh.primitives.length !== 1 || node.extensions?.[GPU_INSTANCING_EXTENSION] === undefined || node.children?.length)
      fail(`back-fill node ${index} must be one childless instanced single-primitive node`);
    if (nodes.filter((other) => other.mesh === node.mesh).length !== 1) fail(`back-fill mesh ${node.mesh} is shared`);
    const translation = json.accessors?.[node.extensions[GPU_INSTANCING_EXTENSION].attributes?.TRANSLATION];
    if (!translation) fail(`back-fill node ${index} has no instance translations`);
    report.droppedBackFill.push({ name: node.name ?? null, material: mesh.primitives[0].material, instances: translation.count });
    dropNodes.add(index);
    dropMeshes.add(node.mesh);
  }
  for (const index of backFill)
    if (!report.droppedBackFill.some((dropped) => dropped.material === index))
      fail(`back-fill material ${index} is not drawn by a back-fill node`);
  for (const index of shells) {
    const material = json.materials[index];
    delete material.extensions[COMPACT_FOLIAGE_EXTENSION];
    if (material.extras?.compact_foliage_view_fade !== undefined) {
      if (material.extras.compact_foliage_view_fade !== "shell") fail(`shell material ${index} contradicts its role`);
      delete material.extras.compact_foliage_view_fade;
    }
  }
  const renumber = (table: Json[], dropped: Set<number>) => {
    const map = new Map<number, number>();
    const kept = table.filter((_, index) => {
      if (dropped.has(index)) return false;
      map.set(index, map.size);
      return true;
    });
    return { kept, at: (index: number) => map.get(index) ?? fail("lost reference after dropping back-fill") };
  };
  const n = renumber(nodes, dropNodes),
    m = renumber(json.meshes, dropMeshes),
    t = renumber(json.materials, backFill);
  json.nodes = n.kept;
  json.meshes = m.kept;
  json.materials = t.kept;
  for (const node of json.nodes as Json[]) {
    if (node.children) node.children = (node.children as number[]).filter((c) => !dropNodes.has(c)).map(n.at);
    if (node.mesh !== undefined) node.mesh = m.at(node.mesh);
  }
  for (const scene of json.scenes ?? []) if (scene.nodes) scene.nodes = (scene.nodes as number[]).filter((c) => !dropNodes.has(c)).map(n.at);
  if (json.scene !== undefined && !json.scenes?.[json.scene]) fail("default scene is missing");
  for (const mesh of json.meshes as Json[])
    for (const primitive of mesh.primitives) if (primitive.material !== undefined) primitive.material = t.at(primitive.material);
  report.shellMaterials = shells.map(t.at);
  return report;
}

/** Expand every compact leaf node of a GLB. Throws unless the input is a valid
 * compact-foliage GLB this adapter fully understands. */
export async function expandCompactFoliageGlb(
  input: Uint8Array,
  options: { cutoutScale?: number } = {},
): Promise<{ glb: Uint8Array; report: CompactFoliageExpansionReport }> {
  const cutoutScale = options.cutoutScale ?? DEFAULT_CUTOUT_SCALE;
  const parsed = parseGlb(await decodeGlb(input));
  const json = parsed.json as Json,
    bin = parsed.bin;
  // Any other extension may hold accessor or texture references that the
  // repack below would not follow. Audit it before adding it to the list.
  for (const name of [...(json.extensionsUsed ?? []), ...(json.extensionsRequired ?? [])])
    if (!KNOWN_EXTENSIONS.has(name)) fail(`unsupported glTF extension ${name}`);
  if (json.buffers?.length !== 1 || json.buffers[0].uri !== undefined)
    fail("requires one embedded GLB buffer");
  const viewFade = resolveViewFadeForNative(json);

  const meshUsers = new Map<number, number[]>();
  for (const [index, node] of ((json.nodes ?? []) as Json[]).entries())
    if (node.mesh !== undefined)
      meshUsers.set(node.mesh, [...(meshUsers.get(node.mesh) ?? []), index]);
  const compactMaterial = (index: unknown) =>
    json.materials?.[index as number]?.extensions?.[COMPACT_FOLIAGE_EXTENSION] !== undefined;
  const instancedNodes = ((json.nodes ?? []) as Json[]).flatMap((node, index) =>
    node.extensions?.[GPU_INSTANCING_EXTENSION] !== undefined ? [index] : [],
  );
  if (!instancedNodes.length) fail("input has no instanced compact foliage");
  const instancedMeshes = new Set<number>();
  for (const index of instancedNodes) {
    const node = json.nodes[index];
    if (node.mesh === undefined || !json.meshes?.[node.mesh])
      fail(`instanced node ${index} has no mesh`);
    if (node.skin !== undefined) fail(`instanced node ${index} is skinned`);
    // TODO: several nodes instancing one compact mesh need one expansion each.
    if (meshUsers.get(node.mesh)!.length !== 1)
      fail(`compact mesh ${node.mesh} is shared between nodes`);
    instancedMeshes.add(node.mesh);
  }
  for (const [index, mesh] of ((json.meshes ?? []) as Json[]).entries())
    for (const primitive of mesh.primitives) {
      // Instancing without the leaf contract (or the reverse) has no defined
      // conventional equivalent here.
      if (compactMaterial(primitive.material) !== instancedMeshes.has(index))
        fail(`mesh ${index} mixes compact foliage and ordinary geometry`);
    }
  const usedMaterials = new Set<number>();
  for (const index of instancedMeshes)
    for (const primitive of json.meshes[index].primitives) usedMaterials.add(primitive.material);
  for (const [index] of ((json.materials ?? []) as Json[]).entries())
    if (compactMaterial(index) && !usedMaterials.has(index))
      fail(`compact material ${index} is not drawn by an instanced leaf`);

  const report: CompactFoliageExpansionReport = {
    version: COMPACT_FOLIAGE_EXPANSION_VERSION,
    cutoutScale,
    nodes: [],
    cutouts: [],
    ignoredAttributes: [],
    passthroughTriangles: 0,
    renderEquivalentTriangles: 0,
    outputTriangles: 0,
    bytes: 0,
    ...(viewFade ? { viewFade } : {}),
  };
  for (const node of (json.nodes ?? []) as Json[]) {
    if (node.mesh === undefined || instancedMeshes.has(node.mesh)) continue;
    for (const primitive of json.meshes[node.mesh].primitives) {
      if ((primitive.mode ?? 4) !== 4) continue;
      const counted =
        primitive.indices !== undefined
          ? json.accessors[primitive.indices]
          : json.accessors[primitive.attributes.POSITION];
      if (!counted) fail("pass-through primitive has no geometry");
      report.passthroughTriangles += counted.count / 3;
    }
  }

  const added = new Map<Json, Uint8Array>();
  const addAccessor = (
    data: Float32Array | Uint32Array | Uint8Array,
    type: string,
    extra: Json = {},
  ): number => {
    const size = TYPE_SIZES[type]!;
    const view: Json = { buffer: 0, byteOffset: 0, byteLength: data.byteLength };
    if (extra.target) view.target = extra.target;
    added.set(view, new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
    json.bufferViews.push(view);
    const accessor: Json = {
      bufferView: json.bufferViews.length - 1,
      componentType: data instanceof Float32Array ? 5126 : data instanceof Uint32Array ? 5125 : 5121,
      count: data.length / size,
      type,
    };
    if (extra.normalized) accessor.normalized = true;
    if (extra.bounds) {
      const min = Array<number>(size).fill(Infinity),
        max = Array<number>(size).fill(-Infinity);
      for (let i = 0; i < data.length; i++) {
        min[i % size] = Math.min(min[i % size]!, data[i]!);
        max[i % size] = Math.max(max[i % size]!, data[i]!);
      }
      Object.assign(accessor, { min, max });
    }
    json.accessors.push(accessor);
    return json.accessors.length - 1;
  };

  // One conventional material per compact material, rewritten in place so
  // material indices of everything else stay put.
  const contracts = new Map<number, CompactFoliageContract>();
  for (const index of usedMaterials) {
    const material = json.materials[index];
    const contract = validateCompactMaterial(json, material);
    contracts.set(index, contract);
    const sourceTexture = material.pbrMetallicRoughness.baseColorTexture.index;
    const filter = mapFilter(json, sourceTexture);
    const map = await decodeAlpha(json, bin, textureImage(json, sourceTexture, "leaf base map"));
    const baked = bakeCompactFoliageCutout(map, filter, contract.cutout, cutoutScale);
    const coveredTexels = baked.alpha.reduce((n, value) => n + (value ? 1 : 0), 0);
    if (!coveredTexels) fail(`compact material ${index} has no physical coverage`);
    const rgba = Buffer.alloc(baked.alpha.length * 4, 255);
    for (let i = 0; i < baked.alpha.length; i++) rgba[i * 4 + 3] = baked.alpha[i]!;
    const png = await sharp(rgba, { raw: { width: baked.width, height: baked.height, channels: 4 } })
      .png({ compressionLevel: 9 })
      .toBuffer();
    const view: Json = { buffer: 0, byteOffset: 0, byteLength: png.length };
    added.set(view, png);
    json.bufferViews.push(view);
    json.images.push({
      mimeType: "image/png",
      bufferView: json.bufferViews.length - 1,
      name: `compact foliage physical coverage (material ${index})`,
    });
    json.samplers.push({ magFilter: NEAREST, minFilter: NEAREST, wrapS: CLAMP, wrapT: CLAMP });
    json.textures.push({
      sampler: json.samplers.length - 1,
      source: json.images.length - 1,
      name: `compact foliage physical coverage (material ${index})`,
    });
    report.cutouts.push({
      material: index,
      sourceTexture,
      filter,
      width: baked.width,
      height: baked.height,
      coveredTexels,
    });
    const expanded: Json = {
      pbrMetallicRoughness: {
        // Colour comes from the per-side atlas coordinates in the emissive
        // slot; the base slot carries physical coverage only.
        baseColorFactor: [0, 0, 0, 1],
        baseColorTexture: { index: json.textures.length - 1, texCoord: 0 },
        metallicFactor: 0,
        roughnessFactor: 1,
      },
      emissiveFactor: [1, 1, 1],
      emissiveTexture: { index: contract.atlas.index, texCoord: 1 },
      alphaMode: "MASK",
      alphaCutoff: contract.cutout.threshold,
      doubleSided: false,
      extras: {
        ...material.extras,
        ...FOLIAGE_EXTRAS,
        compact_foliage_expansion: {
          version: COMPACT_FOLIAGE_EXPANSION_VERSION,
          contract,
          coverage: "baseColorTexture alpha via TEXCOORD_0, nearest, base mip level",
          color: "emissiveTexture via TEXCOORD_1, per-side atlas rectangle",
          sides: "paired one-sided primitives; back has reversed winding and its own rectangle",
          source_base_map_texture: sourceTexture,
          source_base_map_filter: filter,
          cutout_scale: cutoutScale,
        },
      },
    };
    if (material.name !== undefined) expanded.name = material.name;
    json.materials[index] = expanded;
  }

  for (const index of instancedNodes) {
    const node = json.nodes[index],
      mesh = json.meshes[node.mesh];
    exactKeys(node.extensions, [GPU_INSTANCING_EXTENSION], `instanced node ${index} extensions`);
    exactKeys(
      node.extensions[GPU_INSTANCING_EXTENSION],
      ["attributes"],
      `instanced node ${index} instancing`,
    );
    exactKeys(mesh, ["name", "primitives", "extras"], `compact mesh ${node.mesh}`);
    const primitives: Json[] = [];
    for (const primitive of mesh.primitives as Json[]) {
      exactKeys(
        primitive,
        ["attributes", "indices", "material", "mode", "extras"],
        "compact leaf primitive",
      );
      for (const name of Object.keys(primitive.attributes))
        if (IGNORED_PRIMITIVE_ATTRIBUTES.has(name) && !report.ignoredAttributes.includes(name))
          report.ignoredAttributes.push(name);
      const expanded = expandInstances(json, bin, node, primitive);
      const total = expanded.instances * expanded.baseVertices;
      const ownership = new Uint8Array(total * 4);
      for (let i = 3; i < ownership.length; i += 4) ownership[i] = 255;
      const shared = {
        POSITION: addAccessor(expanded.position, "VEC3", { bounds: true, target: 34962 }),
        TEXCOORD_0: addAccessor(expanded.uv, "VEC2", { target: 34962 }),
        // Provenance, not tint: r = 0 marks every leaf vertex as inferred.
        COLOR_0: addAccessor(ownership, "VEC4", { normalized: true, target: 34962 }),
      };
      for (const side of [0, 1] as const) {
        const attributes: Json = {
          ...shared,
          TEXCOORD_1: addAccessor(expanded.sideUv[side], "VEC2", { target: 34962 }),
        };
        if (expanded.normal)
          attributes.NORMAL = addAccessor(expanded.normal[side], "VEC3", { target: 34962 });
        primitives.push({
          mode: 4,
          attributes,
          indices: addAccessor(expanded.indices[side], "SCALAR", { target: 34963 }),
          material: primitive.material,
          extras: {
            ...primitive.extras,
            compact_foliage_side: side === 0 ? "front" : "back",
            compact_foliage_instances: expanded.instances,
            // vertex = instance * base_vertices + base vertex
            compact_foliage_base_vertices: expanded.baseVertices,
          },
        });
      }
      const resolved = expanded.instances * expanded.baseTriangles;
      report.nodes.push({
        node: index,
        name: node.name ?? null,
        material: primitive.material,
        instances: expanded.instances,
        baseTriangles: expanded.baseTriangles,
        resolvedTriangles: resolved,
        outputTriangles: resolved * 2,
      });
    }
    mesh.primitives = primitives;
    delete node.extensions;
  }

  const drop = (list: string[] | undefined) =>
    list?.filter(
      (name) => name !== COMPACT_FOLIAGE_EXTENSION && name !== GPU_INSTANCING_EXTENSION,
    );
  // The rewritten leaf materials are lit; other materials may still be unlit.
  json.extensionsUsed = drop(json.extensionsUsed)?.filter(
    (name) =>
      name !== "KHR_materials_unlit" ||
      (json.materials as Json[]).some((material) => material.extensions?.KHR_materials_unlit),
  );
  json.extensionsRequired = drop(json.extensionsRequired);
  for (const key of ["extensionsUsed", "extensionsRequired"])
    if (!json[key]?.length) delete json[key];
  if (
    (json.nodes as Json[]).some((node) => node.extensions?.[GPU_INSTANCING_EXTENSION]) ||
    (json.materials as Json[]).some((material) => material.extensions?.[COMPACT_FOLIAGE_EXTENSION])
  )
    fail("internal error: compact data survived expansion");

  const glb = writeGlb(json, repack(json, bin, added));
  const resolved = report.nodes.reduce((n, node) => n + node.resolvedTriangles, 0);
  report.renderEquivalentTriangles = report.passthroughTriangles + resolved;
  report.outputTriangles = report.passthroughTriangles + resolved * 2;
  report.bytes = glb.length;
  return { glb, report };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const [source, target, scale] = process.argv.slice(2);
  if (!source || !target)
    throw new Error("Usage: compact-foliage-expand.ts <compact.glb> <expanded.glb> [cutout-scale]");
  const { glb, report } = await expandCompactFoliageGlb(
    new Uint8Array(await readFile(source)),
    scale === undefined ? {} : { cutoutScale: Number(scale) },
  );
  await writeFile(target, glb);
  console.log(JSON.stringify(report, null, 2));
}

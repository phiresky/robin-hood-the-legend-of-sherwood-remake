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
} from "../../shared/src/compact-foliage-contract.ts";

export const COMPACT_FOLIAGE_EXPORT_VERSION = 1;

// glTF JSON is validated field by field below; a nominal type adds nothing.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>;

export type CompactFoliageRegion =
  | "wood-protected"
  | "wood-editable"
  | "foliage-editable"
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
  added_attributes: { region: string; attribute: string; count: number; value: number[] }[];
  expanded_triangles: number;
  decoded_buffer_views_exact: true;
}

const REGIONS: readonly CompactFoliageRegion[] = [
  "wood-protected",
  "wood-editable",
  "foliage-editable",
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
    return value as CompactFoliageRegion;
  });
  const only = (wanted: CompactFoliageRegion) => {
    const found = region.flatMap((value, index) => (value === wanted ? [index] : []));
    if (found.length !== 1) fail(`recipe export needs exactly one ${wanted} material`);
    return found[0]!;
  };
  const leafMaterial = only("foliage-editable"),
    sourceMaterial = only("source-patch-protected");
  const contract = parseCompactFoliageContract(
    materials[leafMaterial]!.extensions[COMPACT_FOLIAGE_EXTENSION],
  );
  for (const [index, material] of materials.entries())
    if (index !== leafMaterial && material.extensions[COMPACT_FOLIAGE_EXTENSION])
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
  mask(sourceMaterial, true);
  for (const [index, value] of region.entries()) {
    if (value !== "wood-protected" && value !== "wood-editable") continue;
    if ((materials[index]!.alphaMode ?? "OPAQUE") !== "OPAQUE") fail(`wood material ${index} is not opaque`);
    if (value === "wood-editable" && baseTexture(index) !== atlasTexture)
      fail(`hidden wood material ${index} does not use the generated atlas`);
    if (value === "wood-protected" && baseTexture(index) === atlasTexture)
      fail(`protected wood material ${index} uses the generated atlas`);
  }
  if (baseTexture(sourceMaterial) === atlasTexture || baseTexture(leafMaterial) === atlasTexture)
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
  let leafNode: number | undefined, sourceNode: number | undefined;
  const woodNodes = new Map<string, number>();
  for (const index of meshNodes) {
    const node = nodes[index]!,
      found = regionsOf(node);
    const instanced = node.extensions?.[GPU_INSTANCING_EXTENSION] !== undefined;
    if (found.has("foliage-editable")) {
      if (found.size !== 1 || !instanced || leafNode !== undefined || json.meshes[node.mesh].primitives.length !== 1)
        fail("inferred leaves must be exactly one instanced single-primitive node");
      leafNode = index;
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
  if (leafNode === undefined || sourceNode === undefined) fail("recipe export lacks leaves or source patches");
  // Leaves and source patches were built directly in the Y-up display frame.
  for (const [what, index] of [["leaf", leafNode], ["source patch", sourceNode]] as const)
    if (!world.get(index)!.every((value, i) => value === IDENTITY[i]))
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
    const data = accessorBytes(json, bin, index, what);
    const accessor: Json = {
      bufferView: addView(data, target),
      componentType: source.componentType,
      count: source.count,
      type: source.type,
    };
    for (const key of ["normalized", "min", "max"]) if (source[key] !== undefined) accessor[key] = source[key];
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

  // Images and textures keep their recipe indices so the leaf contract's atlas
  // index and every material slot stay valid.
  const sourceTexture = baseTexture(sourceMaterial),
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
  role(sourceTexture, "source-patches");
  role(leafTexture, "leaf-coverage");
  for (const [index, value] of region.entries()) if (value === "wood-protected") role(baseTexture(index), "protected-wood");
  for (const [index, image] of (json.images as Json[]).entries()) {
    const what = `image ${index}`;
    const use = imageRole.get(index);
    if (!use) fail(`${what} is not referenced by any region`);
    if (image.uri !== undefined || !json.bufferViews?.[image.bufferView]) fail(`${what} is not embedded`);
    const view = json.bufferViews[image.bufferView];
    const bytes = bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength);
    const decoded = await decodeImage(bytes, what);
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
  /** Hidden wood follows the painting of the protected wood on the same mesh. */
  const hiddenWood = new Map<number, { name: string; painting: string }>();
  for (const node of nodes) {
    if (node.mesh === undefined) continue;
    const used = (json.meshes[node.mesh].primitives as Json[]).map((primitive) => primitive.material as number);
    const hidden = used.filter((index) => region[index] === "wood-editable"),
      shown = used.filter((index) => region[index] === "wood-protected");
    if (!hidden.length) continue;
    if (hidden.length !== 1 || shown.length !== 1) fail("each wood mesh needs one protected and one hidden material");
    const painting = materials[shown[0]!]!.extras?.reprojection_source_sha256;
    if (!/^[a-f0-9]{64}$/.test(painting ?? "")) fail("protected wood does not pin its source painting");
    if (hiddenWood.has(hidden[0]!)) fail("hidden wood material is shared between meshes");
    hiddenWood.set(hidden[0]!, { name: (node.extras?.name ?? node.name) as string, painting });
  }
  for (const [index, material] of materials.entries()) {
    const value = region[index]!;
    let result: Json;
    if (value === "wood-protected") {
      result = { ...material, extras: cleaned(material.extras) };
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
    } else {
      result = {
        name: options.materialNames.sourcePatches,
        pbrMetallicRoughness: surface(index),
        alphaMode: "MASK",
        alphaCutoff: 0.5,
        doubleSided: true,
        extensions: { KHR_materials_unlit: {} },
        extras: mergeExtras(
          {
            ...FOLIAGE_EXTRAS,
            foliage_observed: true,
            ...(options.sourceSampling === "nearest-required" ? { export_rgb_sampling: "nearest-required" } : {}),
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
        return copyPrimitive(primitive, what);
      });
      const count = (json.meshes[node.mesh].primitives as Json[]).reduce((n, p) => n + triangles(p), 0);
      partChildren.get(part.node)!.push({ name, mesh: addMesh(primitives, name) });
      receipt.nodes.push({ name, part: part.node, region: "wood", triangles: count });
      receipt.expanded_triangles += count;
    }

  // Source patches: observed on both sides of the same physical patch.
  {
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

  // Inferred leaves: the instanced contract geometry.
  {
    const node = nodes[leafNode]!;
    const primitive = json.meshes[node.mesh].primitives[0] as Json;
    const allowed = ["POSITION", "NORMAL", "TEXCOORD_0", COMPACT_FOLIAGE_PLANE_ATTRIBUTE];
    for (const name of Object.keys(primitive.attributes)) {
      if (allowed.includes(name)) continue;
      if (!options.dropAttributes.leaves.includes(name)) fail(`leaf primitive has unexpected attribute ${name}`);
      receipt.dropped_attributes.push({ region: "foliage-editable", attribute: name, count: json.accessors[primitive.attributes[name]].count });
    }
    for (const name of options.dropAttributes.leaves)
      if (primitive.attributes[name] === undefined) fail(`leaf attribute ${name} to drop is absent`);
    const vertices = json.accessors[primitive.attributes.POSITION].count as number;
    const plane = floats(json, bin, primitive.attributes[COMPACT_FOLIAGE_PLANE_ATTRIBUTE], 1, "leaf plane");
    const uv = floats(json, bin, primitive.attributes.TEXCOORD_0, 2, "leaf TEXCOORD_0");
    if (plane.length !== vertices || uv.length !== vertices * 2) fail("leaf vertex attributes have mismatched counts");
    if (plane.some((value) => !Number.isInteger(value) || value < 0 || value >= COMPACT_FOLIAGE_PLANES))
      fail("invalid leaf plane number");
    if (uv.some((value) => value < 0 || value > 1)) fail("leaf base UV lies outside the unit card");
    const instancing = node.extensions[GPU_INSTANCING_EXTENSION].attributes as Json;
    const expected = ["TRANSLATION", "ROTATION", "SCALE", ...COMPACT_FOLIAGE_CHART_ATTRIBUTES];
    if (Object.keys(instancing).sort().join() !== [...expected].sort().join())
      fail("leaf instance attributes differ from the contract");
    const instances = json.accessors[instancing.TRANSLATION].count as number;
    floats(json, bin, instancing.TRANSLATION, 3, "instance TRANSLATION");
    floats(json, bin, instancing.SCALE, 3, "instance SCALE");
    floats(json, bin, instancing.ROTATION, 4, "instance ROTATION");
    for (const name of COMPACT_FOLIAGE_CHART_ATTRIBUTES) {
      const chart = floats(json, bin, instancing[name], 4, `instance ${name}`);
      if (chart.length !== instances * 4) fail(`instance ${name} count differs from its transforms`);
      for (let i = 0; i < chart.length; i += 4)
        assertCompactFoliageChart(chart[i]!, chart[i + 1]!, chart[i + 2]!, chart[i + 3]!);
    }
    for (const name of ["ROTATION", "SCALE"])
      if (json.accessors[instancing[name]].count !== instances) fail(`instance ${name} count differs`);
    const result = copyPrimitive(primitive, "leaf", options.dropAttributes.leaves);
    // Whole-primitive provenance: inferred, never a tint.
    const ownership = new Float32Array(vertices * 4);
    for (let i = 3; i < ownership.length; i += 4) ownership[i] = 1;
    result.attributes.COLOR_0 = constantAccessor(ownership, false);
    receipt.added_attributes.push({ region: "foliage-editable", attribute: "COLOR_0", count: vertices, value: [0, 0, 0, 1] });
    partChildren.get(options.foliagePart)!.push({
      name: options.nodeNames.leaves,
      mesh: addMesh([result], options.nodeNames.leaves),
      matrix: Y_UP_BELOW_MAP,
      extensions: {
        [GPU_INSTANCING_EXTENSION]: {
          attributes: Object.fromEntries(expected.map((name) => [name, copyAccessor(instancing[name], `instance ${name}`)])),
        },
      },
    });
    receipt.nodes.push({ name: options.nodeNames.leaves, part: options.foliagePart, region: "foliage-editable", triangles: triangles(primitive), instances });
    receipt.expanded_triangles += triangles(primitive) * instances;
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

/**
 * Internal preview implementation used by refinement/blender/lossy_assets.py.
 * Preview generation is part of lossy derivation, with no standalone CLI.
 *
 * Geometry is simplified and meshopt-compressed (the editor's preview loader registers the
 * meshopt decoder); the texture is re-encoded as AVIF at `previewTextureSize`. Reading from a
 * path lets resource-backed models resolve their shared payloads. Receipts, index fields and
 * locking belong to the caller.
 */
import fs from "node:fs/promises";
import path from "node:path";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import {
  PropertyType,
  type Document,
  type Material,
  type Texture,
  type TextureInfo,
} from "@gltf-transform/core";
import { KHRTextureTransform, type Transform } from "@gltf-transform/extensions";
import { meshoptIO, readMeshoptDocument, meshoptV1 } from "./meshopt-glb.ts";
import { packPreviewCharts } from "./preview-chart-packing.ts";
import {
  dequantize,
  meshopt,
  prune,
  simplify,
  textureCompress,
  unpartition,
} from "@gltf-transform/functions";
import { MeshoptEncoder, MeshoptSimplifier } from "meshoptimizer";
import sharp from "sharp";

export const SETTINGS = {
  ratio: 0.12,
  error: 0.001,
  level: "high",
  targetFormat: "avif",
  quality: 45,
  texture: { divisor: 8, multiple: 16, min: 32, max: 512 },
  opaqueDetailMin: 256,
  sampledColorTexelsMin: 128 * 128,
  cropPadding: 8,
} as const;

const digest = (bytes: string | Uint8Array) => createHash("sha256").update(bytes).digest("hex");

/**
 * Preview texture edge for a source whose images hold `texels` in total: the edge of the
 * equivalent square atlas divided by `divisor`, rounded up to `multiple`, clamped to [min, max].
 * Lossy atlases hold ~1 texel per map pixel, so this is ~1 texel per `divisor` map pixels.
 */
export function previewTextureSize(
  texels: number,
  rule: { divisor: number; multiple: number; min: number; max: number } = SETTINGS.texture,
): number {
  if (!(texels > 0)) throw new Error("Preview source has no texture texels");
  const edge = Math.ceil(Math.sqrt(texels) / rule.divisor / rule.multiple) * rule.multiple;
  return Math.min(rule.max, Math.max(rule.min, edge));
}

/** Settings, installed tool versions and this script: a changed fingerprint rebuilds previews. */
export type PreviewPolicy = { sampled_color_texels_min?: number; forced_texture_edge?: number };

export function validatePreviewPolicy(value: PreviewPolicy = {}): PreviewPolicy {
  if (!value || typeof value !== "object" || Array.isArray(value) ||
      Object.keys(value).some((key) => key !== "sampled_color_texels_min" && key !== "forced_texture_edge"))
    throw new Error("Invalid preview_policy fields");
  const minimum = value.sampled_color_texels_min, forced = value.forced_texture_edge;
  if (minimum === undefined && forced === undefined) return {};
  if (minimum !== undefined &&
      (!Number.isInteger(minimum) || minimum < 128 * 128 || minimum > 512 * 512))
    throw new Error("preview_policy sampled_color_texels_min must be an integer in [16384, 262144]");
  // Explicit per-asset cap: every texture is fitted to this edge even where the detail floor or
  // the cutout-coverage guard would keep it larger. Cutout coverage is then preserved by alpha scaling.
  if (forced !== undefined && (!Number.isInteger(forced) || forced < 16 || forced > 512))
    throw new Error("preview_policy forced_texture_edge must be an integer in [16, 512]");
  return {
    ...(minimum !== undefined ? { sampled_color_texels_min: minimum } : {}),
    ...(forced !== undefined ? { forced_texture_edge: forced } : {}),
  };
}

export async function previewFingerprint(policy: PreviewPolicy = {}): Promise<string> {
  policy = validatePreviewPolicy(policy);
  const require = createRequire(import.meta.url);
  const versions: Record<string, string> = {};
  for (const name of [
    "@gltf-transform/core",
    "@gltf-transform/extensions",
    "@gltf-transform/functions",
    "meshoptimizer",
    "sharp",
  ]) {
    let directory = path.dirname(require.resolve(name));
    for (;;) {
      const info = await fs
        .readFile(path.join(directory, "package.json"), "utf8")
        .then(JSON.parse, () => undefined);
      if (info?.name === name) {
        versions[name] = info.version;
        break;
      }
      const parent = path.dirname(directory);
      if (parent === directory) throw new Error(`Cannot locate installed version of ${name}`);
      directory = parent;
    }
  }
  const base = digest(
    JSON.stringify({
      settings: SETTINGS,
      versions,
      sharp: sharp.versions,
      script: digest(await fs.readFile(fileURLToPath(import.meta.url))),
      codec: digest(await fs.readFile(new URL("./meshopt-glb.ts", import.meta.url))),
      chartPacking: digest(
        await fs.readFile(new URL("./preview-chart-packing.ts", import.meta.url)),
      ),
    }),
  );
  return Object.keys(policy).length ? digest(JSON.stringify({ base, policy })) : base;
}

type TextureUse = { material: Material; info: TextureInfo; physicalAlpha: boolean };

function textureUses(document: Document, texture: Texture): TextureUse[] | null {
  const uses: TextureUse[] = [];
  for (const parent of texture.listParents()) {
    if (parent.propertyType === PropertyType.ROOT) continue;
    if (parent.propertyType !== PropertyType.MATERIAL) return null;
    const material = parent as Material;
    const slots = [
      [
        material.getBaseColorTexture(),
        material.getBaseColorTextureInfo(),
        material.getAlphaMode() !== "OPAQUE",
      ],
      [material.getEmissiveTexture(), material.getEmissiveTextureInfo(), false],
      [material.getNormalTexture(), material.getNormalTextureInfo(), false],
      [material.getOcclusionTexture(), material.getOcclusionTextureInfo(), false],
      [material.getMetallicRoughnessTexture(), material.getMetallicRoughnessTextureInfo(), false],
    ] as const;
    for (const [candidate, info, physicalAlpha] of slots)
      if (candidate === texture && info) uses.push({ material, info, physicalAlpha });
  }
  return uses.length ? uses : null;
}

/** Crop unused atlas borders without changing any vertex or sharing a new UV channel. */
export async function cropPreviewTextures(document: Document): Promise<void> {
  let extension: KHRTextureTransform | undefined;
  for (const texture of document.getRoot().listTextures()) {
    const size = texture.getSize(),
      uses = textureUses(document, texture);
    if (
      !size ||
      !uses ||
      uses.some(
        ({ material, info }) =>
          info.getExtension("KHR_texture_transform") ||
          material.getExtras().source_ownership_rgb_provenance === "mixed-observed-inferred",
      )
    )
      continue;
    const low = [Infinity, Infinity],
      high = [-Infinity, -Infinity];
    let valid = true,
      seen = false;
    for (const { material, info } of uses) {
      for (const mesh of document.getRoot().listMeshes()) {
        for (const primitive of mesh.listPrimitives()) {
          if (primitive.getMaterial() !== material) continue;
          const uv = primitive.getAttribute(`TEXCOORD_${info.getTexCoord()}`);
          if (!uv) {
            valid = false;
            continue;
          }
          const indices = primitive.getIndices()?.getArray();
          const count = indices?.length ?? uv.getCount(),
            value: number[] = [];
          for (let i = 0; i < count; i++) {
            uv.getElement(indices ? indices[i]! : i, value);
            for (let axis = 0; axis < 2; axis++) {
              low[axis] = Math.min(low[axis]!, value[axis]!);
              high[axis] = Math.max(high[axis]!, value[axis]!);
            }
            seen = true;
          }
        }
      }
    }
    if (
      !valid ||
      !seen ||
      low.some((v) => !Number.isFinite(v) || v < 0) ||
      high.some((v) => !Number.isFinite(v) || v > 1)
    )
      continue;
    // Keep an axis touching an image edge: repeat/mirror sampling must not wrap
    // into a newly cropped border when a preview is minified.
    const begin = low.map((v, axis) =>
      v <= 0 || high[axis]! >= 1
        ? 0
        : Math.max(0, Math.floor(v * size[axis]!) - SETTINGS.cropPadding),
    );
    const end = high.map((v, axis) =>
      low[axis]! <= 0 || v >= 1
        ? size[axis]!
        : Math.min(size[axis]!, Math.ceil(v * size[axis]!) + SETTINGS.cropPadding),
    );
    const width = end[0]! - begin[0]!,
      height = end[1]! - begin[1]!;
    if (width * height >= size[0] * size[1] * 0.9) continue;
    const image = await sharp(texture.getImage()!)
      .extract({ left: begin[0]!, top: begin[1]!, width, height })
      .png()
      .toBuffer();
    texture.setImage(image).setMimeType("image/png");
    extension ??= document.createExtension(KHRTextureTransform).setRequired(true);
    for (const { info } of uses)
      info.setExtension(
        "KHR_texture_transform",
        extension
          .createTransform()
          .setScale([size[0] / width, size[1] / height])
          .setOffset([-begin[0]! / width, -begin[1]! / height]),
      );
  }
}

/** Ownership alpha is not transparency: resample its RGB independently. */
export async function resizePreviewImage(
  image: Uint8Array,
  width: number,
  height: number,
  physicalAlpha: boolean,
  colorTexture = true,
  alphaCutoffs: readonly number[] = [],
  forced = false,
): Promise<Buffer> {
  const resize = (bytes: Uint8Array) => {
    const pipeline = sharp(bytes);
    // Linear-light filtering preserves the brightness of high-contrast color
    // texels. Data textures (normals/roughness) must remain linear numeric data.
    if (colorTexture) pipeline.gamma(2.2);
    return pipeline.resize(width, height, { fit: "fill" }).png().toBuffer();
  };
  if (physicalAlpha) {
    const resized = await resize(image);
    if (alphaCutoffs.length && (await sharp(image).metadata()).hasAlpha) {
      const sourceAlpha = await sharp(image).extractChannel("alpha").raw().toBuffer();
      const resizedAlpha = await sharp(resized).extractChannel("alpha").raw().toBuffer();
      for (const cutoff of alphaCutoffs) {
        const coverage = (pixels: Buffer) => {
          let visible = 0;
          for (const value of pixels) if (value / 255 >= cutoff) visible++;
          return visible / pixels.length;
        };
        const before = coverage(sourceAlpha), after = coverage(resizedAlpha);
        if (forced) {
          // A forced reduction keeps the reduced image. Rescale its alpha so the cutout covers
          // the same fraction as the source: thin leaves stay visible instead of leaving holes.
          const sorted = Uint8Array.from(resizedAlpha).sort();
          const keep = Math.round(before * sorted.length);
          const level = keep <= 0 ? 256 : Math.max(1, sorted[sorted.length - keep]!);
          const gain = (cutoff * 255) / level;
          if (Math.abs(after - before) <= Math.max(0.002, before * 0.05) || keep <= 0) continue;
          const { data, info } = await sharp(resized).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
          for (let i = 3; i < data.length; i += 4) data[i] = Math.min(255, Math.ceil(data[i]! * gain));
          return sharp(data, { raw: { width: info.width, height: info.height, channels: 4 } }).png().toBuffer();
        }
        // Thin cutouts can average entirely below alphaTest when reduced. Keep only
        // the affected image at source resolution; other images still use the budget.
        if (Math.abs(after - before) > Math.max(0.002, before * 0.05))
          return sharp(image).png().toBuffer();
      }
    }
    return resized;
  }
  const input = await sharp(image).metadata();
  const independentRgb = await sharp(image).removeAlpha().png().toBuffer();
  const rgb = await resize(independentRgb);
  if (!input.hasAlpha) return rgb;
  const alpha = await sharp(image)
    .extractChannel("alpha")
    .resize(width, height, { fit: "fill", kernel: "nearest" })
    .raw()
    .toBuffer();
  return sharp(rgb)
    .joinChannel(alpha, { raw: { width, height, channels: 1 } })
    .png()
    .toBuffer();
}

/**
 * Estimate sampled color texels from summed triangle UV area, capped at the atlas area.
 * This is not an exact UV union: overlapping triangles can overestimate occupied area.
 * Shared base/emissive sampling is counted once; data textures do not set a color budget.
 */
export function occupiedTexels(document: Document, texture: Texture): number {
  const size = texture.getSize(),
    uses = textureUses(document, texture);
  if (!size || !uses) return 0;
  let area = 0;
  const seen = new Set<string>();
  for (const { material, info } of uses) {
    if (info !== material.getBaseColorTextureInfo() && info !== material.getEmissiveTextureInfo())
      continue;
    const transform = info.getExtension<Transform>("KHR_texture_transform");
    const scale = transform?.getScale() ?? [1, 1];
    const texCoord = transform?.getTexCoord() ?? info.getTexCoord();
    for (const [mi, mesh] of document.getRoot().listMeshes().entries()) {
      for (const [pi, primitive] of mesh.listPrimitives().entries()) {
        if (primitive.getMaterial() !== material || primitive.getMode() !== 4) continue;
        const key = JSON.stringify([
          mi,
          pi,
          texCoord,
          scale,
          transform?.getOffset(),
          transform?.getRotation(),
        ]);
        if (seen.has(key)) continue;
        seen.add(key);
        const uv = primitive.getAttribute(`TEXCOORD_${texCoord}`);
        if (!uv) continue;
        const indices = primitive.getIndices()?.getArray(),
          count = indices?.length ?? uv.getCount();
        const a: number[] = [],
          b: number[] = [],
          c: number[] = [];
        for (let i = 0; i + 2 < count; i += 3) {
          uv.getElement(indices ? indices[i]! : i, a);
          uv.getElement(indices ? indices[i + 1]! : i + 1, b);
          uv.getElement(indices ? indices[i + 2]! : i + 2, c);
          area +=
            Math.abs((b[0]! - a[0]!) * (c[1]! - a[1]!) - (b[1]! - a[1]!) * (c[0]! - a[0]!)) *
            0.5 *
            Math.abs(scale[0]! * scale[1]!);
        }
      }
    }
  }
  return Math.min(1, area) * size[0] * size[1];
}

/** Preview GLB bytes for the model at `input`, plus the texture edge used (null: untextured). */
export async function generatePreview(
  input: string,
  policy: PreviewPolicy = {},
): Promise<{ bytes: Uint8Array; edge: number | null; texels: number }> {
  policy = validatePreviewPolicy(policy);
  const sampledColorTexelsMin = policy.sampled_color_texels_min ?? SETTINGS.sampledColorTexelsMin;
  const forcedEdge = policy.forced_texture_edge;
  const io = await meshoptIO();
  const document = await readMeshoptDocument(io, input);
  // Previews show the covered state. Nodes shown only while a patch is revealed (exported
  // reveal_show_when_applied extras, e.g. revealed-interior copies) are dropped; the editor's
  // PatchDisplay switches them on the full model only.
  const revealOnly = document
    .getRoot()
    .listNodes()
    .filter((node) => {
      const show = node.getExtras().reveal_show_when_applied;
      return Array.isArray(show) && show.length > 0;
    });
  if (revealOnly.length) {
    for (const node of revealOnly) node.dispose();
    // Only drop resources the removed nodes owned; keep every (possibly empty) part node.
    await document.transform(
      prune({
        keepLeaves: true,
        propertyTypes: [
          PropertyType.MESH,
          PropertyType.MATERIAL,
          PropertyType.TEXTURE,
          PropertyType.ACCESSOR,
        ],
      }),
    );
  }
  await document.transform(dequantize());
  await packPreviewCharts(document);
  await cropPreviewTextures(document);
  const texels = document
    .getRoot()
    .listTextures()
    .reduce((sum, texture) => {
      const size = texture.getSize();
      if (!size) throw new Error(`Unknown texture size: ${texture.getName()}`);
      return sum + size[0] * size[1];
    }, 0);
  const ownedOpaque = document
    .getRoot()
    .listMaterials()
    .some(
      (material) =>
        material.getAlphaMode() === "OPAQUE" && material.getExtras().source_ownership_bake === true,
    );
  let edge =
    texels > 0
      ? Math.max(previewTextureSize(texels), ownedOpaque ? SETTINGS.opaqueDetailMin : 0)
      : null;
  if (edge !== null) {
    const baselineEdge = edge;
    for (const texture of document.getRoot().listTextures()) {
      const size = texture.getSize()!;
      const occupied = occupiedTexels(document, texture);
      const detailEdge =
        occupied > 0
          ? Math.ceil(
              (Math.max(...size) * Math.sqrt(sampledColorTexelsMin / occupied)) /
                SETTINGS.texture.multiple,
            ) * SETTINGS.texture.multiple
          : baselineEdge;
      const textureEdge = forcedEdge ?? Math.min(SETTINGS.texture.max, Math.max(baselineEdge, detailEdge));
      edge = Math.max(edge, textureEdge);
      const scale = Math.min(1, textureEdge / size[0], textureEdge / size[1]);
      const fitted = size.map((value) => Math.round(value * scale));
      const uses = textureUses(document, texture);
      const physicalAlpha = !uses || uses.some((use) => use.physicalAlpha);
      const colorTexture = !!uses?.every(
        ({ material, info }) =>
          info === material.getBaseColorTextureInfo() || info === material.getEmissiveTextureInfo(),
      );
      const image = await resizePreviewImage(
        texture.getImage()!,
        Math.max(1, fitted[0]!),
        Math.max(1, fitted[1]!),
        physicalAlpha,
        colorTexture,
        [...new Set((uses ?? []).filter(({ material }) => material.getAlphaMode() === "MASK")
          .map(({ material }) => material.getAlphaCutoff()))],
        forcedEdge !== undefined,
      );
      texture.setImage(image).setMimeType("image/png");
      edge = Math.max(edge, ...texture.getSize()!);
      for (const { material } of uses ?? []) {
        const extras = material.getExtras();
        if (
          material.getBaseColorTexture() !== texture ||
          extras.source_ownership_texture_domain !== "source-atlas"
        )
          continue;
        const reference = JSON.parse(String(extras.source_ownership_derivative));
        reference.output_size = texture.getSize();
        material.setExtras({ ...extras, source_ownership_derivative: JSON.stringify(reference) });
      }
    }
  }
  const transforms = [
    // Shared-payload models read their external buffers; the preview embeds one buffer.
    unpartition(),
    // Re-quantization remaps positions through negative values; use floats so unsigned
    // source accessors cannot corrupt those intermediate coordinates.
    dequantize(),
    simplify({ simplifier: MeshoptSimplifier, ratio: SETTINGS.ratio, error: SETTINGS.error }),
    meshopt({ encoder: MeshoptEncoder, level: SETTINGS.level }),
  ];
  if (edge !== null)
    transforms.push(
      textureCompress({
        encoder: sharp,
        targetFormat: SETTINGS.targetFormat,
        quality: SETTINGS.quality,
        chromaSubsampling: "4:4:4",
      }),
    );
  await document.transform(...transforms);
  return { bytes: meshoptV1(await io.writeBinary(document)), edge, texels };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  throw new Error(
    "Internal module; generate lossy models and previews with refinement/blender/lossy_assets.py",
  );
}

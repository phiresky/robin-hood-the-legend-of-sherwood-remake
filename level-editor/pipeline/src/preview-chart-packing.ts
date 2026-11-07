/** Relocate sparse opaque UV charts without rebaking their pixels. */
import { PropertyType, type Document, type Primitive, type Texture } from "@gltf-transform/core";
import { unweld, weld } from "@gltf-transform/functions";
import sharp from "sharp";

type Point = number[];
type Triangle = { primitive: Primitive; texCoord: number; index: number; points: Point[] };
type Rectangle = {
  triangles: Triangle[];
  x: number;
  y: number;
  width: number;
  height: number;
  dx: number;
  dy: number;
};
type Plan = {
  texture: Texture;
  width: number;
  height: number;
  packedWidth: number;
  packedHeight: number;
  rectangles: Rectangle[];
};
export type ChartPacking = {
  texture: string;
  before: number[];
  after: number[];
  charts: number;
  maxUvPixelResidual: number;
};

function planTexture(document: Document, texture: Texture): Plan | null {
  const size = texture.getSize();
  if (!size || size[0] * size[1] < 200000) return null;
  const [width, height] = size;
  // Unknown extension slots, physical cutouts, and data maps retain their layout.
  if (
    texture
      .listParents()
      .some(
        (parent) =>
          parent.propertyType !== PropertyType.MATERIAL &&
          parent.propertyType !== PropertyType.ROOT,
      )
  )
    return null;
  const materials = document
    .getRoot()
    .listMaterials()
    .filter((material) =>
      [
        material.getBaseColorTexture(),
        material.getEmissiveTexture(),
        material.getNormalTexture(),
        material.getOcclusionTexture(),
        material.getMetallicRoughnessTexture(),
      ].includes(texture),
    );
  if (
    !materials.length ||
    materials.some(
      (material) =>
        material.getBaseColorTexture() !== texture ||
        material.getAlphaMode() !== "OPAQUE" ||
        material.getNormalTexture() ||
        material.getOcclusionTexture() ||
        material.getMetallicRoughnessTexture() ||
        (material.getEmissiveTexture() && material.getEmissiveTexture() !== texture),
    )
  )
    return null;
  const triangles: Triangle[] = [],
    roots: number[] = [];
  const edges = new Map<string, number>();
  const find = (index: number): number => {
    let root = index;
    while (roots[root] !== root) root = roots[root]!;
    while (roots[index] !== index) {
      const next = roots[index]!;
      roots[index] = root;
      index = next;
    }
    return root;
  };
  for (const mesh of document.getRoot().listMeshes())
    for (const primitive of mesh.listPrimitives()) {
      const material = primitive.getMaterial();
      if (!material || !materials.includes(material)) continue;
      const info = material.getBaseColorTextureInfo()!;
      if (
        info.getExtension("KHR_texture_transform") ||
        primitive.getMode() !== 4 ||
        primitive.listTargets().length ||
        primitive.getAttribute("JOINTS_0")
      )
        return null;
      const texCoord = info.getTexCoord(),
        uv = primitive.getAttribute(`TEXCOORD_${texCoord}`);
      if (!uv) return null;
      const emissive = material.getEmissiveTextureInfo();
      if (
        material.getEmissiveTexture() &&
        (!emissive ||
          emissive.getTexCoord() !== texCoord ||
          emissive.getExtension("KHR_texture_transform"))
      )
        return null;
      const indices = primitive.getIndices()?.getArray(),
        count = indices?.length ?? uv.getCount();
      if (count % 3) return null;
      for (let index = 0; index < count; index += 3) {
        const points = [0, 1, 2].map((corner) =>
          uv.getElement(indices ? indices[index + corner]! : index + corner, []),
        );
        if (
          points.some((point) =>
            point.some((value) => !Number.isFinite(value) || value <= 0 || value >= 1),
          )
        )
          return null;
        const ti = triangles.length;
        roots.push(ti);
        triangles.push({ primitive, texCoord, index, points });
        // Exact UV equality is conservative: a tiny discontinuity stays a separate chart.
        const keys = points.map((point) => JSON.stringify(point));
        for (let edge = 0; edge < 3; edge++) {
          const key = [keys[edge]!, keys[(edge + 1) % 3]!].sort().join("|"),
            other = edges.get(key);
          if (other !== undefined) roots[find(other)] = find(ti);
          else edges.set(key, ti);
        }
      }
    }
  if (!triangles.length) return null;
  const groups = new Map<number, Triangle[]>();
  for (const [index, triangle] of triangles.entries()) {
    const key = find(index),
      group = groups.get(key) ?? [];
    group.push(triangle);
    groups.set(key, group);
  }
  const rectangles: Rectangle[] = [];
  for (const group of groups.values()) {
    let minX = 1,
      minY = 1,
      maxX = 0,
      maxY = 0;
    for (const triangle of group)
      for (const point of triangle.points) {
        minX = Math.min(minX, point[0]!);
        minY = Math.min(minY, point[1]!);
        maxX = Math.max(maxX, point[0]!);
        maxY = Math.max(maxY, point[1]!);
      }
    const x = Math.max(0, Math.floor(minX * width) - 8),
      y = Math.max(0, Math.floor(minY * height) - 8);
    const right = Math.min(width, Math.ceil(maxX * width) + 8),
      bottom = Math.min(height, Math.ceil(maxY * height) + 8);
    rectangles.push({ triangles: group, x, y, width: right - x, height: bottom - y, dx: 0, dy: 0 });
  }
  const area = rectangles.reduce((sum, rectangle) => sum + rectangle.width * rectangle.height, 0);
  if (area > width * height * 0.5) return null;
  rectangles.sort((a, b) => b.height - a.height);
  const packedWidth = rectangles.reduce(
    (max, rectangle) => Math.max(max, rectangle.width),
    Math.ceil(Math.sqrt(area)),
  );
  let x = 0,
    y = 0,
    rowHeight = 0,
    packedHeight = 0;
  for (const rectangle of rectangles) {
    if (x + rectangle.width > packedWidth) {
      y += rowHeight;
      x = 0;
      rowHeight = 0;
    }
    rectangle.dx = x;
    rectangle.dy = y;
    x += rectangle.width;
    rowHeight = Math.max(rowHeight, rectangle.height);
    packedHeight = Math.max(packedHeight, y + rectangle.height);
  }
  if (packedWidth * packedHeight > width * height * 0.6) return null;
  return { texture, width, height, packedWidth, packedHeight, rectangles };
}

/** Only preview copies change; geometry positions and source image samples are retained. */
export async function packPreviewCharts(document: Document): Promise<ChartPacking[]> {
  if (document.getRoot().listAnimations().length || document.getRoot().listSkins().length)
    return [];
  const plans = document
    .getRoot()
    .listTextures()
    .map((texture) => planTexture(document, texture))
    .filter((plan): plan is Plan => plan !== null);
  if (!plans.length) return [];
  // A vertex at a chart corner can belong to two independently relocated charts.
  await document.transform(unweld());
  const report: ChartPacking[] = [];
  for (const { texture, width, height, packedWidth, packedHeight, rectangles } of plans) {
    const decoded = await sharp(texture.getImage()!).ensureAlpha().raw().toBuffer();
    const output = Buffer.alloc(packedWidth * packedHeight * 4);
    let maxUvPixelResidual = 0;
    for (const rectangle of rectangles) {
      // Raw copy preserves RGB under zero ownership alpha; compositing would erase it.
      for (let row = 0; row < rectangle.height; row++)
        decoded.copy(
          output,
          ((rectangle.dy + row) * packedWidth + rectangle.dx) * 4,
          ((rectangle.y + row) * width + rectangle.x) * 4,
          ((rectangle.y + row) * width + rectangle.x + rectangle.width) * 4,
        );
      for (const triangle of rectangle.triangles)
        for (let corner = 0; corner < 3; corner++) {
          const uv = triangle.primitive.getAttribute(`TEXCOORD_${triangle.texCoord}`)!;
          const point = triangle.points[corner]!;
          uv.setElement(triangle.index + corner, [
            (point[0]! * width - rectangle.x + rectangle.dx) / packedWidth,
            (point[1]! * height - rectangle.y + rectangle.dy) / packedHeight,
          ]);
          const actual = uv.getElement(triangle.index + corner, []);
          maxUvPixelResidual = Math.max(
            maxUvPixelResidual,
            Math.abs(actual[0]! * packedWidth - rectangle.dx + rectangle.x - point[0]! * width),
            Math.abs(actual[1]! * packedHeight - rectangle.dy + rectangle.y - point[1]! * height),
          );
        }
    }
    if (maxUvPixelResidual > 0.001)
      throw new Error("Preview chart relocation exceeded pixel tolerance");
    texture
      .setImage(
        await sharp(output, { raw: { width: packedWidth, height: packedHeight, channels: 4 } })
          .png()
          .toBuffer(),
      )
      .setMimeType("image/png");
    for (const material of document.getRoot().listMaterials()) {
      if (material.getBaseColorTexture() !== texture) continue;
      const extras = material.getExtras();
      if (extras.source_ownership_texture_domain === "source-atlas") {
        const reference = JSON.parse(String(extras.source_ownership_derivative));
        reference.output_size = [packedWidth, packedHeight];
        material.setExtras({
          ...extras,
          source_ownership_derivative: JSON.stringify(reference),
          preview_chart_relocation: true,
        });
      }
    }
    report.push({
      texture: texture.getName(),
      before: [width, height],
      after: [packedWidth, packedHeight],
      charts: rectangles.length,
      maxUvPixelResidual,
    });
  }
  await document.transform(weld());
  return report;
}

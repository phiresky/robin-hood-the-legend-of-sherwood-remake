import test from "node:test";
import assert from "node:assert/strict";
import { Document, type Primitive } from "@gltf-transform/core";
import sharp from "sharp";
import { packPreviewCharts } from "./preview-chart-packing.ts";

async function fixture(alphaMode: "OPAQUE" | "MASK" = "OPAQUE") {
  const doc = new Document(),
    buffer = doc.createBuffer(),
    width = 512,
    height = 512,
    pixels = Buffer.alloc(width * height * 4);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      pixels[i] = x % 256;
      pixels[i + 1] = y % 256;
      pixels[i + 2] = 97;
      pixels[i + 3] = (x + y) % 3 ? 0 : 255;
    }
  const image = await sharp(pixels, { raw: { width, height, channels: 4 } })
    .png()
    .toBuffer();
  const texture = doc.createTexture().setImage(image).setMimeType("image/png");
  const material = doc
    .createMaterial()
    .setBaseColorTexture(texture)
    .setEmissiveTexture(texture)
    .setAlphaMode(alphaMode)
    .setExtras({
      source_ownership_texture_domain: "source-atlas",
      source_ownership_derivative: JSON.stringify({ output_size: [width, height] }),
    });
  const positions = doc
    .createAccessor()
    .setType("VEC3")
    .setArray(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0, 2, 0, 0, 3, 0, 0, 2, 1, 0]))
    .setBuffer(buffer);
  const uv = doc
    .createAccessor()
    .setType("VEC2")
    .setArray(
      new Float32Array([
        0.11123, 0.12134, 0.20123, 0.12134, 0.11123, 0.21134, 0.81123, 0.82134, 0.90123, 0.82134,
        0.81123, 0.91134,
      ]),
    )
    .setBuffer(buffer);
  const indices = doc
    .createAccessor()
    .setType("SCALAR")
    .setArray(new Uint16Array([0, 1, 2, 3, 4, 5]))
    .setBuffer(buffer);
  const primitive = doc
    .createPrimitive()
    .setAttribute("POSITION", positions)
    .setAttribute("TEXCOORD_0", uv)
    .setIndices(indices)
    .setMaterial(material);
  doc.createScene().addChild(doc.createNode().setMesh(doc.createMesh().addPrimitive(primitive)));
  return { doc, texture, primitive, pixels, material };
}
function elements(primitive: Primitive, name: string) {
  const attr = primitive.getAttribute(name)!,
    ids = primitive.getIndices()?.getArray();
  return Array.from({ length: ids?.length ?? attr.getCount() }, (_, i) =>
    attr.getElement(ids ? ids[i]! : i, []),
  );
}

test("opaque preview charts preserve sampled RGBA including RGB under ownership alpha", async () => {
  const { doc, texture, primitive, pixels, material } = await fixture();
  const beforeUV = elements(primitive, "TEXCOORD_0"),
    beforePositions = elements(primitive, "POSITION");
  const report = await packPreviewCharts(doc);
  assert.equal(report.length, 1);
  assert.equal(report[0]!.charts, 2);
  assert.ok(report[0]!.maxUvPixelResidual < 0.001);
  assert.deepEqual(elements(primitive, "POSITION"), beforePositions);
  const afterUV = elements(primitive, "TEXCOORD_0");
  const [width, height] = texture.getSize()!;
  assert.ok(width * height < 512 * 512 * 0.2);
  const packed = await sharp(texture.getImage()!).ensureAlpha().raw().toBuffer();
  let transparentSamples = 0;
  for (let triangle = 0; triangle < 2; triangle++)
    for (let i = 1; i < 8; i++)
      for (let j = 1; j < 8 - i; j++) {
        const weights = [i / 8, j / 8, 1 - (i + j) / 8];
        const sample = (uv: number[][], w: number, h: number) => {
          const point = [0, 0];
          for (let k = 0; k < 3; k++)
            for (let axis = 0; axis < 2; axis++)
              point[axis]! += uv[triangle * 3 + k]![axis]! * weights[k]!;
          return (Math.floor(point[1]! * h) * w + Math.floor(point[0]! * w)) * 4;
        };
        const a = sample(beforeUV, 512, 512),
          b = sample(afterUV, width, height);
        assert.deepEqual(packed.subarray(b, b + 4), pixels.subarray(a, a + 4));
        if (pixels[a + 3] === 0) transparentSamples++;
      }
  assert.ok(transparentSamples > 0);
  assert.deepEqual(
    JSON.parse(String(material.getExtras().source_ownership_derivative)).output_size,
    [width, height],
  );
});

test("physical alpha charts remain byte-identical and retain their vertex/index layout", async () => {
  const { doc, texture, primitive } = await fixture("MASK");
  const image = texture.getImage()!,
    positions = primitive.getAttribute("POSITION")!,
    indices = primitive.getIndices()!;
  assert.deepEqual(await packPreviewCharts(doc), []);
  assert.equal(texture.getImage(), image);
  assert.equal(primitive.getAttribute("POSITION"), positions);
  assert.equal(primitive.getIndices(), indices);
});

test("reused texture in a data slot prevents opaque chart relocation", async () => {
  const { doc, material, texture } = await fixture();
  material.setNormalTexture(texture);
  const original = texture.getImage();
  assert.deepEqual(await packPreviewCharts(doc), []);
  assert.equal(texture.getImage(), original);
});

test("chart relocation retains domains touching a repeating texture edge", async () => {
  const { doc, texture, primitive } = await fixture();
  primitive.getAttribute("TEXCOORD_0")!.setElement(0, [0, 0.12134]);
  const image = texture.getImage();
  assert.deepEqual(await packPreviewCharts(doc), []);
  assert.equal(texture.getImage(), image);
});

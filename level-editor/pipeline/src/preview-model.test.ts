import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { meshoptReadable } from "./meshopt-glb.ts";
import { KHRTextureTransform } from "@gltf-transform/extensions";
import { Document, NodeIO } from "@gltf-transform/core";
import {
  validatePreviewPolicy,
  cropPreviewTextures,
  occupiedTexels,
  resizePreviewImage,
  generatePreview,
  previewFingerprint,
  previewTextureSize,
} from "./preview-model.ts";
import sharp from "sharp";

test("preview texture edge follows source texels: /8, multiple of 16, clamped 32-512", () => {
  assert.equal(previewTextureSize(112 * 112), 32);
  assert.equal(previewTextureSize(848 * 848), 112);
  assert.equal(previewTextureSize(3184 * 3184), 400);
  assert.equal(previewTextureSize(2944 * 2176), 320);
  assert.equal(previewTextureSize(8192 * 8192), 512);
  assert.throws(() => previewTextureSize(0), /no texture/);
});

test("preview compression keeps both axes positive for thin texture strips", async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "preview-strips-"));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  for (const [width, height, expected, expectedEdge] of [
    [2090, 1, [512, 1], 512],
    [1, 1265, [1, 512], 512],
    [64, 64, [64, 64], 192],
  ] as const) {
    const doc = new Document();
    const buffer = doc.createBuffer();
    const image = await sharp({ create: { width, height, channels: 4, background: "#63884a" } })
      .png()
      .toBuffer();
    const texture = doc.createTexture().setImage(image).setMimeType("image/png");
    const material = doc.createMaterial().setBaseColorTexture(texture);
    const positions = doc
      .createAccessor()
      .setType("VEC3")
      .setArray(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]))
      .setBuffer(buffer);
    const uv = doc
      .createAccessor()
      .setType("VEC2")
      .setArray(new Float32Array([0, 0, 1, 0, 0, 1]))
      .setBuffer(buffer);
    const primitive = doc
      .createPrimitive()
      .setAttribute("POSITION", positions)
      .setAttribute("TEXCOORD_0", uv)
      .setMaterial(material);
    doc.createScene().addChild(doc.createNode().setMesh(doc.createMesh().addPrimitive(primitive)));
    const input = path.join(root, `${width}x${height}.glb`);
    await new NodeIO().write(input, doc);
    const original = await fs.readFile(input);
    const { bytes, edge } = await generatePreview(input);
    const output = await new NodeIO()
      .registerExtensions((await import("@gltf-transform/extensions")).ALL_EXTENSIONS)
      .registerDependencies({ "meshopt.decoder": (await import("meshoptimizer")).MeshoptDecoder })
      .readBinary(meshoptReadable(bytes));
    assert.equal(edge, expectedEdge);
    const actual = output.getRoot().listTextures();
    assert.equal(actual.length, 1);
    assert.deepEqual(actual[0]!.getSize(), expected);
    assert.equal(actual[0]!.getMimeType(), "image/avif");
    assert.deepEqual(await fs.readFile(input), original);
  }
});

test("internal generator returns deterministic meshopt preview bytes; standalone CLI is rejected", async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "preview-model-"));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const doc = new Document();
  const buffer = doc.createBuffer();
  const positions = doc
    .createAccessor()
    .setType("VEC3")
    .setArray(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]))
    .setBuffer(buffer);
  const indices = doc
    .createAccessor()
    .setType("SCALAR")
    .setArray(new Uint16Array([0, 1, 2]))
    .setBuffer(buffer);
  const primitive = doc.createPrimitive().setAttribute("POSITION", positions).setIndices(indices);
  doc.createScene().addChild(doc.createNode().setMesh(doc.createMesh().addPrimitive(primitive)));
  const input = path.join(root, "model.glb");
  await new NodeIO().write(input, doc);
  const run = promisify(execFile);
  const script = new URL("./preview-model.ts", import.meta.url).pathname;
  await assert.rejects(
    run(process.execPath, [script, input, path.join(root, "a.glb")]),
    /Internal module/,
  );
  const first = await generatePreview(input);
  const second = await generatePreview(input);
  assert.equal(first.edge, null);
  assert.deepEqual(first.bytes, second.bytes);
  const bytes = Buffer.from(first.bytes);
  assert.equal(bytes.toString("ascii", 0, 4), "glTF");
  const json = JSON.parse(bytes.toString("utf8", 20, 20 + bytes.readUInt32LE(12)));
  assert.ok(json.extensionsUsed.includes("KHR_meshopt_compression"));
  assert.equal((await generatePreview(input)).bytes.length, bytes.length);
  assert.equal(await previewFingerprint(), await previewFingerprint());
});

test("previews drop reveal-only nodes and keep covered nodes and empty part nodes", async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "preview-reveal-"));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const doc = new Document();
  const buffer = doc.createBuffer();
  const mesh = () => {
    const positions = doc
      .createAccessor()
      .setType("VEC3")
      .setArray(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]))
      .setBuffer(buffer);
    return doc.createMesh().addPrimitive(doc.createPrimitive().setAttribute("POSITION", positions));
  };
  const part = doc.createNode("building-001");
  part.addChild(
    doc
      .createNode("covered")
      .setMesh(mesh())
      .setExtras({ reveal_hide_when_applied: ["patch-000"] }),
  );
  part.addChild(
    doc
      .createNode("revealed")
      .setMesh(mesh())
      .setExtras({ reveal_show_when_applied: ["patch-000"] }),
  );
  doc
    .createScene()
    .addChild(doc.createNode("map").addChild(part))
    .addChild(doc.createNode("empty-part"));
  const input = path.join(root, "model.glb");
  await new NodeIO().write(input, doc);
  const { bytes } = await generatePreview(input);
  const result = await new NodeIO()
    .registerExtensions((await import("@gltf-transform/extensions")).ALL_EXTENSIONS)
    .registerDependencies({ "meshopt.decoder": (await import("meshoptimizer")).MeshoptDecoder })
    .readBinary(meshoptReadable(bytes));
  const names = result
    .getRoot()
    .listNodes()
    .map((node) => node.getName())
    .sort();
  assert.deepEqual(names, ["building-001", "covered", "empty-part", "map"]);
  assert.equal(result.getRoot().listMeshes().length, 1);
});

test("opaque ownership alpha preserves hidden RGB while physical alpha weights visible colors", async () => {
  const image = await sharp(Buffer.from([255, 0, 0, 0, 0, 0, 255, 255]), {
    raw: { width: 2, height: 1, channels: 4 },
  })
    .png()
    .toBuffer();
  const opaque = await sharp(await resizePreviewImage(image, 1, 1, false))
    .raw()
    .toBuffer();
  const physical = await sharp(await resizePreviewImage(image, 1, 1, true))
    .raw()
    .toBuffer();
  assert.ok(opaque[0]! > 80, "hidden red remains part of opaque RGB");
  assert.ok(physical[0]! < 10, "transparent red cannot bleed into physical cutout");
});

test("masked preview resizing retains thin cutouts when alphaTest coverage would disappear", async () => {
  const pixels = Buffer.alloc(64 * 64 * 4);
  for (let y = 0; y < 64; y++) for (let x = 0; x < 64; x++) {
    const i = (y * 64 + x) * 4;
    pixels[i] = 90; pixels[i + 1] = 160; pixels[i + 2] = 40;
    pixels[i + 3] = x % 8 === 0 ? 255 : 0;
  }
  const source = await sharp(pixels, { raw: { width: 64, height: 64, channels: 4 } }).png().toBuffer();
  const unsafe = await resizePreviewImage(source, 4, 4, true);
  assert.equal((await sharp(unsafe).metadata()).width, 4);
  const guarded = await resizePreviewImage(source, 4, 4, true, true, [0.5]);
  assert.equal((await sharp(guarded).metadata()).width, 64);
  assert.deepEqual(await sharp(guarded).raw().toBuffer(), pixels);
});

test("masked preview resizing still shrinks images with stable cutoff coverage", async () => {
  const pixels = Buffer.alloc(64 * 64 * 4, 255);
  for (let y = 0; y < 64; y++) for (let x = 32; x < 64; x++) pixels[(y * 64 + x) * 4 + 3] = 0;
  const source = await sharp(pixels, { raw: { width: 64, height: 64, channels: 4 } }).png().toBuffer();
  const guarded = await resizePreviewImage(source, 8, 8, true, true, [0.5]);
  assert.equal((await sharp(guarded).metadata()).width, 8);
});

test("preview crops unused atlas borders using a texture transform without editing UVs", async () => {
  const doc = new Document(),
    buffer = doc.createBuffer();
  const image = await sharp({
    create: { width: 512, height: 512, channels: 4, background: "green" },
  })
    .png()
    .toBuffer();
  const texture = doc.createTexture().setImage(image).setMimeType("image/png");
  const material = doc.createMaterial().setBaseColorTexture(texture);
  const coordinates = new Float32Array([0.25, 0.25, 0.5, 0.25, 0.25, 0.5]);
  const uv = doc.createAccessor().setType("VEC2").setArray(coordinates).setBuffer(buffer);
  doc
    .createMesh()
    .addPrimitive(doc.createPrimitive().setMaterial(material).setAttribute("TEXCOORD_0", uv));
  await cropPreviewTextures(doc);
  assert.deepEqual(texture.getSize(), [144, 144]);
  assert.deepEqual(uv.getArray(), coordinates);
  const transform = material.getBaseColorTextureInfo()!.getExtension<any>("KHR_texture_transform")!;
  assert.deepEqual(transform.getScale(), [512 / 144, 512 / 144]);
  assert.deepEqual(transform.getOffset(), [-120 / 144, -120 / 144]);
  const cropped = Buffer.from(texture.getImage()!);
  await cropPreviewTextures(doc);
  assert.deepEqual(texture.getImage(), cropped, "existing transforms are not cropped twice");
});

test("preview keeps tiled UV domains and source-atlas ownership mappings intact", async () => {
  for (const mixed of [false, true]) {
    const doc = new Document(),
      buffer = doc.createBuffer();
    const image = await sharp({
      create: { width: 512, height: 512, channels: 4, background: "green" },
    })
      .png()
      .toBuffer();
    const texture = doc.createTexture().setImage(image).setMimeType("image/png");
    const material = doc.createMaterial().setBaseColorTexture(texture);
    if (mixed) material.setExtras({ source_ownership_rgb_provenance: "mixed-observed-inferred" });
    const uv = doc
      .createAccessor()
      .setType("VEC2")
      .setArray(
        new Float32Array(
          mixed ? [0.25, 0.25, 0.5, 0.25, 0.25, 0.5] : [-0.1, 0.25, 0.5, 0.25, 0.25, 0.5],
        ),
      )
      .setBuffer(buffer);
    doc
      .createMesh()
      .addPrimitive(doc.createPrimitive().setMaterial(material).setAttribute("TEXCOORD_0", uv));
    await cropPreviewTextures(doc);
    assert.deepEqual(texture.getImage(), image);
    assert.equal(material.getBaseColorTextureInfo()!.getExtension("KHR_texture_transform"), null);
  }
});

test("preview filters color in linear light without gamma-transforming data textures", async () => {
  const image = await sharp(Buffer.from([0, 0, 0, 255, 255, 255]), {
    raw: { width: 2, height: 1, channels: 3 },
  })
    .png()
    .toBuffer();
  const color = await sharp(await resizePreviewImage(image, 1, 1, false, true))
    .raw()
    .toBuffer();
  const data = await sharp(await resizePreviewImage(image, 1, 1, false, false))
    .raw()
    .toBuffer();
  assert.ok(color[0]! > 175 && color[0]! < 195, "linear-light average encodes near sRGB188");
  assert.ok(data[0]! > 120 && data[0]! < 135, "data textures retain arithmetic midpoint");
});

async function fixture() {
  const doc = new Document(),
    buffer = doc.createBuffer();
  const texture = doc
    .createTexture()
    .setImage(
      await sharp({ create: { width: 512, height: 256, channels: 3, background: "white" } })
        .png()
        .toBuffer(),
    )
    .setMimeType("image/png");
  const material = doc.createMaterial().setBaseColorTexture(texture);
  const uv = doc
    .createAccessor()
    .setType("VEC2")
    .setArray(new Float32Array([0, 0, 0.5, 0, 0, 0.5]))
    .setBuffer(buffer);
  doc
    .createMesh()
    .addPrimitive(doc.createPrimitive().setMaterial(material).setAttribute("TEXCOORD_0", uv));
  return { doc, material, texture };
}
test("UV texel budget measures sampled triangle area and atlas transform", async () => {
  const { doc, material, texture } = await fixture();
  assert.equal(occupiedTexels(doc, texture), 16384);
  const ext = doc.createExtension(KHRTextureTransform);
  material
    .getBaseColorTextureInfo()!
    .setExtension("KHR_texture_transform", ext.createTransform().setScale([2, 3]));
  assert.equal(occupiedTexels(doc, texture), 98304);
});
test("UV texel budget counts shared color/emissive sampling once and excludes data maps", async () => {
  const { doc, material, texture } = await fixture();
  material.setEmissiveTexture(texture);
  assert.equal(occupiedTexels(doc, texture), 16384);
  material.setBaseColorTexture(null).setEmissiveTexture(null).setNormalTexture(texture);
  assert.equal(occupiedTexels(doc, texture), 0);
});

test("UV budget honors transform texCoord overrides and indexed geometry", async () => {
  const { doc, material, texture } = await fixture();
  const primitive = doc.getRoot().listMeshes()[0]!.listPrimitives()[0]!;
  const buffer = doc.getRoot().listBuffers()[0]!;
  primitive.setAttribute(
    "TEXCOORD_1",
    doc
      .createAccessor()
      .setType("VEC2")
      .setArray(new Float32Array([0, 0, 1, 0, 0, 1, 99, 99]))
      .setBuffer(buffer),
  );
  primitive.setIndices(
    doc
      .createAccessor()
      .setType("SCALAR")
      .setArray(new Uint16Array([0, 1, 2]))
      .setBuffer(buffer),
  );
  material
    .getBaseColorTextureInfo()!
    .setExtension(
      "KHR_texture_transform",
      doc.createExtension(KHRTextureTransform).createTransform().setTexCoord(1),
    );
  assert.equal(occupiedTexels(doc, texture), 65536);
});


test("forced preview texture edge reduces a thin cutout and keeps its coverage", async () => {
  assert.deepEqual(validatePreviewPolicy({ forced_texture_edge: 64 }), { forced_texture_edge: 64 });
  for (const value of [true, 8, 513, 64.5])
    assert.throws(() => validatePreviewPolicy({ forced_texture_edge: value as number }), /forced_texture_edge/);
  assert.notEqual(await previewFingerprint({ forced_texture_edge: 64 }), await previewFingerprint());
  // Scattered one- and two-texel leaves: averaging to a quarter size drops most alpha below the cutoff.
  const size = 128, pixels = Buffer.alloc(size * size * 4);
  let seed = 7;
  const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
  for (let i = 0; i < 1400; i++) {
    const x = Math.floor(random() * (size - 1)), y = Math.floor(random() * size);
    pixels.set([40, 120, 30, 255], (y * size + x) * 4);
    if (random() < 0.5) pixels.set([40, 120, 30, 255], (y * size + x + 1) * 4);
  }
  const image = await sharp(pixels, { raw: { width: size, height: size, channels: 4 } }).png().toBuffer();
  const coverage = async (bytes: Uint8Array) => {
    const alpha = await sharp(bytes).extractChannel("alpha").raw().toBuffer();
    let visible = 0;
    for (const value of alpha) if (value / 255 >= 0.5) visible++;
    return visible / alpha.length;
  };
  const guarded = await resizePreviewImage(image, 32, 32, true, true, [0.5]);
  assert.equal((await sharp(guarded).metadata()).width, size, "default guard keeps the source resolution");
  const forced = await resizePreviewImage(image, 32, 32, true, true, [0.5], true);
  assert.equal((await sharp(forced).metadata()).width, 32);
  const before = await coverage(image), after = await coverage(forced);
  assert.ok(Math.abs(after - before) < 0.03, `coverage ${before} -> ${after}`);
});

test("asset-local preview policy validates and has a distinct reproducible fingerprint", async () => {
  assert.deepEqual(validatePreviewPolicy(), {});
  assert.deepEqual(validatePreviewPolicy({ sampled_color_texels_min: 65536 }), { sampled_color_texels_min: 65536 });
  for (const value of [true, 0, 262145, 65536.5])
    assert.throws(() => validatePreviewPolicy({ sampled_color_texels_min: value as number }), /preview_policy/);
  assert.throws(() => validatePreviewPolicy({ unknown: 1 } as any), /preview_policy/);
  const base = await previewFingerprint();
  assert.equal(await previewFingerprint({}), base);
  const specific = await previewFingerprint({ sampled_color_texels_min: 65536 });
  assert.notEqual(specific, base);
  assert.equal(specific, await previewFingerprint({ sampled_color_texels_min: 65536 }));
  assert.notEqual(specific, await previewFingerprint({ sampled_color_texels_min: 32768 }));
});

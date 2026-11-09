import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { NodeIO } from "@gltf-transform/core";
import { KHRMaterialsUnlit } from "@gltf-transform/extensions";
import sharp from "sharp";
import {
  bakeCompactFoliageCutout,
  compactFoliageCovered,
  expandCompactFoliageGlb,
  measureCompactFoliageCutout,
  type AlphaImage,
} from "./compact-foliage-expand.ts";
import { parseGlb } from "./meshopt-glb.ts";
import { maskRecoveryTexturedMesh, maskRecoveryTextures } from "./mask-recovery-mesh.ts";
import { maskCoverage } from "./mask-roundtrip.ts";
import { rasterizeMaskGeometry } from "../../shared/src/compile-mask-geometry.ts";
import { parseCompactFoliageContract } from "../../shared/src/compact-foliage-contract.ts";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>;
const CUTOUT = { kind: "radial-smoothstep", inner: 0.6, outer: 1, threshold: 0.5 } as const;
const CONTRACT = {
  version: 1,
  kind: "sided-instanced-leaf",
  atlas: { index: 1 },
  ownership: "inferred",
  cutout: CUTOUT,
};
const MAP: AlphaImage = {
  width: 8,
  height: 8,
  alpha: Uint8Array.from({ length: 64 }, (_, i) => (((i % 8) * 3 + (i >> 3) * 5) % 7 < 5 ? 255 : 0)),
};
const sha = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");

function glb(json: Json, bin: Uint8Array): Uint8Array {
  const text = Buffer.from(JSON.stringify(json)),
    padded = Buffer.alloc(Math.ceil(text.length / 4) * 4, 32);
  text.copy(padded);
  const header = Buffer.alloc(20),
    binHeader = Buffer.alloc(8);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + padded.length + bin.length, 8);
  header.writeUInt32LE(padded.length, 12);
  header.writeUInt32LE(0x4e4f534a, 16);
  binHeader.writeUInt32LE(bin.length, 0);
  binHeader.writeUInt32LE(0x004e4942, 4);
  return Buffer.concat([header, padded, binHeader, bin]);
}

function accessorBytes(file: Uint8Array, index: number): Uint8Array {
  const { json, bin } = parseGlb(file);
  const accessor = json.accessors![index]!,
    view = json.bufferViews![accessor.bufferView!]!;
  return bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength);
}

/** Two crossed-card instances beside one ordinary wood triangle. */
async function fixture(mutate?: (json: Json, data: Record<string, Float32Array>) => void) {
  const rgba = Buffer.alloc(64 * 4, 200);
  for (let i = 0; i < 64; i++) rgba[i * 4 + 3] = MAP.alpha[i]!;
  const images = [
    await sharp(rgba, { raw: { width: 8, height: 8, channels: 4 } }).png().toBuffer(),
    await sharp(Buffer.alloc(4 * 4 * 4, 255), { raw: { width: 4, height: 4, channels: 4 } })
      .png()
      .toBuffer(),
  ];
  const half = Math.SQRT1_2;
  const data: Record<string, Float32Array> = {
    wood: new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]),
    position: new Float32Array([
      -0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0, 0, -0.5, -0.5, 0, -0.5, 0.5, 0, 0.5,
      0.5, 0, 0.5, -0.5, -0.5, 0, -0.5, -0.5, 0, 0.5, 0.5, 0, 0.5, 0.5, 0, -0.5,
    ]),
    uv: new Float32Array([0, 0, 1, 0, 1, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 1]),
    normal: new Float32Array([
      0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, -1, 0, 0, -1, 0, 0, -1, 0, 0, -1, 0, 0, 0, -1, 0, 0, -1,
      0, 0, -1, 0, 0, -1, 0,
    ]),
    plane: new Float32Array([0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2]),
    indices: new Float32Array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7, 8, 9, 10, 8, 10, 11]),
    translation: new Float32Array([16, 16, 0, 100, 16, 0]),
    // identity, then a quarter turn about Z
    rotation: new Float32Array([0, 0, 0, 1, 0, 0, half, half]),
    scale: new Float32Array([32, 32, 32, 16, 32, 8]),
  };
  for (let p = 0; p < 3; p++)
    for (const [s, side] of ["FRONT", "BACK"].entries())
      data[`_RLE_${side}${p}`] = new Float32Array([
        (p * 2 + s) / 8,
        0,
        0.125,
        0.25,
        (p * 2 + s) / 8,
        0.5,
        0.125,
        0.25,
      ]);
  const types: Record<string, string> = {
    wood: "VEC3",
    position: "VEC3",
    uv: "VEC2",
    normal: "VEC3",
    plane: "SCALAR",
    indices: "SCALAR",
    translation: "VEC3",
    rotation: "VEC4",
    scale: "VEC3",
  };
  const json: Json = {
    asset: { version: "2.0" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [
      { name: "Tree", children: [1, 2], extras: { asset_group: "tree" } },
      {
        name: "Tree wood 052",
        mesh: 0,
        translation: [0, 0, 5],
        extras: { source_node: "Tree wood 052", woodIdBase: 65536 },
      },
      {
        name: "Leaf clusters",
        mesh: 1,
        extras: { source_node: "Leaf clusters" },
        extensions: { EXT_mesh_gpu_instancing: { attributes: {} } },
      },
    ],
    meshes: [
      { primitives: [{ attributes: { POSITION: 0 }, material: 0 }] },
      {
        name: "leaf",
        primitives: [
          {
            mode: 4,
            attributes: { POSITION: 1, TEXCOORD_0: 2, NORMAL: 3, _RLEPLANE: 4 },
            indices: 5,
            material: 1,
          },
        ],
      },
    ],
    materials: [
      { name: "wood", extensions: { KHR_materials_unlit: {} } },
      {
        name: "leaf",
        pbrMetallicRoughness: { baseColorTexture: { index: 0, texCoord: 0 } },
        alphaMode: "MASK",
        alphaCutoff: 0.5,
        doubleSided: true,
        extras: { fullAssetRegion: "foliage-editable" },
        extensions: { KHR_materials_unlit: {}, RLE_compact_foliage: structuredClone(CONTRACT) },
      },
    ],
    samplers: [
      { magFilter: 9728, minFilter: 9728, wrapS: 33071, wrapT: 33071 },
      { magFilter: 9729, minFilter: 9729, wrapS: 33071, wrapT: 33071 },
    ],
    textures: [
      { sampler: 0, source: 0 },
      { sampler: 1, source: 1, name: "atlas" },
    ],
    images: [],
    accessors: [],
    bufferViews: [],
    buffers: [],
    extensionsUsed: ["KHR_materials_unlit", "RLE_compact_foliage", "EXT_mesh_gpu_instancing"],
    extensionsRequired: ["RLE_compact_foliage", "EXT_mesh_gpu_instancing"],
  };
  const names = Object.keys(data);
  const instancing = json.nodes[2].extensions.EXT_mesh_gpu_instancing.attributes;
  for (const [index, name] of names.entries())
    if (index >= 6) instancing[name.startsWith("_") ? name : name.toUpperCase()] = index;
  mutate?.(json, data);
  const parts: Buffer[] = [];
  let length = 0;
  const add = (bytes: Uint8Array) => {
    json.bufferViews.push({ buffer: 0, byteOffset: length, byteLength: bytes.length });
    const padded = Buffer.alloc(Math.ceil(bytes.length / 4) * 4);
    padded.set(bytes);
    parts.push(padded);
    length += padded.length;
    return json.bufferViews.length - 1;
  };
  for (const name of names) {
    const array = name === "indices" ? new Uint16Array(data[name]!) : data[name]!;
    const type = types[name] ?? "VEC4";
    json.accessors.push({
      bufferView: add(new Uint8Array(array.buffer, array.byteOffset, array.byteLength)),
      componentType: name === "indices" ? 5123 : 5126,
      count: array.length / { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }[type]!,
      type,
      ...(name === "wood" ? { min: [0, 0, 0], max: [1, 1, 0] } : {}),
    });
  }
  for (const image of images) json.images.push({ mimeType: "image/png", bufferView: add(image) });
  json.buffers.push({ byteLength: length });
  return glb(json, Buffer.concat(parts));
}

const read = (bytes: Uint8Array) =>
  new NodeIO().registerExtensions([KHRMaterialsUnlit]).readBinary(bytes);

test("expansion resolves instances, paired sides, charts, ownership and identity", async () => {
  const input = await fixture();
  // The stock reader refuses the compact file outright.
  await assert.rejects(read(input), /RLE_compact_foliage/);
  const { glb: output, report } = await expandCompactFoliageGlb(input, { cutoutScale: 4 });
  assert.equal(report.bytes, output.length);
  assert.deepEqual(
    [report.passthroughTriangles, report.renderEquivalentTriangles, report.outputTriangles],
    [1, 13, 25],
  );
  assert.deepEqual(report.nodes, [
    {
      node: 2,
      name: "Leaf clusters",
      material: 1,
      instances: 2,
      baseTriangles: 6,
      resolvedTriangles: 12,
      outputTriangles: 24,
    },
  ]);
  const { json } = parseGlb(output) as { json: Json };
  assert.equal(json.extensionsRequired, undefined);
  assert.deepEqual(json.extensionsUsed, ["KHR_materials_unlit"]);
  // Ordinary geometry and all node identity pass through.
  assert.equal(sha(accessorBytes(output, 0)), sha(accessorBytes(input, 0)));
  const before = parseGlb(input).json as Json;
  assert.deepEqual(json.nodes[0], before.nodes[0]);
  assert.deepEqual(json.nodes[1], before.nodes[1]);
  assert.deepEqual(json.meshes[0], before.meshes[0]);
  assert.deepEqual(json.materials[0], before.materials[0]);
  assert.deepEqual(json.nodes[2], {
    name: "Leaf clusters",
    mesh: 1,
    extras: { source_node: "Leaf clusters" },
  });

  const model = await read(output);
  const leaf = model
    .getRoot()
    .listNodes()
    .find((node) => node.getName() === "Leaf clusters")!;
  const [front, back] = leaf.getMesh()!.listPrimitives();
  assert.equal(leaf.getMesh()!.listPrimitives().length, 2);
  for (const [primitive, side] of [
    [front!, "front"],
    [back!, "back"],
  ] as const) {
    assert.equal(primitive.getExtras().compact_foliage_side, side);
    assert.equal(primitive.getAttribute("POSITION")!.getCount(), 24);
    assert.equal(primitive.getIndices()!.getCount(), 36);
    const color = primitive.getAttribute("COLOR_0")!;
    assert.equal(color.getElementSize(), 4);
    for (let i = 0; i < 24; i++) assert.deepEqual(color.getElement(i, []), [0, 0, 0, 1]);
  }
  // Second instance: scale (16, 32, 8), quarter turn about Z, move to (100, 16, 0).
  const position = front!.getAttribute("POSITION")!;
  const near = (actual: number[], expected: number[]) =>
    actual.forEach((value, i) => assert.ok(Math.abs(value - expected[i]!) < 1e-4, `${actual}`));
  near(position.getElement(0, []), [0, 0, 0]);
  near(position.getElement(2, []), [32, 32, 0]);
  near(position.getElement(12, []), [116, 8, 0]); // (-8, -16, 0) -> (16, -8, 0)
  near(position.getElement(12 + 5, []), [116, 16, 4]); // plane 1: (0, -16, 4)
  near(front!.getAttribute("NORMAL")!.getElement(12 + 4, []), [0, -1, 0]);
  near(back!.getAttribute("NORMAL")!.getElement(12 + 4, []), [0, 1, 0]);
  // Base-card UVs are shared; each side addresses its own atlas rectangle.
  assert.deepEqual(front!.getAttribute("TEXCOORD_0")!.getElement(14, []), [1, 1]);
  assert.equal(front!.getAttribute("TEXCOORD_0"), back!.getAttribute("TEXCOORD_0"));
  assert.equal(front!.getAttribute("POSITION"), back!.getAttribute("POSITION"));
  near(front!.getAttribute("TEXCOORD_1")!.getElement(2, []), [0.125, 0.25]);
  near(back!.getAttribute("TEXCOORD_1")!.getElement(2, []), [0.25, 0.25]);
  near(front!.getAttribute("TEXCOORD_1")!.getElement(12 + 8, []), [4 / 8, 0.5]);
  near(back!.getAttribute("TEXCOORD_1")!.getElement(12 + 10, []), [5 / 8 + 0.125, 0.75]);
  // The back face is the same triangle wound the other way.
  const corner = (primitive: typeof front, i: number) => primitive!.getIndices()!.getScalar(i);
  for (let t = 0; t < 36; t += 3)
    assert.deepEqual(
      [corner(back, t), corner(back, t + 2), corner(back, t + 1)],
      [corner(front, t), corner(front, t + 1), corner(front, t + 2)],
    );

  const material = front!.getMaterial()!;
  assert.equal(back!.getMaterial(), material);
  assert.equal(material.getAlphaMode(), "MASK");
  assert.equal(material.getAlphaCutoff(), 0.5);
  assert.equal(material.getDoubleSided(), false);
  assert.deepEqual(material.getEmissiveTexture()!.getSize(), [4, 4]);
  assert.deepEqual(material.getBaseColorTexture()!.getSize(), [32, 32]);
  assert.deepEqual(material.getBaseColorFactor(), [0, 0, 0, 1]);
  assert.equal(material.getEmissiveTextureInfo()!.getTexCoord(), 1);
  assert.equal(material.getBaseColorTextureInfo()!.getMagFilter(), 9728);
  const extras = material.getExtras() as Json;
  assert.equal(extras.fullAssetRegion, "foliage-editable");
  assert.equal(extras.foliage_physical_opacity, true);
  assert.equal(extras.opacity_semantics, "physical-coverage");
  assert.equal(extras.source_ownership_semantics, "separate-mask");
  assert.equal(extras.source_ownership_channel, "vertex-color-r");
  assert.equal(extras.source_ownership_backface, "inferred");
  assert.equal(extras.foliage_card_sides, "paired-one-sided");
  assert.deepEqual(
    parseCompactFoliageContract(extras.compact_foliage_expansion.contract),
    CONTRACT,
  );
});

test("compiler mask coverage of the expansion equals the shader cutout", async () => {
  const { glb: output } = await expandCompactFoliageGlb(await fixture(), { cutoutScale: 4 });
  const model = await read(output);
  const textures = await maskRecoveryTextures(model);
  const { triangles, alphaCoverage } = maskRecoveryTexturedMesh(
    model,
    "Leaf clusters",
    // Map pixels are (x, y - z); drop z so only the flat card has area.
    ([x, y]) => [x, y, 0],
    textures,
  );
  assert.equal(triangles.length, 24);
  const rules = {
    layer: 0,
    mask_type: 4,
    character_polyline: null,
    projectile_polyline: null,
    obstacle_indices: [],
  };
  // The first instance's flat card spans 32 x 32 pixels: one per baked texel.
  const expected = new Set<string>();
  for (let y = 0; y < 32; y++)
    for (let x = 0; x < 32; x++)
      if (compactFoliageCovered(MAP, "nearest", CUTOUT, (x + 0.5) / 32, (y + 0.5) / 32))
        expected.add(`${x},${y}`);
  assert.ok(expected.size > 100 && expected.size < 32 * 32 * 0.7);
  for (const cull of [false, true]) {
    const pixels = new Set(
      rasterizeMaskGeometry(triangles, rules, cull, alphaCoverage)
        .flatMap((mask) => [...maskCoverage(mask)])
        .filter((pixel) => Number(pixel.split(",")[0]) < 50),
    );
    assert.equal(pixels.size, expected.size, `culled=${cull}`);
    assert.ok([...expected].every((pixel) => pixels.has(pixel)));
  }
});

test("baked coverage converges on the contract and a bare oval does not", () => {
  const errors = [1, 2, 4, 8].map(
    (scale) =>
      measureCompactFoliageCutout(
        MAP,
        "linear",
        CUTOUT,
        bakeCompactFoliageCutout(MAP, "linear", CUTOUT, scale),
        512,
      ).relativeError,
  );
  for (let i = 1; i < errors.length; i++) assert.ok(errors[i]! < errors[i - 1]!, `${errors}`);
  assert.ok(errors[2]! < 0.1, `${errors}`);
  const oval = measureCompactFoliageCutout(
    MAP,
    "linear",
    CUTOUT,
    (u, v) => (u * 2 - 1) ** 2 + (v * 2 - 1) ** 2 <= 0.8,
    512,
  );
  assert.equal(oval.missingCoverage, 0);
  assert.ok(oval.relativeError > 0.2, `${oval.relativeError}`);
  assert.throws(() => bakeCompactFoliageCutout(MAP, "linear", CUTOUT, 0), /cutout scale/);
});

test("expansion fails closed on unknown contracts and malformed attributes", async () => {
  const leafMaterial = (json: Json) => json.materials[1];
  const instancing = (json: Json) => json.nodes[2].extensions.EXT_mesh_gpu_instancing.attributes;
  const cases: [RegExp, (json: Json, data: Record<string, Float32Array>) => void][] = [
    [/Unsupported compact foliage contract/, (j) => (leafMaterial(j).extensions.RLE_compact_foliage.version = 2)],
    [
      /Unsupported compact foliage contract/,
      (j) => (leafMaterial(j).extensions.RLE_compact_foliage.cutout.inner = 0.5),
    ],
    [
      /Invalid compact foliage contract fields/,
      (j) => (leafMaterial(j).extensions.RLE_compact_foliage.script = "x.js"),
    ],
    [/missing compact foliage atlas/, (j) => (leafMaterial(j).extensions.RLE_compact_foliage.atlas.index = 9)],
    [/invalid compact leaf physical material/, (j) => (leafMaterial(j).alphaMode = "BLEND")],
    [/invalid compact leaf physical material/, (j) => (leafMaterial(j).doubleSided = false)],
    [/unsupported field normalTexture/, (j) => (leafMaterial(j).normalTexture = { index: 0 })],
    [/must clamp/, (j) => (j.samplers[0].wrapS = 10497)],
    [/missing instance attribute _RLE_BACK1/, (j) => delete instancing(j)._RLE_BACK1],
    [/unsupported field _TINT/, (j) => (instancing(j)._TINT = instancing(j).SCALE)],
    [/must be float4/, (j) => (instancing(j)._RLE_FRONT0 = instancing(j).SCALE)],
    [/mismatched counts/, (j) => (j.__shortRotation = true)],
    [/outside its atlas/, (_, d) => (d._RLE_BACK2![4] = 0.95)],
    [/outside its atlas/, (_, d) => (d._RLE_FRONT1![2] = 0)],
    [/non-positive scale/, (_, d) => (d.scale![3] = -16)],
    [/unit quaternion/, (_, d) => (d.rotation![7] = 2)],
    [/non-finite/, (_, d) => (d.translation![1] = NaN)],
    [/invalid leaf plane number/, (_, d) => (d.plane![3] = 3)],
    [/spans more than one chart plane/, (_, d) => (d.plane![3] = 1)],
    [/outside the unit card/, (_, d) => (d.uv![2] = 1.5)],
    [/unsupported field _WIND/, (j) => (j.meshes[1].primitives[0].attributes._WIND = 4)],
    [/observed ownership/, (j) => (j.meshes[1].primitives[0].attributes.COLOR_0 = 3)],
    [/unsupported glTF extension KHR_texture_transform/, (j) => j.extensionsUsed.push("KHR_texture_transform")],
    [/mixes compact foliage and ordinary geometry/, (j) => (j.meshes[1].primitives[0].material = 0)],
    [/mixes compact foliage and ordinary geometry/, (j) => (j.meshes[0].primitives[0].material = 1)],
    [/shared between nodes/, (j) => (j.nodes[1].mesh = 1)],
    [/no instanced compact foliage/, (j) => delete j.nodes[2].extensions],
  ];
  for (const [expected, mutate] of cases)
    await assert.rejects(
      async () => {
        const input = await fixture((json, data) => {
          mutate(json, data);
        });
        const { json, bin } = parseGlb(input) as { json: Json; bin: Uint8Array };
        if (!json.__shortRotation) return expandCompactFoliageGlb(input);
        // Point ROTATION at a one-element accessor of the right type.
        delete json.__shortRotation;
        const rotation = json.nodes[2].extensions.EXT_mesh_gpu_instancing.attributes;
        json.accessors.push({ ...json.accessors[7], count: 1 });
        rotation.ROTATION = json.accessors.length - 1;
        return expandCompactFoliageGlb(glb(json, bin));
      },
      expected,
      String(expected),
    );
});

import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import sharp from "sharp";
import {
  exportCompactFoliageGlb,
  imageRgbSha256,
  type CompactFoliageExportOptions,
} from "./compact-foliage-export.ts";
import { decodeGlb, parseGlb } from "./meshopt-glb.ts";
import { parseCompactFoliageContract } from "../../shared/src/compact-foliage-contract.ts";
import { selectGlbScene } from "../../shared/src/glb-scene.ts";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>;
const sha = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");
const PAINTING = "b".repeat(64);
const WOOD_FRAME = [1, 0, 0, 0, 0, -3.029462689596585e-7, -0.9999999657714298, 0, 0, 0.9999999657714298, -3.029462689596585e-7, 0, 0, 0, 0, 1];

async function png(width: number, height: number, pixel: (i: number) => number[]) {
  const data = Buffer.alloc(width * height * 4);
  for (let i = 0; i < width * height; i++) data.set(pixel(i), i * 4);
  return sharp(data, { raw: { width, height, channels: 4 } }).png().toBuffer();
}

/** A minimal recipe bake: two wood meshes, one instanced leaf card set, one source patch. */
async function recipe(mutate: (json: Json, views: Uint8Array[]) => void = () => {}) {
  const views: Uint8Array[] = [];
  const json: Json = {
    asset: { version: "2.0" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [],
    meshes: [],
    materials: [],
    accessors: [],
    bufferViews: [],
    extensionsUsed: ["KHR_materials_unlit", "RLE_compact_foliage", "EXT_mesh_gpu_instancing"],
    extensionsRequired: ["RLE_compact_foliage", "EXT_mesh_gpu_instancing"],
  };
  const accessor = (data: Float32Array | Uint16Array, type: string, extra: Json = {}) => {
    views.push(new Uint8Array(data.buffer.slice(0)));
    json.bufferViews.push({ buffer: 0 });
    const size = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }[type]!;
    json.accessors.push({
      bufferView: views.length - 1,
      componentType: data instanceof Float32Array ? 5126 : 5123,
      count: data.length / size,
      type,
      ...extra,
    });
    return json.accessors.length - 1;
  };
  const image = async (bytes: Promise<Buffer>) => {
    views.push(new Uint8Array(await bytes));
    json.bufferViews.push({ buffer: 0 });
    return { mimeType: "image/png", bufferView: views.length - 1 };
  };
  json.images = [
    await image(png(2, 2, (i) => [90 + i, 60, 30, 255])), // protected wood A
    await image(png(4, 2, (i) => [10 * i, 200 - i, 7, 255])), // generated atlas
    await image(png(2, 2, (i) => [80, 50 + i, 20, 255])), // protected wood B
    await image(png(2, 2, (i) => [255, 255, 255, i === 0 ? 0 : 255])), // leaf coverage
    await image(png(2, 2, (i) => [200, 150 + i, 0, i === 3 ? 0 : 255])), // source patches
  ];
  json.samplers = [
    { magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 },
    { magFilter: 9729, minFilter: 9729, wrapS: 33071, wrapT: 33071 },
    { magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 },
    { magFilter: 9729, minFilter: 9987, wrapS: 33071, wrapT: 33071 },
    { magFilter: 9728, minFilter: 9728, wrapS: 33071, wrapT: 33071 },
  ];
  json.textures = json.images.map((_: unknown, i: number) => ({ sampler: i, source: i }));
  const unlit = (texture: number, extras: Json, more: Json = {}) => ({
    pbrMetallicRoughness: { metallicFactor: 0, roughnessFactor: 0.9, baseColorTexture: { index: texture, texCoord: 0 } },
    doubleSided: true,
    extras,
    extensions: { KHR_materials_unlit: {}, ...(more.extensions ?? {}) },
    ...(more.mask ? { alphaMode: "MASK", alphaCutoff: 0.5 } : {}),
  });
  const protectedExtras = { source_ownership_fill: "neutral", reprojection_source_sha256: PAINTING, fullAssetRegion: "wood-protected" };
  json.materials = [
    { ...unlit(0, protectedExtras), name: "wood A / owned" },
    unlit(1, { fullAssetRegion: "wood-editable", rleSampling: "linear" }),
    { ...unlit(2, protectedExtras), name: "wood B / owned" },
    unlit(1, { fullAssetRegion: "wood-editable", rleSampling: "linear" }),
    unlit(3, { fullAssetRegion: "foliage-editable", rleCompactKind: "sided-instanced-leaf" }, {
      mask: true,
      extensions: {
        RLE_compact_foliage: {
          version: 1,
          kind: "sided-instanced-leaf",
          atlas: { index: 1 },
          ownership: "inferred",
          cutout: { kind: "radial-smoothstep", inner: 0.6, outer: 1, threshold: 0.5 },
        },
      },
    }),
    { ...unlit(4, { fullAssetRegion: "source-patch-protected", rleSampling: "nearest" }, { mask: true }), name: "source" },
  ];
  const triangles = (count: number) => new Float32Array(count * 9).map((_, i) => (i * 7) % 5);
  const wood = (name: string, shown: number, hidden: number) => {
    const attributes = {
      POSITION: accessor(triangles(2), "VEC3"),
      TEXCOORD_0: accessor(new Float32Array(12).fill(0.5), "VEC2"),
      COLOR_0: accessor(new Float32Array(18).fill(1), "VEC3"),
    };
    json.meshes.push({
      primitives: [
        { mode: 4, attributes, indices: accessor(new Uint16Array([0, 1, 2]), "SCALAR"), material: shown },
        { mode: 4, attributes, indices: accessor(new Uint16Array([3, 4, 5]), "SCALAR"), material: hidden },
      ],
    });
    return { name: name.replaceAll(" ", "_"), extras: { name, woodIdBase: 1 }, matrix: WOOD_FRAME, mesh: json.meshes.length - 1 };
  };
  const card = new Float32Array([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0]);
  const chart = (x: number) => accessor(new Float32Array([x, 0, 0.25, 0.5, x, 0.5, 0.25, 0.5]), "VEC4");
  json.meshes.push({
    primitives: [
      {
        mode: 4,
        attributes: {
          POSITION: accessor(card, "VEC3"),
          TEXCOORD_0: accessor(new Float32Array([0, 0, 1, 0, 1, 1, 0, 1]), "VEC2"),
          _SAFEFILL: accessor(new Float32Array([1, 0]), "SCALAR"),
          _RLEPLANE: accessor(new Float32Array(4), "SCALAR"),
        },
        indices: accessor(new Uint16Array([0, 1, 2, 0, 2, 3]), "SCALAR"),
        material: 4,
      },
    ],
  });
  const leaf = {
    name: "leaves",
    mesh: 2,
    extensions: {
      EXT_mesh_gpu_instancing: {
        attributes: {
          TRANSLATION: accessor(new Float32Array([1, 2, 3, 4, 5, 6]), "VEC3"),
          ROTATION: accessor(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1]), "VEC4"),
          SCALE: accessor(new Float32Array([1, 1, 1, 2, 2, 2]), "VEC3"),
          _RLE_FRONT0: chart(0),
          _RLE_BACK0: chart(0.25),
          _RLE_FRONT1: chart(0.5),
          _RLE_BACK1: chart(0.75),
          _RLE_FRONT2: chart(0),
          _RLE_BACK2: chart(0.5),
        },
      },
    },
  };
  json.meshes.push({
    primitives: [
      {
        mode: 4,
        attributes: { POSITION: accessor(card, "VEC3"), TEXCOORD_0: accessor(new Float32Array(8).fill(0.25), "VEC2") },
        indices: accessor(new Uint16Array([0, 2, 1, 0, 3, 2]), "SCALAR"),
        material: 5,
      },
    ],
  });
  json.nodes = [
    { children: [1, 5] },
    { name: "recipe", children: [2, 3, 4] },
    wood("Tree / wood A", 0, 1),
    wood("Tree / wood B", 2, 3),
    leaf,
    { children: [6] },
    { name: "source", mesh: 3 },
  ];
  // The mesh indices above assume wood meshes come first.
  [json.meshes[0], json.meshes[1], json.meshes[2], json.meshes[3]] = [json.meshes[2], json.meshes[3], json.meshes[0], json.meshes[1]];
  json.nodes[2].mesh = 0;
  json.nodes[3].mesh = 1;
  mutate(json, views);
  let length = 0;
  const parts: Uint8Array[] = [];
  for (const [i, data] of views.entries()) {
    json.bufferViews[i].byteOffset = length;
    json.bufferViews[i].byteLength = data.length;
    parts.push(data, new Uint8Array((4 - (data.length % 4)) % 4));
    length += Math.ceil(data.length / 4) * 4;
  }
  json.buffers = [{ byteLength: length }];
  const text = Buffer.from(JSON.stringify(json)),
    padded = Buffer.alloc(Math.ceil(text.length / 4) * 4, 32);
  text.copy(padded);
  const header = Buffer.alloc(20),
    binHeader = Buffer.alloc(8);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + padded.length + length, 8);
  header.writeUInt32LE(padded.length, 12);
  header.writeUInt32LE(0x4e4f534a, 16);
  binHeader.writeUInt32LE(length, 0);
  binHeader.writeUInt32LE(0x004e4942, 4);
  return new Uint8Array(Buffer.concat([header, padded, binHeader, ...parts]));
}

const options = (): CompactFoliageExportOptions => ({
  assetId: "map-tree-01",
  groupName: "Tree",
  parts: [
    { node: "building-001", extras: { source_obstacle: 1, source_node: "building-001", part_name: "wood A", default_hidden: false }, wood: ["Tree / wood A"] },
    { node: "building-002", extras: { source_obstacle: 2, source_node: "building-002", part_name: "wood B", default_hidden: false }, wood: ["Tree / wood B"] },
  ],
  foliagePart: "building-001",
  nodeNames: { sourcePatches: "Tree / source patches", leaves: "Tree / leaf clusters" },
  materialNames: { sourcePatches: "Tree / source patches", leaves: "Tree / leaf clusters", hiddenWoodSuffix: "inferred hidden wood" },
  sourceSampling: "nearest-required",
  provenance: { generated: { texture_provenance: "generated" }, sourcePatches: { texture_provenance: "observed" } },
  dropAttributes: { leaves: ["_SAFEFILL"] },
});

const bytesOf = (json: Json, bin: Uint8Array, accessor: number) => {
  const view = json.bufferViews[json.accessors[accessor].bufferView];
  return bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength);
};
const imageBytes = (json: Json, bin: Uint8Array, texture: number) => {
  const view = json.bufferViews[json.images[json.textures[texture].extensions.EXT_texture_webp.source].bufferView];
  return bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength);
};

test("recipe bake becomes a published-contract compact asset", async () => {
  const input = await recipe();
  const source = parseGlb(input) as { json: Json; bin: Uint8Array };
  const { glb, receipt } = await exportCompactFoliageGlb(input, options());
  const { json, bin } = parseGlb(await decodeGlb(glb)) as { json: Json; bin: Uint8Array };

  // Hierarchy: default scene -> map -> asset group -> parts -> meshes.
  assert.deepEqual(json.scenes, [{ name: "default", nodes: [0] }]);
  assert.equal(json.nodes[0].name, "map");
  assert.deepEqual(json.nodes[0].rotation, [-Math.SQRT1_2, 0, 0, Math.SQRT1_2]);
  const group = json.nodes[json.nodes[0].children[0]];
  assert.deepEqual(group.extras, { asset_group: "map-tree-01" });
  assert.equal(group.matrix ?? group.rotation ?? group.translation ?? group.scale, undefined);
  const parts = group.children.map((index: number) => json.nodes[index]);
  assert.deepEqual(parts.map((part: Json) => part.name), ["building-001", "building-002"]);
  assert.deepEqual(parts[0].extras, options().parts[0]!.extras);
  const children = (part: Json) => part.children.map((index: number) => json.nodes[index]);
  assert.deepEqual(children(parts[0]).map((node: Json) => node.name), ["Tree / wood A", "Tree / source patches", "Tree / leaf clusters"]);
  assert.deepEqual(children(parts[1]).map((node: Json) => node.name), ["Tree / wood B"]);
  const [woodA, patches, leaves] = children(parts[0]);
  assert.equal(woodA.matrix, undefined);
  const below = [1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1];
  assert.deepEqual(patches.matrix, below);
  assert.deepEqual(leaves.matrix, below);

  // Region metadata read by the editor's existing display policies.
  const material = (node: Json, primitive = 0) => json.materials[json.meshes[node.mesh].primitives[primitive].material];
  assert.deepEqual(material(woodA).extras, { source_ownership_fill: "neutral", reprojection_source_sha256: PAINTING });
  const hidden = material(woodA, 1);
  assert.equal(hidden.name, "Tree / wood A / inferred hidden wood");
  assert.equal(hidden.alphaMode, undefined);
  assert.deepEqual(hidden.extras, {
    source_ownership_bake: true,
    source_ownership_fill: "synthesized",
    source_ownership_alpha: "one=observed,zero=inferred;material remains opaque",
    export_rgb_sampling: "linear-no-mipmap-required",
    projection_preserve: true,
    reprojection_source_sha256: PAINTING,
    texture_provenance: "generated",
  });
  const observed = material(patches);
  assert.deepEqual([observed.alphaMode, observed.alphaCutoff, observed.doubleSided], ["MASK", 0.5, true]);
  assert.equal(observed.extras.foliage_physical_opacity, true);
  assert.equal(observed.extras.foliage_observed, true);
  assert.equal(observed.extras.source_ownership_channel, "vertex-color-r");
  assert.equal(observed.extras.source_ownership_backface, undefined);
  assert.equal(observed.extras.export_rgb_sampling, "nearest-required");
  const leafMaterial = material(leaves);
  const contract = parseCompactFoliageContract(leafMaterial.extensions.RLE_compact_foliage);
  assert.equal(leafMaterial.extras.source_ownership_backface, "inferred");
  assert.equal(leafMaterial.extras.foliage_observed, false);
  for (const published of json.materials)
    for (const key of ["fullAssetRegion", "rleSampling", "rleCompactKind"]) assert.equal(published.extras[key], undefined);

  // Ownership attributes: observed patches 1, inferred leaves 0; recipe-only data dropped.
  const patch = json.meshes[patches.mesh].primitives[0],
    leaf = json.meshes[leaves.mesh].primitives[0];
  assert.deepEqual([...bytesOf(json, bin, patch.attributes.COLOR_0)], new Array(16).fill(255));
  assert.equal(json.accessors[patch.attributes.COLOR_0].normalized, true);
  assert.deepEqual([...new Float32Array(Uint8Array.from(bytesOf(json, bin, leaf.attributes.COLOR_0)).buffer)], [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]);
  assert.deepEqual(Object.keys(leaf.attributes).sort(), ["COLOR_0", "POSITION", "TEXCOORD_0", "_RLEPLANE"]);
  assert.deepEqual(receipt.dropped_attributes, [{ region: "foliage-editable", attribute: "_SAFEFILL", count: 2 }]);

  // Geometry and instance data are copied byte for byte.
  const before = source.json.nodes[4].extensions.EXT_mesh_gpu_instancing.attributes,
    after = leaves.extensions.EXT_mesh_gpu_instancing.attributes;
  assert.deepEqual(Object.keys(after).sort(), Object.keys(before).sort());
  for (const name of Object.keys(before))
    assert.equal(sha(bytesOf(json, bin, after[name])), sha(bytesOf(source.json, source.bin, before[name])), name);
  assert.equal(
    sha(bytesOf(json, bin, patch.attributes.POSITION)),
    sha(bytesOf(source.json, source.bin, source.json.meshes[3].primitives[0].attributes.POSITION)),
  );
  assert.equal(receipt.expanded_triangles, 2 + 2 + 2 + 2 * 2);

  // Atlas: RGB unchanged, alpha declares inferred ownership; coverage maps untouched.
  const atlas = await sharp(imageBytes(json, bin, contract.atlas.index)).raw().toBuffer({ resolveWithObject: true });
  assert.equal(atlas.info.channels, 4);
  for (let i = 3; i < atlas.data.length; i += 4) assert.equal(atlas.data[i], 0);
  const sourceImage = (index: number) => {
    const view = source.json.bufferViews[source.json.images[index].bufferView];
    return source.bin.subarray(view.byteOffset, view.byteOffset + view.byteLength);
  };
  assert.equal(await imageRgbSha256(imageBytes(json, bin, contract.atlas.index)), await imageRgbSha256(sourceImage(1)));
  const coverage = async (bytes: Uint8Array) => sha((await sharp(bytes).ensureAlpha().raw().toBuffer()) as Uint8Array);
  assert.equal(await coverage(imageBytes(json, bin, observed.pbrMetallicRoughness.baseColorTexture.index)), await coverage(sourceImage(4)));
  assert.deepEqual(json.samplers[observed.pbrMetallicRoughness.baseColorTexture.index], { magFilter: 9728, minFilter: 9728, wrapS: 33071, wrapT: 33071 });
  assert.equal(hidden.pbrMetallicRoughness.baseColorTexture.index, contract.atlas.index);

  assert.deepEqual(json.extensionsRequired, ["RLE_compact_foliage", "EXT_mesh_gpu_instancing", "EXT_texture_webp"]);
  assert.equal(receipt.output_sha256, sha(glb));
  // Deterministic: the same input and options give the same bytes.
  assert.equal(sha((await exportCompactFoliageGlb(input, options())).glb), receipt.output_sha256);
});

test("scene selection keeps the leaf atlas, instancing accessors and binary payload", async () => {
  const { glb } = await exportCompactFoliageGlb(await recipe(), options());
  const original = parseGlb(glb) as { json: Json; bin: Uint8Array };
  const buffer = glb.buffer.slice(glb.byteOffset, glb.byteOffset + glb.byteLength) as ArrayBuffer;
  for (const selected of [
    selectGlbScene(buffer, "default"),
    // The resource-resolving path a descriptor with pinned resources takes.
    selectGlbScene(buffer, "default", "3d-assets/map/map-tree-01/model.glb"),
  ]) {
    const { json, bin } = parseGlb(new Uint8Array(selected)) as { json: Json; bin: Uint8Array };
    assert.equal(sha(bin), sha(original.bin));
    for (const key of ["nodes", "meshes", "materials", "textures", "images", "samplers", "accessors", "bufferViews", "buffers", "extensionsUsed", "extensionsRequired"])
      assert.equal(JSON.stringify(json[key]), JSON.stringify(original.json[key]), key);
    assert.deepEqual(json.scenes, [{ name: "default", nodes: [0] }]);
  }
  assert.throws(() => selectGlbScene(buffer, "missing"), /exactly once/);
});

test("display-preference sampling omits the nearest lock", async () => {
  const { glb } = await exportCompactFoliageGlb(await recipe(), { ...options(), sourceSampling: "display-preference" });
  const { json } = parseGlb(glb) as { json: Json };
  const observed = json.materials.find((material: Json) => material.extras.foliage_observed === true);
  assert.equal(observed.extras.export_rgb_sampling, undefined);
});

test("unstated or contradictory recipe data is rejected", async () => {
  const rejects = async (mutate: (json: Json, views: Uint8Array[]) => void, pattern: RegExp, change: (o: CompactFoliageExportOptions) => void = () => {}) => {
    const selected = options();
    change(selected);
    await assert.rejects(async () => exportCompactFoliageGlb(await recipe(mutate), selected), pattern);
  };
  await rejects((json) => delete json.materials[1].extras.fullAssetRegion, /no known fullAssetRegion/);
  await rejects((json) => (json.materials[1].extras.fullAssetRegion = "bark"), /no known fullAssetRegion/);
  // A coloured COLOR_0 would tint unlit wood.
  await rejects((json, views) => {
    const view = json.accessors[json.meshes[0].primitives[0].attributes.COLOR_0].bufferView;
    views[view] = new Uint8Array(new Float32Array(18).fill(0.5).buffer);
  }, /non-white COLOR_0/);
  await rejects((json) => (json.nodes[4].translation = [1, 0, 0]), /leaf node has an unbaked recipe transform/);
  await rejects((json) => (json.nodes[2].matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]), /not in the map wrapper frame/);
  await rejects(() => {}, /unexpected attribute _SAFEFILL/, (o) => (o.dropAttributes.leaves = []));
  await rejects(() => {}, /to drop is absent/, (o) => o.dropAttributes.leaves.push("_OTHER"));
  await rejects(() => {}, /overrides contract field/, (o) => (o.provenance.generated.source_ownership_fill = "neutral"));
  await rejects(() => {}, /not assigned to a part/, (o) => (o.parts[1]!.wood = []));
  await rejects(() => {}, /unknown or reused wood/, (o) => (o.parts[1]!.wood = ["Tree / wood A"]));
  await rejects((json) => (json.materials[4].extensions.RLE_compact_foliage.version = 2), /Unsupported compact foliage contract/);
  await rejects((json) => (json.materials[5].alphaCutoff = 0.4), /MASK 0\.5 cutout/);
  await rejects((json) => delete json.materials[0].extras.reprojection_source_sha256, /does not pin its source painting/);
  await rejects((json) => (json.nodes[4].extensions.EXT_mesh_gpu_instancing.attributes._EXTRA = 0), /instance attributes differ/);
  await rejects((json, views) => {
    const chart = json.nodes[4].extensions.EXT_mesh_gpu_instancing.attributes._RLE_BACK1;
    views[json.accessors[chart].bufferView] = new Uint8Array(new Float32Array([0.9, 0, 0.25, 0.5, 0, 0, 0.25, 0.5]).buffer);
  }, /outside its atlas/);
  await rejects((json) => (json.animations = [{}]), /animated recipe exports/);
});

test("atlas alpha that already carries data is not overwritten", async () => {
  const input = await recipe();
  const { json, bin } = parseGlb(input) as { json: Json; bin: Uint8Array };
  const semi = await png(4, 2, (i) => [10 * i, 200 - i, 7, i ? 255 : 128]);
  const view = json.bufferViews[json.images[1].bufferView];
  // Rebuild with the replaced atlas payload appended.
  const offset = bin.length;
  view.byteOffset = offset;
  view.byteLength = semi.length;
  const body = Buffer.concat([bin, semi, Buffer.alloc((4 - (semi.length % 4)) % 4)]);
  json.buffers[0].byteLength = body.length;
  const text = Buffer.from(JSON.stringify(json)),
    padded = Buffer.alloc(Math.ceil(text.length / 4) * 4, 32);
  text.copy(padded);
  const header = Buffer.alloc(20),
    binHeader = Buffer.alloc(8);
  header.writeUInt32LE(0x46546c67, 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + padded.length + body.length, 8);
  header.writeUInt32LE(padded.length, 12);
  header.writeUInt32LE(0x4e4f534a, 16);
  binHeader.writeUInt32LE(body.length, 0);
  binHeader.writeUInt32LE(0x004e4942, 4);
  await assert.rejects(
    () => exportCompactFoliageGlb(new Uint8Array(Buffer.concat([header, padded, binHeader, body])), options()),
    /generated atlas alpha already carries data/,
  );
});

test("opt-in wood repack keeps the referenced texels and their bilinear neighbourhood", async () => {
  const W = 64,
    H = 48;
  const wood = await png(W, H, (i) => [i % W, Math.floor(i / W), (i * 7) % 251, 255]);
  const uvs = new Float32Array([0.1, 0.1, 0.3, 0.1, 0.1, 0.35, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]);
  const input = await recipe((json, views) => {
    views[json.images[0].bufferView] = new Uint8Array(wood);
    views[json.accessors[json.meshes[0].primitives[0].attributes.TEXCOORD_0].bufferView] = new Uint8Array(uvs.buffer.slice(0));
  });
  const plain = await exportCompactFoliageGlb(input, options());
  assert.equal(plain.receipt.wood_repack, undefined);
  const selected = { ...options(), woodTextures: { repack: { marginTexels: 2, alignTexels: 1 } } };
  const { glb, receipt } = await exportCompactFoliageGlb(input, selected);
  const { json, bin } = parseGlb(await decodeGlb(glb)) as { json: Json; bin: Uint8Array };
  // Wood A shrinks; wood B (2x2, nothing to gain) is reported as kept.
  assert.equal(receipt.wood_repack!.length, 1);
  const record = receipt.wood_repack![0]!;
  assert.deepEqual(record.before, [W, H]);
  assert.ok(record.after[0] * record.after[1] < (W * H) / 3);
  assert.ok(record.max_texel_coordinate_error < 1e-4);
  assert.deepEqual(receipt.wood_repack_kept!.map((k) => k.image), [2]);
  const woodMesh = json.meshes.find((mesh: Json) => mesh.name === "Tree / wood A");
  const material = json.materials[woodMesh.primitives[0].material];
  const texture = material.pbrMetallicRoughness.baseColorTexture.index;
  assert.deepEqual([json.samplers[texture].wrapS, json.samplers[texture].wrapT], [33071, 33071]);
  const packed = await sharp(imageBytes(json, bin, texture)).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  assert.deepEqual([packed.info.width, packed.info.height], record.after);
  const original = await sharp(wood).ensureAlpha().raw().toBuffer();
  const out = new Float32Array(Uint8Array.from(bytesOf(json, bin, woodMesh.primitives[0].attributes.TEXCOORD_0)).buffer);
  // Hidden-wood vertices keep their atlas coordinates.
  assert.deepEqual([...out.subarray(6)], [0.5, 0.5, 0.5, 0.5, 0.5, 0.5]);
  // Every bilinear tap inside the protected face reads the texels it read before.
  const [nw, nh] = record.after;
  for (const [a, b, c] of [[1, 0, 0], [0, 1, 0], [0, 0, 1], [0.4, 0.3, 0.3], [0.05, 0.9, 0.05]]) {
    const at = (uv: Float32Array, w: number, h: number) => [
      (a! * uv[0]! + b! * uv[2]! + c! * uv[4]!) * w,
      (a! * uv[1]! + b! * uv[3]! + c! * uv[5]!) * h,
    ];
    const [ox, oy] = at(uvs, W, H),
      [px, py] = at(out, nw, nh);
    assert.ok(Math.abs((ox! % 1) - (px! % 1)) < 1e-3 && Math.abs((oy! % 1) - (py! % 1)) < 1e-3);
    for (const dy of [0, 1])
      for (const dx of [0, 1]) {
        const sx = Math.floor(ox! - 0.5) + dx,
          sy = Math.floor(oy! - 0.5) + dy,
          tx = Math.floor(px! - 0.5) + dx,
          ty = Math.floor(py! - 0.5) + dy;
        assert.deepEqual(
          [...packed.data.subarray((ty * nw + tx) * 4, (ty * nw + tx) * 4 + 4)],
          [...original.subarray((sy * W + sx) * 4, (sy * W + sx) * 4 + 4)],
        );
      }
  }
  // Padding outside the islands is marked unowned.
  let padding = 0;
  for (let i = 3; i < packed.data.length; i += 4) if (packed.data[i] === 0) padding++;
  assert.ok(padding > 0 || nw * nh === record.referenced_texels_with_margin);
  // Deterministic.
  assert.equal(sha((await exportCompactFoliageGlb(input, selected)).glb), receipt.output_sha256);
  // Coordinates outside the unit square cannot be repacked.
  const outside = await recipe((json, views) => {
    views[json.images[0].bufferView] = new Uint8Array(wood);
    views[json.accessors[json.meshes[0].primitives[0].attributes.TEXCOORD_0].bufferView] = new Uint8Array(new Float32Array([0.1, 0.1, 1.3, 0.1, 0.1, 0.35, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]).buffer);
  });
  await assert.rejects(() => exportCompactFoliageGlb(outside, selected), /addressed outside \[0, 1\]/);
  await assert.rejects(() => exportCompactFoliageGlb(input, { ...options(), woodTextures: { repack: { marginTexels: 0, alignTexels: 1 } } }), /margin and alignment/);
});

test("native-projection wood, hidden-only wood meshes and undrawn leftovers", async () => {
  const frame = await png(2, 2, (i) => [40 + i, 30, 20, i === 3 ? 0 : 255]);
  const projected = (json: Json, views: Uint8Array[]) => {
    // Wood A's visible faces read one frame-sized native render instead of a bark atlas.
    views[json.images[0].bufferView] = new Uint8Array(frame);
    json.samplers[0] = { magFilter: 9729, minFilter: 9987, wrapS: 33071, wrapT: 33071 };
    json.materials[0].extras = { fullAssetRegion: "wood-native-projection", heavy_wood_projection: "native camera" };
  };
  const first = await exportCompactFoliageGlb(await recipe(projected), options());
  const one = parseGlb(await decodeGlb(first.glb)) as { json: Json; bin: Uint8Array };
  const visible = one.json.materials.find((m: Json) => m.extras.wood_texture_projection === "native-camera");
  assert.deepEqual(visible.extras, {
    heavy_wood_projection: "native camera",
    export_rgb_sampling: "nearest-required",
    source_ownership_fill: "synthesized",
    source_ownership_alpha: "one=observed,zero=inferred;material remains opaque",
    projection_preserve: true,
    wood_texture_projection: "native-camera",
  });
  assert.equal(visible.alphaMode, undefined);
  assert.deepEqual(one.json.samplers[visible.pbrMetallicRoughness.baseColorTexture.index], { magFilter: 9728, minFilter: 9728, wrapS: 33071, wrapT: 33071 });
  // Ownership alpha survives exactly.
  const texels = await sharp(imageBytes(one.json, one.bin, visible.pbrMetallicRoughness.baseColorTexture.index)).ensureAlpha().raw().toBuffer();
  assert.deepEqual([texels[3], texels[7], texels[11], texels[15]], [255, 255, 255, 0]);
  // Its hidden sibling takes the asset's only pinned painting (wood B's).
  const hiddenA = one.json.materials.find((m: Json) => m.name === "Tree / wood A / inferred hidden wood");
  assert.equal(hiddenA.extras.reprojection_source_sha256, PAINTING);
  assert.equal(first.receipt.dropped_unreferenced, undefined);

  // Wood B keeps only hidden faces; an undrawn mesh with its own image is left behind.
  const hiddenOnly = (json: Json, views: Uint8Array[]) => {
    projected(json, views);
    json.meshes[1].primitives.shift();
    json.meshes.push({ primitives: [{ mode: 4, attributes: { ...json.meshes[0].primitives[0].attributes }, indices: json.meshes[0].primitives[0].indices, material: 2 }] });
  };
  // Without any bark painting left, the projection image itself is the pin.
  const pinned = await exportCompactFoliageGlb(await recipe(hiddenOnly), options());
  const pinnedJson = (parseGlb(pinned.glb) as { json: Json }).json;
  const pinnedB = pinnedJson.meshes.find((mesh: Json) => mesh.name === "Tree / wood B");
  assert.equal(pinnedJson.materials[pinnedB.primitives[0].material].extras.reprojection_source_sha256, sha(new Uint8Array(frame)));
  // The kit's tagging (protected + required nearest sampling) selects the same role.
  const kit = await exportCompactFoliageGlb(await recipe((json, views) => {
    projected(json, views);
    json.materials[0].extras = { fullAssetRegion: "wood-protected", export_rgb_sampling: "nearest-required", heavy_wood_projection_texture_sha256: sha(new Uint8Array(frame)) };
  }), options());
  assert.ok((parseGlb(kit.glb) as { json: Json }).json.materials.some((m: Json) => m.extras.wood_texture_projection === "native-camera"));
  await assert.rejects(async () => exportCompactFoliageGlb(await recipe((json, views) => {
    projected(json, views);
    json.materials[0].extras.heavy_wood_projection_texture_sha256 = "d".repeat(64);
  }), options()), /states another texture hash/);
  const second = await exportCompactFoliageGlb(await recipe(hiddenOnly), { ...options(), sourcePaintingSha256: "c".repeat(64) });
  assert.deepEqual(second.receipt.dropped_unreferenced, { meshes: 1, materials: 1, textures: 1, images: 1, samplers: 1 });
  const two = parseGlb(await decodeGlb(second.glb)) as { json: Json; bin: Uint8Array };
  assert.equal(two.json.images.length, 4);
  assert.equal(two.json.meshes.length, 4);
  const woodB = two.json.meshes.find((mesh: Json) => mesh.name === "Tree / wood B");
  assert.equal(woodB.primitives.length, 1);
  assert.equal(two.json.materials[woodB.primitives[0].material].extras.reprojection_source_sha256, "c".repeat(64));
  // The leaf contract still addresses the generated atlas after renumbering.
  const leaf = two.json.materials.find((m: Json) => m.extensions.RLE_compact_foliage);
  const atlas = await sharp(imageBytes(two.json, two.bin, parseCompactFoliageContract(leaf.extensions.RLE_compact_foliage).atlas.index)).metadata();
  assert.deepEqual([atlas.width, atlas.height], [4, 2]);

  // Contradictions and wrapped projections are rejected.
  await assert.rejects(async () => exportCompactFoliageGlb(await recipe((json, views) => { projected(json, views); json.materials[0].extras.export_rgb_sampling = "linear-no-mipmap-required"; }), options()), /contradicts export_rgb_sampling/);
  await assert.rejects(async () => exportCompactFoliageGlb(await recipe((json, views) => { projected(json, views); json.samplers[0].wrapS = 10497; }), options()), /must clamp/);
  await assert.rejects(async () => exportCompactFoliageGlb(await recipe((json, views) => {
    projected(json, views);
    views[json.accessors[json.meshes[0].primitives[0].attributes.TEXCOORD_0].bufferView] = new Uint8Array(new Float32Array(12).fill(1.5).buffer);
  }), options()), /outside the native frame/);
});

test("a recipe without source patches exports an entirely inferred crown", async () => {
  // The kit leaves the material, the mesh and the node out altogether.
  const noSource = (json: Json) => {
    json.nodes[0].children = [1];
  };
  const { glb, receipt } = await exportCompactFoliageGlb(await recipe(noSource), options());
  const { json } = parseGlb(await decodeGlb(glb)) as { json: Json; bin: Uint8Array };
  assert.equal(receipt.source_patches, "none");
  assert.ok(!receipt.nodes.some((node) => node.region === "source-patch-protected"));
  assert.ok(!receipt.images.some((image) => image.role === "source-patches"));
  assert.ok(!json.nodes.some((node: Json) => node.name === "Tree / source patches"));
  assert.ok(!json.materials.some((material: Json) => material.extras?.foliage_observed === true));
  const leaves = json.nodes.find((node: Json) => node.name === "Tree / leaf clusters");
  assert.equal(json.accessors[leaves.extensions.EXT_mesh_gpu_instancing.attributes.TRANSLATION].count, 2);
  // With patches the receipt says nothing, and a node without its material is still refused.
  assert.equal((await exportCompactFoliageGlb(await recipe(), options())).receipt.source_patches, undefined);
  await assert.rejects(async () => exportCompactFoliageGlb(await recipe((j) => (j.materials[5].extras.fullAssetRegion = "wood-editable")), options()));
});

/** Opt-in back-fill: a copy of the leaf material and one more instanced node sharing the card geometry. */
const withBackFill = (json: Json, views: Uint8Array[]) => {
  const floatAccessor = (data: Float32Array, type: string) => {
    views.push(new Uint8Array(data.buffer.slice(0)));
    json.bufferViews.push({ buffer: 0 });
    json.accessors.push({ bufferView: views.length - 1, componentType: 5126, count: data.length / { VEC3: 3, VEC4: 4 }[type]!, type });
    return json.accessors.length - 1;
  };
  json.materials.push({ ...structuredClone(json.materials[4]), extras: { ...json.materials[4].extras, fullAssetRegion: "foliage-backfill" } });
  json.meshes.push({ primitives: [{ ...structuredClone(json.meshes[2].primitives[0]), material: json.materials.length - 1 }] });
  const chart = new Float32Array([0.25, 0, 0.25, 0.5, 0.5, 0.5, 0.25, 0.5, 0, 0.5, 0.25, 0.5]);
  const attributes: Json = {
    TRANSLATION: floatAccessor(new Float32Array([7, 8, 9, 1, 1, 1, 2, 2, 2]), "VEC3"),
    ROTATION: floatAccessor(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]), "VEC4"),
    SCALE: floatAccessor(new Float32Array([1, 1, 1, 1, 1, 1, 3, 3, 3]), "VEC3"),
  };
  for (const name of ["_RLE_FRONT0", "_RLE_BACK0", "_RLE_FRONT1", "_RLE_BACK1", "_RLE_FRONT2", "_RLE_BACK2"])
    attributes[name] = floatAccessor(chart, "VEC4");
  json.nodes.push({ name: "back-fill", mesh: json.meshes.length - 1, extensions: { EXT_mesh_gpu_instancing: { attributes } } });
  json.nodes[1].children.push(json.nodes.length - 1);
};
const NATIVE: [number, number, number] = [0, -Math.sin((35 * Math.PI) / 180), -Math.cos((35 * Math.PI) / 180)];
const fadeOptions = (): CompactFoliageExportOptions => ({
  ...options(),
  viewFade: { nativeDirection: NATIVE, band: { start: 8, end: 25 }, nodeName: "Tree / back-fill", materialName: "Tree / back-fill" },
});

test("opt-in view fade: shell and back-fill carry one fade; everything else is the plain export", async () => {
  const plain = await exportCompactFoliageGlb(await recipe(), options());
  const faded = await exportCompactFoliageGlb(await recipe(withBackFill), fadeOptions());
  const a = parseGlb(await decodeGlb(plain.glb)) as { json: Json; bin: Uint8Array };
  const b = parseGlb(await decodeGlb(faded.glb)) as { json: Json; bin: Uint8Array };
  const fade = { version: 1, nativeDirection: NATIVE, band: { kind: "view-angle-smoothstep-deg", start: 8, end: 25 }, dither: "bayer4x4-screen" };
  // Back-fill is appended last: every earlier node, material, accessor and buffer view is unchanged.
  assert.equal(b.json.materials.length, a.json.materials.length + 1);
  for (const key of ["accessors", "bufferViews", "images", "textures", "samplers"])
    assert.equal(JSON.stringify(b.json[key].slice(0, a.json[key].length)), JSON.stringify(a.json[key]), key);
  assert.equal(sha(b.bin.subarray(0, a.bin.length)), sha(a.bin));
  assert.deepEqual(b.json.extensionsRequired, a.json.extensionsRequired);
  const shell = b.json.materials.find((m: Json) => m.extras.foliage_observed === true);
  assert.deepEqual(shell.extensions.RLE_compact_foliage, { version: 1, kind: "observed-shell", ownership: "observed", viewFade: { ...fade, role: "shell" } });
  assert.equal(shell.extras.compact_foliage_view_fade, "shell");
  // Removing the opt-in fields restores the plain shell material exactly.
  const restored = structuredClone(shell);
  delete restored.extensions.RLE_compact_foliage;
  delete restored.extras.compact_foliage_view_fade;
  assert.equal(JSON.stringify(restored), JSON.stringify(a.json.materials.find((m: Json) => m.extras.foliage_observed === true)));
  const backFill = b.json.materials.at(-1);
  assert.equal(backFill.name, "Tree / back-fill");
  assert.equal(backFill.extras.compact_foliage_view_fade, "back-fill");
  assert.deepEqual(backFill.extensions.RLE_compact_foliage.viewFade, { ...fade, role: "back-fill" });
  const leaves = b.json.materials.find((m: Json) => m.name === "Tree / leaf clusters");
  assert.equal(leaves.extensions.RLE_compact_foliage.viewFade, undefined);
  // Same atlas and base map, shared card geometry and ownership; own instance data.
  assert.equal(backFill.extensions.RLE_compact_foliage.atlas.index, leaves.extensions.RLE_compact_foliage.atlas.index);
  assert.equal(backFill.pbrMetallicRoughness.baseColorTexture.index, leaves.pbrMetallicRoughness.baseColorTexture.index);
  const node = (name: string) => b.json.nodes.find((n: Json) => n.name === name);
  const [lp, bp] = [node("Tree / leaf clusters"), node("Tree / back-fill")].map((n) => b.json.meshes[n.mesh].primitives[0]);
  assert.deepEqual(bp.attributes, lp.attributes);
  assert.equal(bp.indices, lp.indices);
  assert.equal(b.json.accessors[node("Tree / back-fill").extensions.EXT_mesh_gpu_instancing.attributes.TRANSLATION].count, 3);
  assert.deepEqual(faded.receipt.view_fade, { fade, back_fill_instances: 3, back_fill_material: 6 });
  assert.equal(faded.receipt.expanded_triangles, plain.receipt.expanded_triangles + 3 * 2);
  assert.equal(plain.receipt.view_fade, undefined);
});

test("view fade is all-or-nothing and validated", async () => {
  const rejects = async (mutate: (json: Json, views: Uint8Array[]) => void, selected: CompactFoliageExportOptions, pattern: RegExp) =>
    assert.rejects(async () => exportCompactFoliageGlb(await recipe(mutate), selected), pattern);
  await rejects(withBackFill, options(), /back-fill needs the viewFade option/);
  await rejects(() => {}, fadeOptions(), /viewFade needs a foliage-backfill node/);
  await rejects((json, views) => {
    withBackFill(json, views);
    json.nodes[0].children = [1];
  }, fadeOptions(), /viewFade needs source patches/);
  for (const change of [
    (o: CompactFoliageExportOptions) => (o.viewFade!.nativeDirection = [0, -1, -1]),
    (o: CompactFoliageExportOptions) => (o.viewFade!.band = { start: 0, end: 25 }),
    (o: CompactFoliageExportOptions) => (o.viewFade!.band = { start: 25, end: 8 }),
    (o: CompactFoliageExportOptions) => (o.viewFade!.band = { start: 8, end: Number.NaN }),
  ]) {
    const selected = fadeOptions();
    change(selected);
    await rejects(withBackFill, selected, /Unsupported compact foliage view fade/);
  }
  await rejects((json, views) => {
    withBackFill(json, views);
    json.materials.at(-1).pbrMetallicRoughness.baseColorTexture.index = 3 - 0;
    json.materials.at(-1).extensions.RLE_compact_foliage.atlas.index = 4;
  }, fadeOptions(), /same atlas/);
  await rejects((json, views) => {
    withBackFill(json, views);
    json.materials[4].extensions.RLE_compact_foliage.viewFade = { version: 1, role: "back-fill", nativeDirection: NATIVE, band: { kind: "view-angle-smoothstep-deg", start: 8, end: 25 }, dither: "bayer4x4-screen" };
  }, fadeOptions(), /leaves must not carry a view fade/);
  await rejects((json, views) => {
    withBackFill(json, views);
    delete json.nodes.at(-1).extensions;
  }, fadeOptions(), /back-fill must be exactly one instanced/);
});

test("compiler expansion of a view-faded export equals the plain export's expansion", async () => {
  const { expandCompactFoliageGlb } = await import("./compact-foliage-expand.ts");
  const plain = await expandCompactFoliageGlb((await exportCompactFoliageGlb(await recipe(), options())).glb);
  const faded = await expandCompactFoliageGlb((await exportCompactFoliageGlb(await recipe(withBackFill), fadeOptions())).glb);
  assert.equal(sha(faded.glb), sha(plain.glb));
  assert.deepEqual(faded.report.viewFade, { shellMaterials: [5], droppedBackFill: [{ name: "Tree / back-fill", material: 6, instances: 3 }] });
  const { viewFade, ...rest } = faded.report;
  assert.ok(viewFade);
  assert.deepEqual(rest, plain.report);
});

test("compiler expansion fails closed on an incomplete or inconsistent hand-over", async () => {
  const { expandCompactFoliageGlb } = await import("./compact-foliage-expand.ts");
  const faded = parseGlb(await decodeGlb((await exportCompactFoliageGlb(await recipe(withBackFill), fadeOptions())).glb)) as { json: Json; bin: Uint8Array };
  const write = (json: Json) => {
    const text = Buffer.from(JSON.stringify(json)), padded = Buffer.alloc(Math.ceil(text.length / 4) * 4, 32), header = Buffer.alloc(20), binHeader = Buffer.alloc(8);
    text.copy(padded);
    header.writeUInt32LE(0x46546c67, 0); header.writeUInt32LE(2, 4); header.writeUInt32LE(28 + padded.length + faded.bin.length, 8); header.writeUInt32LE(padded.length, 12); header.writeUInt32LE(0x4e4f534a, 16);
    binHeader.writeUInt32LE(faded.bin.length, 0); binHeader.writeUInt32LE(0x004e4942, 4);
    return new Uint8Array(Buffer.concat([header, padded, binHeader, faded.bin]));
  };
  const rejects = (change: (json: Json) => void, pattern: RegExp) => {
    const json = structuredClone(faded.json);
    change(json);
    return assert.rejects(() => expandCompactFoliageGlb(write(json)), pattern);
  };
  const shell = (json: Json) => json.materials.find((m: Json) => m.extras.foliage_observed === true);
  await rejects((json) => delete shell(json).extensions.RLE_compact_foliage, /needs a shell and back-fill/);
  await rejects((json) => (shell(json).extensions.RLE_compact_foliage.viewFade.band.end = 30), /one native camera and band/);
  await rejects((json) => (shell(json).extensions.RLE_compact_foliage.viewFade.role = "back-fill"), /fade as the shell/);
  await rejects((json) => (shell(json).extensions.RLE_compact_foliage.ownership = "inferred"), /shell contract/);
  await rejects((json) => (shell(json).extras.compact_foliage_view_fade = "back-fill"), /contradicts its role/);
});

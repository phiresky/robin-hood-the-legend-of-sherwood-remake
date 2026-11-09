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

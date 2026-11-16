import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { selectNativeComponentRole, type NativeComponentManifest } from "./native-component-roles.ts";

const sha = "a".repeat(64), owner = { kind: "map-animation", index: 5 };
function fixture() {
  const root = new THREE.Group(), crown = new THREE.Group();
  const wood = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  const front = new THREE.Mesh(new THREE.PlaneGeometry(), new THREE.MeshBasicMaterial());
  const back = front.clone();
  crown.add(front, back); wood.add(crown); root.add(wood);
  wood.position.set(2, 3, 4); front.position.set(5, 6, 7);
  root.updateMatrixWorld(true);
  const associations = new Map<THREE.Object3D, { nodes?: number }>([[wood, { nodes: 2 }], [crown, { nodes: 7 }]]);
  const manifest: NativeComponentManifest = { version: 1, model_sha256: sha, owner,
    components: [{ node: 2, role: "static-receiver" }, { node: 7, role: "source-owner" }] };
  return { root, wood, front, back, associations, manifest };
}
test("component selection preserves physical data and transforms, including descendants and multiple primitives", () => {
  const f = fixture(), position = f.front.geometry.getAttribute("position").array.slice();
  const matrix = f.front.matrixWorld.clone(), material = f.front.material, geometry = f.front.geometry;
  const result = selectNativeComponentRole(f.root, f.associations, f.manifest, sha, owner, "source-owner");
  assert.deepEqual(result.selectedNodes, [7]); assert.deepEqual(result.excludedNodes, [2]);
  assert.equal(f.wood.layers.mask, 0); assert.equal(f.wood.visible, true);
  assert.equal(f.front.layers.mask, 1); assert.equal(f.back.layers.mask, 1);
  f.root.updateMatrixWorld(true); assert.deepEqual(f.front.matrixWorld, matrix);
  assert.equal(f.front.material, material); assert.equal(f.front.geometry, geometry);
  assert.deepEqual(f.front.geometry.getAttribute("position").array, position);
  result.restore(); assert.equal(f.wood.layers.mask, 1);
  const inverse = selectNativeComponentRole(f.root, f.associations, f.manifest, sha, owner, "static-receiver");
  assert.equal(f.wood.layers.mask, 1); assert.equal(f.front.layers.mask, 0); assert.equal(f.back.layers.mask, 0);
  inverse.restore(); assert.equal(f.front.layers.mask, 1); assert.equal(f.back.layers.mask, 1);
});
test("role manifest rejects incomplete, duplicate, unknown, invalid and mismatched assignments before mutation", () => {
  const mutations: ((m: NativeComponentManifest) => void)[] = [
    m => { m.components.pop(); },
    m => { m.components.push({ ...m.components[0]! }); },
    m => { m.components.push({ node: 99, role: "source-owner" }); },
    m => { m.components[0]!.node = -1; },
    m => { m.components[0]!.role = "native-alpha" as never; },
    m => { m.model_sha256 = "b".repeat(64); },
    m => { m.owner = { kind: "map-animation", index: 6 }; },
    m => { m.components.forEach(row => row.role = "static-receiver"); },
  ];
  for (const mutate of mutations) {
    const f = fixture(); mutate(f.manifest);
    assert.throws(() => selectNativeComponentRole(f.root, f.associations, f.manifest, sha, owner, "source-owner"));
    assert.equal(f.wood.layers.mask, 1); assert.equal(f.front.layers.mask, 1); assert.equal(f.back.layers.mask, 1);
  }
});
test("unassociated mesh and nonmesh-only assignment are rejected", () => {
  const f = fixture(); f.associations.delete(f.wood);
  assert.throws(() => selectNativeComponentRole(f.root, f.associations, f.manifest, sha, owner, "source-owner"));
  const empty = new THREE.Group();
  assert.throws(() => selectNativeComponentRole(empty, new Map(), f.manifest, sha, owner, "source-owner"));
});

test("actual GLB loader maps a multi-primitive mesh node to one exhaustive role", async () => {
  const { GLTFLoader } = await import("three/examples/jsm/loaders/GLTFLoader.js");
  const binary = Buffer.from(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]).buffer);
  const document = { asset: { version: "2.0" }, scene: 0, scenes: [{ nodes: [0, 1] }],
    nodes: [{ mesh: 0 }, { mesh: 1 }], meshes: [
      { primitives: [{ attributes: { POSITION: 0 } }] },
      { primitives: [{ attributes: { POSITION: 0 } }, { attributes: { POSITION: 0 } }] },
    ], buffers: [{ byteLength: binary.length }], bufferViews: [{ buffer: 0, byteLength: binary.length }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: "VEC3", min: [0, 0, 0], max: [1, 1, 0] }] };
  const json = Buffer.from(JSON.stringify(document));
  const jsonBytes = Buffer.alloc(Math.ceil(json.length / 4) * 4, 32); json.copy(jsonBytes);
  const glb = Buffer.alloc(12 + 8 + jsonBytes.length + 8 + binary.length);
  glb.writeUInt32LE(0x46546c67, 0); glb.writeUInt32LE(2, 4); glb.writeUInt32LE(glb.length, 8);
  glb.writeUInt32LE(jsonBytes.length, 12); glb.writeUInt32LE(0x4e4f534a, 16); jsonBytes.copy(glb, 20);
  const start = 20 + jsonBytes.length; glb.writeUInt32LE(binary.length, start);
  glb.writeUInt32LE(0x004e4942, start + 4); binary.copy(glb, start + 8);
  const loaded = await new GLTFLoader().parseAsync(new Uint8Array(glb).buffer, "");
  const manifest: NativeComponentManifest = { version: 1, model_sha256: sha, owner,
    components: [{ node: 0, role: "static-receiver" }, { node: 1, role: "source-owner" }] };
  const selection = selectNativeComponentRole(loaded.scene, loaded.parser.associations, manifest, sha, owner, "source-owner");
  let selected = 0, excluded = 0;
  loaded.scene.traverse(node => { if (node instanceof THREE.Mesh) { if (node.layers.mask) selected++; else excluded++; } });
  assert.equal(selected, 2); assert.equal(excluded, 1); assert.deepEqual(selection.selectedNodes, [1]);
  selection.restore();
});

import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { createGltfLoader } from "./gltf-loader.ts";
import { verifyNativeExtractionGeometry } from "./native-extraction-geometry.ts";

/** One instanced triangle with an application attribute, as compact foliage clusters are stored. */
function instancedGlb() {
  const positions = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]);
  const planes = new Float32Array([0, 1, 2]);
  const translations = new Float32Array([0, 0, 0, 5, 0, 0]);
  const parts = [positions, planes, translations].map((a) => Buffer.from(a.buffer));
  const offsets = [0, parts[0]!.length, parts[0]!.length + parts[1]!.length];
  const binary = Buffer.concat(parts);
  const json = {
    asset: { version: "2.0" },
    extensionsUsed: ["EXT_mesh_gpu_instancing"],
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ name: "Leaf clusters", mesh: 0, extensions: { EXT_mesh_gpu_instancing: { attributes: { TRANSLATION: 2 } } } }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, _RLEPLANE: 1 } }] }],
    buffers: [{ byteLength: binary.length }],
    bufferViews: parts.map((p, i) => ({ buffer: 0, byteOffset: offsets[i], byteLength: p.length })),
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: "VEC3", min: [0, 0, 0], max: [1, 1, 0] },
      { bufferView: 1, componentType: 5126, count: 3, type: "SCALAR" },
      { bufferView: 2, componentType: 5126, count: 2, type: "VEC3" },
    ],
  };
  const text = Buffer.from(JSON.stringify(json));
  const jsonChunk = Buffer.concat([text, Buffer.alloc((4 - (text.length % 4)) % 4, 32)]);
  const bytes = Buffer.alloc(28 + jsonChunk.length + binary.length);
  bytes.writeUInt32LE(0x46546c67, 0);
  bytes.writeUInt32LE(2, 4);
  bytes.writeUInt32LE(bytes.length, 8);
  bytes.writeUInt32LE(jsonChunk.length, 12);
  bytes.writeUInt32LE(0x4e4f534a, 16);
  jsonChunk.copy(bytes, 20);
  bytes.writeUInt32LE(binary.length, 20 + jsonChunk.length);
  bytes.writeUInt32LE(0x004e4942, 24 + jsonChunk.length);
  binary.copy(bytes, 28 + jsonChunk.length);
  return { bytes: new Uint8Array(bytes), json };
}

test("instanced node meshes keep their mesh and primitive association and verify as pinned geometry", async () => {
  const { bytes, json } = instancedGlb();
  const loaded = await createGltfLoader().parseAsync(bytes.slice().buffer, "");
  let instanced: THREE.InstancedMesh | undefined;
  loaded.scene.traverse((o) => {
    if ((o as THREE.InstancedMesh).isInstancedMesh) instanced = o as THREE.InstancedMesh;
  });
  assert.ok(instanced, "instancing extension produced an InstancedMesh");
  assert.equal(instanced.count, 2);
  assert.deepEqual(loaded.parser.associations.get(instanced), { nodes: 0, meshes: 0, primitives: 0 });
  const check = verifyNativeExtractionGeometry(bytes, json, instanced, 0, 0);
  check();
  instanced.geometry.getAttribute("_rleplane").setX(1, 7);
  assert.throws(check, /immutable accessor changed/);
});

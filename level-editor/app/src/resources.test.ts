import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { disposeObjectResources, materialTextures, retainMaterialTextures, retainObjectMaterials } from "./resources.ts";

test("shared source geometry, materials and all texture slots dispose once", () => {
  const geometry = new THREE.BoxGeometry();
  const texture = new THREE.Texture();
  const material = new THREE.MeshStandardMaterial({
    map: texture,
    normalMap: texture,
  });
  const original = new THREE.Mesh(geometry, material);
  const clone = original.clone();
  const counts = [0, 0, 0];
  [geometry, material, texture].forEach((resource, i) =>
    resource.addEventListener("dispose", () => counts[i]++),
  );
  disposeObjectResources([original, clone]);
  assert.deepEqual(counts, [1, 1, 1]);
});

test("shader atlas shared by visible and retained state materials is released once", () => {
  const atlas = new THREE.Texture();
  const source = new THREE.Texture();
  const visible = new THREE.MeshBasicMaterial({ map: source });
  const inactive = new THREE.MeshBasicMaterial({ map: atlas });
  retainMaterialTextures(visible, [atlas, atlas]);
  retainMaterialTextures(inactive, [atlas]);
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(), visible);
  retainObjectMaterials(mesh, [inactive]);
  assert.deepEqual(materialTextures(visible), new Set([atlas, source]));
  let atlasDisposals = 0;
  let sourceDisposals = 0;
  atlas.addEventListener("dispose", () => atlasDisposals++);
  source.addEventListener("dispose", () => sourceDisposals++);
  disposeObjectResources([mesh, mesh.clone()]);
  assert.equal(atlasDisposals, 1);
  assert.equal(sourceDisposals, 1);
});

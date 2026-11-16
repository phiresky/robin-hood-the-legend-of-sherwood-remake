import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { bakeTextureDisplay, syncBakeLighting } from "./bake-appearance.ts";
import { SunLighting } from "./sun-lighting.ts";
import { DEFAULT_LIGHTING } from "../../shared/src/level3d.ts";

function activeLights(root: THREE.Object3D) {
  const lights: THREE.Light[] = [];
  root.traverseVisible((node) => {
    if (node instanceof THREE.Light) lights.push(node);
  });
  return lights;
}

test("native emission has no ambient or directional contribution even after a lit map", () => {
  const sunlight = new SunLighting(),
    bounds = new THREE.Box3(new THREE.Vector3(), new THREE.Vector3(10, 10, 10));
  syncBakeLighting(sunlight, "map", { ...DEFAULT_LIGHTING, enabled: true }, [], bounds);
  assert.ok(activeLights(sunlight.root).length > 0);
  syncBakeLighting(sunlight, "native-source", { ...DEFAULT_LIGHTING, enabled: false }, [], bounds);
  assert.deepEqual(activeLights(sunlight.root), []);
  // The source-only mode remains unlit even when the incoming map prefers sunlight.
  syncBakeLighting(sunlight, "native-source", DEFAULT_LIGHTING, [], bounds);
  assert.deepEqual(activeLights(sunlight.root), []);
  syncBakeLighting(sunlight, "map", { ...DEFAULT_LIGHTING, enabled: false }, [], bounds);
  assert.deepEqual(activeLights(sunlight.root), [sunlight.ambient]);
  assert.equal(sunlight.ambient.intensity, Math.PI);
  sunlight.dispose();
});

test("native sampling uses exact nearest texels while ordinary map smoothing is retained", () => {
  const image = { data: new Uint8Array([107, 85, 24, 255]), width: 1, height: 1 };
  const texture = new THREE.DataTexture(image.data, 1, 1);
  const source = texture.source;
  const material = new THREE.MeshStandardMaterial({
    map: texture,
    emissiveMap: texture,
    emissive: 0xffffff,
  });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
  bakeTextureDisplay("native-source").apply(mesh);
  assert.equal(texture.magFilter, THREE.NearestFilter);
  assert.equal(texture.minFilter, THREE.NearestFilter);
  assert.equal(texture.generateMipmaps, false);
  assert.equal(texture.source, source);
  assert.deepEqual(texture.image.data, image.data);
  assert.equal(material.emissiveMap, texture);
  bakeTextureDisplay("map").apply(mesh);
  assert.equal(texture.magFilter, THREE.LinearFilter);
  assert.equal(texture.minFilter, THREE.LinearMipmapLinearFilter);
  assert.equal(texture.generateMipmaps, true);
  texture.dispose();
  material.dispose();
  mesh.geometry.dispose();
});

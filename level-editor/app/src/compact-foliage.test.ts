import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {
  parseCompactFoliageContract, validateCompactFoliageGeometry,
  installCompactFoliageMaterial, hasQualifiedCompactFoliageShader,
  compactFoliageTextureSampling, inheritCompactFoliageMaterial,
  retainCompactFoliageWrapper, setCompactFoliageDisplay,
} from "./compact-foliage.ts";
import { TextureDisplay } from "./texture-display.ts";
import { disposeObjectResources, materialTextures } from "./resources.ts";

function fixture() {
  const geometry = new THREE.PlaneGeometry();
  geometry.setAttribute("_rleplane", new THREE.Float32BufferAttribute([0, 0, 0, 0], 1));
  for (let p = 0; p < 3; p++) for (const side of ["FRONT", "BACK"])
    geometry.setAttribute(`_RLE_${side}${p}`,
      new THREE.InstancedBufferAttribute(new Float32Array([0, 0, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]), 4));
  const material = new THREE.MeshBasicMaterial({ map: new THREE.Texture(), alphaTest: 0.5, side: THREE.DoubleSide });
  return new THREE.InstancedMesh(geometry, material, 2);
}

const contract = {
  version: 1, kind: "sided-instanced-leaf", atlas: { index: 3 }, ownership: "inferred",
  cutout: { kind: "radial-smoothstep", inner: 0.6, outer: 1, threshold: 0.5 },
};

test("compact schema rejects unknown behavior, external dependencies and false source ownership", () => {
  assert.deepEqual(parseCompactFoliageContract(contract), contract);
  for (const bad of [
    { ...contract, ownership: "observed" }, { ...contract, version: 2 },
    { ...contract, atlas: { index: -1 } }, { ...contract, atlas: { index: 3, uri: "outside.png" } },
    { ...contract, cutout: { ...contract.cutout, threshold: 0 } },
    { ...contract, script: "arbitrary.js" },
  ]) assert.throws(() => parseCompactFoliageContract(bad));
});

test("instance charts cannot bleed outside the atlas or borrow observed provenance", () => {
  const mesh = fixture();
  validateCompactFoliageGeometry(mesh);
  const ownership = mesh.geometry.getAttribute("color");
  assert.deepEqual(Array.from(ownership.array), [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]);
  ownership.setX(0, 1);
  assert.throws(() => validateCompactFoliageGeometry(mesh), /observed ownership/);
  ownership.setX(0, 0);
  mesh.geometry.getAttribute("_RLE_BACK1").setX(0, 0.9);
  assert.throws(() => validateCompactFoliageGeometry(mesh), /outside its atlas/);
  mesh.geometry.deleteAttribute("_RLE_BACK1");
  assert.throws(() => validateCompactFoliageGeometry(mesh), /chart attribute/);
});

test("source-only display is applied after chart color, with physical alpha left intact", () => {
  const mesh = fixture(), atlas = new THREE.Texture();
  validateCompactFoliageGeometry(mesh);
  installCompactFoliageMaterial(mesh.material, atlas);
  assert.equal(hasQualifiedCompactFoliageShader(mesh.material), true);
  const display = new TextureDisplay();
  display.synthesized.value = false;
  display.apply(mesh);
  const shader = {
    uniforms: {}, vertexShader: "#include <common>\n#include <begin_vertex>",
    fragmentShader: "#include <common>\n#include <map_fragment>\n#include <alphatest_fragment>\n#include <color_fragment>",
  };
  mesh.material.onBeforeCompile(shader as never, {} as never);
  const code = shader.fragmentShader;
  assert.ok(code.indexOf("texture2D(compactFoliageAtlas") < code.indexOf("if (!showSynthesized)"));
  assert.match(code, /gl_FrontFacing \? vCompactFront : vCompactBack/);
  assert.match(code, /diffuseColor\.a \*= 1\.0 - smoothstep/);
  assert.match(code, /#include <alphatest_fragment>/);
  assert.equal((shader.uniforms as any).showSynthesized, display.synthesized);
});

test("replaced shader fails qualification and cannot be silently composed", () => {
  const mesh = fixture();
  installCompactFoliageMaterial(mesh.material, new THREE.Texture());
  mesh.material.onBeforeCompile = () => {};
  assert.equal(hasQualifiedCompactFoliageShader(mesh.material), false);
  assert.throws(() => installCompactFoliageMaterial(mesh.material, new THREE.Texture()), /replaced/);
  const other = fixture(); other.material.onBeforeCompile = () => {};
  assert.throws(() => installCompactFoliageMaterial(other.material, new THREE.Texture()), /unqualified/);
});

test("clone retains only the known hook and shared atlas is disposed once", () => {
  const mesh = fixture(), atlas = new THREE.Texture();
  let disposals = 0; atlas.addEventListener("dispose", () => disposals++);
  installCompactFoliageMaterial(mesh.material, atlas);
  const clone = mesh.material.clone();
  assert.equal(hasQualifiedCompactFoliageShader(clone), false);
  inheritCompactFoliageMaterial(mesh.material, clone);
  assert.equal(hasQualifiedCompactFoliageShader(clone), true);
  assert.equal(compactFoliageTextureSampling(atlas), "linear-no-mipmap");
  assert.equal(materialTextures(clone).has(atlas), true);
  const second = mesh.clone(); second.material = clone;
  disposeObjectResources([mesh, second]);
  assert.equal(disposals, 1);
});

test("raw rendering does not tint provenance and registered wrappers survive repeat loading", () => {
  const mesh = fixture(), atlas = new THREE.Texture();
  validateCompactFoliageGeometry(mesh);
  installCompactFoliageMaterial(mesh.material, atlas);
  const shader = { uniforms: {}, vertexShader: "#include <common>\n#include <begin_vertex>",
    fragmentShader: "#include <common>\n#include <map_fragment>\n#include <color_fragment>" };
  mesh.material.onBeforeCompile(shader as never, {} as never);
  assert.doesNotMatch(shader.fragmentShader, /#include <color_fragment>/);
  assert.equal((shader.uniforms as any).showSynthesized.value, true);
  const policy = { value: false };
  setCompactFoliageDisplay(mesh.material, policy);
  assert.equal((shader.uniforms as any).showSynthesized, policy);
  const compile = mesh.material.onBeforeCompile, key = mesh.material.customProgramCacheKey;
  mesh.material.onBeforeCompile = (s, r) => compile(s, r);
  mesh.material.customProgramCacheKey = () => `${key()}:known-ambiance`;
  assert.equal(hasQualifiedCompactFoliageShader(mesh.material), false);
  retainCompactFoliageWrapper(mesh.material, compile, key);
  assert.equal(hasQualifiedCompactFoliageShader(mesh.material), true);
  assert.doesNotThrow(() => installCompactFoliageMaterial(mesh.material, atlas));
  assert.throws(() => retainCompactFoliageWrapper(mesh.material, compile, key), /predecessor/);
});

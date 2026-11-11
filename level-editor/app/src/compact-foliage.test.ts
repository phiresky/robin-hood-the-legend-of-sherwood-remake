import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {
  parseCompactFoliageContract, validateCompactFoliageGeometry,
  installCompactFoliageMaterial, hasQualifiedCompactFoliageShader,
  compactFoliageTextureSampling, inheritCompactFoliageMaterial,
  retainCompactFoliageWrapper, setCompactFoliageDisplay,
  installCompactFoliageShellMaterial, compactFoliageShaderKind, validateCompactFoliageShellGeometry,
} from "./compact-foliage.ts";
import { parseCompactFoliageViewFade, type CompactFoliageViewFade } from "../../shared/src/compact-foliage-contract.ts";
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

const fade = (role: "shell" | "back-fill", end = 25): CompactFoliageViewFade => parseCompactFoliageViewFade({
  version: 1, role, nativeDirection: [0, -Math.sin((35 * Math.PI) / 180), -Math.cos((35 * Math.PI) / 180)],
  band: { kind: "view-angle-smoothstep-deg", start: 8, end }, dither: "bayer4x4-screen",
});
const chunks = () => ({
  uniforms: {} as Record<string, THREE.IUniform>,
  vertexShader: "#include <common>\n#include <begin_vertex>\n#include <project_vertex>",
  fragmentShader: "#include <common>\n#include <clipping_planes_fragment>\n#include <map_fragment>\n#include <alphatest_fragment>\n#include <color_fragment>",
});
function shellFixture() {
  const geometry = new THREE.PlaneGeometry();
  geometry.setAttribute("color", new THREE.BufferAttribute(new Float32Array(16).fill(1), 4));
  const material = new THREE.MeshBasicMaterial({ map: new THREE.Texture(), alphaTest: 0.5, side: THREE.DoubleSide, vertexColors: true });
  material.userData = {
    foliage_physical_opacity: true, opacity_semantics: "physical-coverage", source_ownership_semantics: "separate-mask",
    source_ownership_channel: "vertex-color-r", foliage_observed: true, export_rgb_sampling: "nearest-required",
    compact_foliage_view_fade: "shell",
  };
  return new THREE.Mesh(geometry, material);
}

test("leaves without a view fade keep the exact pre-fade shader and program key", () => {
  const mesh = fixture();
  installCompactFoliageMaterial(mesh.material, new THREE.Texture());
  const shader = chunks();
  mesh.material.onBeforeCompile(shader as never, {} as never);
  assert.equal(mesh.material.customProgramCacheKey(), "RLE_compact_foliage:1:sided:inferred");
  assert.doesNotMatch(shader.vertexShader + shader.fragmentShader, /compactFade/);
  assert.match(shader.fragmentShader, /#include <clipping_planes_fragment>\n#include <map_fragment>/);
  assert.deepEqual(Object.keys(shader.uniforms).sort(), ["compactFoliageAtlas", "showSynthesized"]);
  assert.equal(compactFoliageShaderKind(mesh.material), "instanced-leaf");
});

test("back-fill discards below the band, the shell keeps; both share the band in radians", () => {
  const backFill = fixture();
  installCompactFoliageMaterial(backFill.material, new THREE.Texture(), fade("back-fill"));
  const b = chunks();
  backFill.material.onBeforeCompile(b as never, {} as never);
  assert.equal(backFill.material.customProgramCacheKey(), "RLE_compact_foliage:1:sided:inferred:view-fade-back-fill:v1");
  assert.match(b.fragmentShader, /if \(compactFadeWeight\(\) < compactFadeHandOver\(\)\) discard;/);
  assert.match(b.vertexShader, /vCompactFadeNative = mat3\(modelViewMatrix\) \* compactFadeNative;/);
  assert.ok(Math.abs((b.uniforms.compactFadeBand!.value as THREE.Vector2).x - (8 * Math.PI) / 180) < 1e-12);
  assert.deepEqual((b.uniforms.compactFadeNative!.value as THREE.Vector3).toArray(), fade("back-fill").nativeDirection);
  // The leaf cutout and chart hook are still there.
  assert.match(b.fragmentShader, /texture2D\(compactFoliageAtlas/);

  const shell = shellFixture();
  validateCompactFoliageShellGeometry(shell);
  installCompactFoliageShellMaterial(shell.material, fade("shell"));
  assert.equal(compactFoliageShaderKind(shell.material), "observed-shell");
  const sh = chunks();
  shell.material.onBeforeCompile(sh as never, {} as never);
  assert.equal(shell.material.customProgramCacheKey(), "RLE_compact_foliage:1:observed-shell:view-fade-shell:v1");
  assert.match(sh.fragmentShader, /if \(compactFadeWeight\(\) >= compactFadeHandOver\(\)\) discard;/);
  // Ownership display is not the shell hook's business; the ordinary foliage display adds it.
  assert.match(sh.fragmentShader, /#include <color_fragment>/);
  assert.doesNotMatch(sh.fragmentShader, /compactFoliageAtlas/);
  assert.throws(() => setCompactFoliageDisplay(shell.material, { value: false }), /unqualified/);
});

test("view-faded hooks fail closed and survive clones", () => {
  // Wrong roles, a non-observed shell, a contradicting re-install.
  assert.throws(() => installCompactFoliageMaterial(fixture().material, new THREE.Texture(), fade("shell")), /physical material/);
  assert.throws(() => installCompactFoliageShellMaterial(shellFixture().material, fade("back-fill")), /shell material/);
  const notObserved = shellFixture();
  notObserved.material.userData.foliage_observed = false;
  assert.throws(() => installCompactFoliageShellMaterial(notObserved.material, fade("shell")), /shell material/);
  const leaves = fixture(), atlas = new THREE.Texture();
  installCompactFoliageMaterial(leaves.material, atlas, fade("back-fill"));
  assert.throws(() => installCompactFoliageMaterial(leaves.material, atlas), /replaced/);
  assert.throws(() => installCompactFoliageMaterial(leaves.material, atlas, fade("back-fill", 30)), /replaced/);
  assert.doesNotThrow(() => installCompactFoliageMaterial(leaves.material, atlas, fade("back-fill")));
  const shell = shellFixture();
  installCompactFoliageShellMaterial(shell.material, fade("shell"));
  assert.throws(() => installCompactFoliageShellMaterial(shell.material, fade("shell", 30)), /replaced/);
  assert.throws(() => installCompactFoliageMaterial(shell.material, atlas), /replaced/);
  // Clones (selection tint, bake copies) get the same hook back.
  for (const [source, key] of [[leaves.material, "view-fade-back-fill"], [shell.material, "view-fade-shell"]] as const) {
    const clone = source.clone();
    inheritCompactFoliageMaterial(source, clone);
    assert.equal(compactFoliageShaderKind(clone), compactFoliageShaderKind(source));
    assert.match(clone.customProgramCacheKey(), new RegExp(key));
  }
  // Shell geometry must be ordinary and observed everywhere.
  const instanced = new THREE.InstancedMesh(shellFixture().geometry, shellFixture().material, 1);
  assert.throws(() => validateCompactFoliageShellGeometry(instanced), /ordinary geometry/);
  const partly = shellFixture();
  partly.geometry.getAttribute("color").setX(2, 0);
  assert.throws(() => validateCompactFoliageShellGeometry(partly), /observed everywhere/);
  const bare = shellFixture();
  bare.geometry.deleteAttribute("color");
  assert.throws(() => validateCompactFoliageShellGeometry(bare), /COLOR_0/);
});

import * as THREE from "three";
import type { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { retainMaterialTextures } from "./resources.ts";

export const COMPACT_FOLIAGE_EXTENSION = "RLE_compact_foliage";
export type CompactFoliageContract = {
  version: 1;
  kind: "sided-instanced-leaf";
  atlas: { index: number };
  ownership: "inferred";
  cutout: { kind: "radial-smoothstep"; inner: 0.6; outer: 1; threshold: 0.5 };
};

function keys(value: unknown, expected: string[]): asserts value is Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value) ||
      Object.keys(value).sort().join() !== expected.sort().join())
    throw new Error("Invalid compact foliage contract fields");
}

export function parseCompactFoliageContract(value: unknown): CompactFoliageContract {
  keys(value, ["version", "kind", "atlas", "ownership", "cutout"]);
  keys(value.atlas, ["index"]);
  keys(value.cutout, ["kind", "inner", "outer", "threshold"]);
  if (value.version !== 1 || value.kind !== "sided-instanced-leaf" ||
      value.ownership !== "inferred" || !Number.isSafeInteger(value.atlas.index) ||
      (value.atlas.index as number) < 0 || value.cutout.kind !== "radial-smoothstep" ||
      value.cutout.inner !== 0.6 || value.cutout.outer !== 1 || value.cutout.threshold !== 0.5)
    throw new Error("Unsupported compact foliage contract");
  return structuredClone(value) as CompactFoliageContract;
}

const hooks = new WeakMap<THREE.Material, {
  atlas: THREE.Texture;
  compile: THREE.Material["onBeforeCompile"];
  key: THREE.Material["customProgramCacheKey"];
  display: { synthesized: { value: boolean } };
  shaders: Set<Record<string, THREE.IUniform>>;
}>();
const atlases = new WeakSet<THREE.Texture>();

export function hasQualifiedCompactFoliageShader(material: THREE.Material): boolean {
  const hook = hooks.get(material);
  return !!hook && material.onBeforeCompile === hook.compile &&
    material.customProgramCacheKey === hook.key;
}

export function compactFoliageTextureSampling(texture: THREE.Texture): "linear-no-mipmap" | undefined {
  return atlases.has(texture) ? "linear-no-mipmap" : undefined;
}

/** Only a caller holding the exact qualified predecessor may register its wrapper. */
export function retainCompactFoliageWrapper(
  material: THREE.Material,
  previousCompile: THREE.Material["onBeforeCompile"],
  previousKey: THREE.Material["customProgramCacheKey"],
): void {
  const hook = hooks.get(material);
  if (!hook) return;
  if (hook.compile !== previousCompile || hook.key !== previousKey)
    throw new Error("Compact foliage wrapper has an unqualified predecessor");
  hook.compile = material.onBeforeCompile;
  hook.key = material.customProgramCacheKey;
}

export function setCompactFoliageDisplay(material: THREE.Material, synthesized: { value: boolean }): void {
  const hook = hooks.get(material);
  if (!hook || !hasQualifiedCompactFoliageShader(material))
    throw new Error("Cannot configure an unqualified compact foliage shader");
  hook.display.synthesized = synthesized;
  for (const uniforms of hook.shaders) uniforms.showSynthesized = synthesized;
}

export function validateCompactFoliageGeometry(mesh: THREE.InstancedMesh): void {
  if (!mesh.isInstancedMesh || !Number.isSafeInteger(mesh.count) || mesh.count < 1)
    throw new Error("Compact foliage requires nonempty instanced geometry");
  const geometry = mesh.geometry;
  const position = geometry.getAttribute("position"), uv = geometry.getAttribute("uv");
  const plane = geometry.getAttribute("_rleplane");
  if (!position || !uv || uv.itemSize !== 2 || uv.count !== position.count ||
      !plane || plane.itemSize !== 1 || plane.count !== position.count)
    throw new Error("Compact foliage requires matching position, UV and plane attributes");
  for (let i = 0; i < plane.count; i++)
    if (![0, 1, 2].includes(plane.getX(i))) throw new Error("Invalid compact foliage plane");
  for (let p = 0; p < 3; p++) for (const side of ["FRONT", "BACK"]) {
    const attribute = geometry.getAttribute(`_RLE_${side}${p}`) as THREE.InstancedBufferAttribute;
    if (!attribute?.isInstancedBufferAttribute || attribute.itemSize !== 4 ||
        attribute.count !== mesh.count || attribute.meshPerAttribute !== 1)
      throw new Error("Invalid compact foliage instance chart attribute");
    for (let i = 0; i < attribute.count; i++) {
      const x = attribute.getX(i), y = attribute.getY(i), w = attribute.getZ(i), h = attribute.getW(i);
      if (![x, y, w, h].every(Number.isFinite) || x < 0 || y < 0 || w <= 0 || h <= 0 ||
          x + w > 1.000001 || y + h > 1.000001)
        throw new Error("Compact foliage chart lies outside its atlas");
    }
  }
  // A whole inferred primitive has a constant provenance channel; it is not a tint.
  const existing = geometry.getAttribute("color");
  if (existing) {
    if (existing.count !== position.count || existing.itemSize !== 4)
      throw new Error("Invalid compact foliage ownership attribute");
    for (let i = 0; i < existing.count; i++)
      if (existing.getX(i) !== 0 || existing.getY(i) !== 0 || existing.getZ(i) !== 0 || existing.getW(i) !== 1)
        throw new Error("Compact inferred foliage cannot claim observed ownership");
  } else {
    const ownership = new Float32Array(position.count * 4);
    for (let i = 3; i < ownership.length; i += 4) ownership[i] = 1;
    geometry.setAttribute("color", new THREE.BufferAttribute(ownership, 4));
  }
}

export function installCompactFoliageMaterial(material: THREE.Material, atlas: THREE.Texture): void {
  if (!(material instanceof THREE.MeshBasicMaterial) || !material.map ||
      material.alphaTest !== 0.5 || material.transparent || material.opacity !== 1 ||
      material.side !== THREE.DoubleSide || material.alphaHash || material.alphaToCoverage ||
      material.premultipliedAlpha || material.blending !== THREE.NormalBlending ||
      material.alphaMap || material.color.getHex() !== 0xffffff || !atlas?.isTexture)
    throw new Error("Invalid compact foliage physical material");
  const prior = hooks.get(material);
  if (prior) {
    if (prior.atlas !== atlas || !hasQualifiedCompactFoliageShader(material))
      throw new Error("Compact foliage material hook was replaced");
    return;
  }
  if (material.onBeforeCompile !== THREE.Material.prototype.onBeforeCompile ||
      material.customProgramCacheKey !== THREE.Material.prototype.customProgramCacheKey)
    throw new Error("Compact foliage cannot compose an unqualified shader");
  material.vertexColors = true;
  Object.assign(material.userData, {
    foliage_physical_opacity: true,
    opacity_semantics: "physical-coverage",
    source_ownership_semantics: "separate-mask",
    source_ownership_channel: "vertex-color-r",
    source_ownership_backface: "inferred",
  });
  atlas.colorSpace = THREE.SRGBColorSpace;
  atlas.minFilter = atlas.magFilter = THREE.LinearFilter;
  atlas.generateMipmaps = false;
  atlases.add(atlas);
  retainMaterialTextures(material, [atlas]);
  const display = { synthesized: { value: true } };
  const shaders = new Set<Record<string, THREE.IUniform>>();
  material.onBeforeCompile = (shader) => {
    shader.uniforms.compactFoliageAtlas = { value: atlas };
    shader.uniforms.showSynthesized = display.synthesized;
    shaders.add(shader.uniforms);
    shader.vertexShader = shader.vertexShader.replace("#include <common>", `#include <common>
attribute float _rleplane;
attribute vec4 _RLE_FRONT0; attribute vec4 _RLE_BACK0;
attribute vec4 _RLE_FRONT1; attribute vec4 _RLE_BACK1;
attribute vec4 _RLE_FRONT2; attribute vec4 _RLE_BACK2;
varying vec4 vCompactFront; varying vec4 vCompactBack;`);
    shader.vertexShader = shader.vertexShader.replace("#include <begin_vertex>", `#include <begin_vertex>
if (_rleplane < 0.5) { vCompactFront = _RLE_FRONT0; vCompactBack = _RLE_BACK0; }
else if (_rleplane < 1.5) { vCompactFront = _RLE_FRONT1; vCompactBack = _RLE_BACK1; }
else { vCompactFront = _RLE_FRONT2; vCompactBack = _RLE_BACK2; }`);
    shader.fragmentShader = shader.fragmentShader.replace("#include <common>", `#include <common>
uniform sampler2D compactFoliageAtlas;
uniform bool showSynthesized;
varying vec4 vCompactFront; varying vec4 vCompactBack;`);
    // Ownership display runs later at color_fragment. Never overwrite its result.
    shader.fragmentShader = shader.fragmentShader.replace("#include <map_fragment>", `#include <map_fragment>
vec2 compactQ = vMapUv * 2.0 - 1.0;
diffuseColor.a *= 1.0 - smoothstep(0.60, 1.0, dot(compactQ, compactQ));
vec4 compactRect = gl_FrontFacing ? vCompactFront : vCompactBack;
// Keep the material colour factor so selection tints still apply.
diffuseColor.rgb = diffuse * texture2D(compactFoliageAtlas, compactRect.xy + vMapUv * compactRect.zw).rgb;`);
    // COLOR_0 is provenance, never tint. Raw renderers retain inferred appearance;
    // editor display policy can replace the default uniform without another hook.
    shader.fragmentShader = shader.fragmentShader.replace("#include <color_fragment>", `
float sourceOwnership = clamp(vColor.r, 0.0, 1.0);
if (!showSynthesized) diffuseColor.rgb = mix(vec3(0.24), diffuseColor.rgb, sourceOwnership);`);
  };
  material.customProgramCacheKey = () => `${COMPACT_FOLIAGE_EXTENSION}:1:sided:inferred`;
  hooks.set(material, { atlas, compile: material.onBeforeCompile, key: material.customProgramCacheKey, display, shaders });
  material.needsUpdate = true;
}

/** Material.clone does not retain shader hooks or registered dependencies. */
export function inheritCompactFoliageMaterial(source: THREE.Material, target: THREE.Material): void {
  const hook = hooks.get(source);
  if (hook) installCompactFoliageMaterial(target, hook.atlas);
}

export function registerCompactFoliage(loader: GLTFLoader): GLTFLoader {
  loader.register((parser) => ({
    name: COMPACT_FOLIAGE_EXTENSION,
    async afterRoot(gltf) {
      const pending: Promise<void>[] = [];
      for (const scene of gltf.scenes) scene.traverse((object) => {
        if (!(object instanceof THREE.Mesh)) return;
        for (const material of Array.isArray(object.material) ? object.material : [object.material]) {
          const index = parser.associations.get(material)?.materials;
          const value = index === undefined ? undefined :
            parser.json.materials[index]?.extensions?.[COMPACT_FOLIAGE_EXTENSION];
          if (value === undefined) continue;
          const contract = parseCompactFoliageContract(value);
          if (!parser.json.textures?.[contract.atlas.index]) throw new Error("Missing compact foliage atlas");
          validateCompactFoliageGeometry(object as THREE.InstancedMesh);
          pending.push(parser.getDependency("texture", contract.atlas.index).then((atlas: THREE.Texture) => {
            installCompactFoliageMaterial(material, atlas);
          }));
        }
      });
      await Promise.all(pending);
    },
  }));
  return loader;
}

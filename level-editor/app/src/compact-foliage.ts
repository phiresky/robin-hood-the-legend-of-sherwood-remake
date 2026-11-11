import * as THREE from "three";
import type { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { retainMaterialTextures } from "./resources.ts";
import {
  COMPACT_FOLIAGE_EXTENSION,
  parseCompactFoliageContract,
  parseCompactFoliageMaterialContract,
  sameCompactFoliageViewFade,
  type CompactFoliageContract,
  type CompactFoliageViewFade,
} from "../../shared/src/compact-foliage-contract.ts";

export { COMPACT_FOLIAGE_EXTENSION, parseCompactFoliageContract, type CompactFoliageContract };

export type CompactFoliageShaderKind = "instanced-leaf" | "observed-shell";

const hooks = new WeakMap<THREE.Material, {
  kind: CompactFoliageShaderKind;
  /** Instanced leaves only. */
  atlas?: THREE.Texture;
  fade?: CompactFoliageViewFade;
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

/** Which compact hook a material carries, only while that hook is qualified. */
export function compactFoliageShaderKind(material: THREE.Material): CompactFoliageShaderKind | undefined {
  return hasQualifiedCompactFoliageShader(material) ? hooks.get(material)!.kind : undefined;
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
  if (!hook || !hasQualifiedCompactFoliageShader(material) || hook.kind !== "instanced-leaf")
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

/** A faded shell is ordinary geometry whose every vertex is observed. */
export function validateCompactFoliageShellGeometry(mesh: THREE.Mesh): void {
  if (!(mesh instanceof THREE.Mesh) || (mesh as THREE.InstancedMesh).isInstancedMesh)
    throw new Error("A compact foliage shell must be ordinary geometry");
  const position = mesh.geometry.getAttribute("position"), uv = mesh.geometry.getAttribute("uv");
  const ownership = mesh.geometry.getAttribute("color");
  if (!position || !uv || uv.count !== position.count || !ownership ||
      ownership.count !== position.count || ownership.itemSize !== 4)
    throw new Error("A compact foliage shell requires position, UV and COLOR_0 ownership");
  for (let i = 0; i < ownership.count; i++)
    if (ownership.getX(i) !== 1 || ownership.getW(i) !== 1)
      throw new Error("A compact foliage shell must be observed everywhere");
}

function physical(material: THREE.Material): material is THREE.MeshBasicMaterial {
  return material instanceof THREE.MeshBasicMaterial && !!material.map &&
    material.alphaTest === 0.5 && !material.transparent && material.opacity === 1 &&
    material.side === THREE.DoubleSide && !material.alphaHash && !material.alphaToCoverage &&
    !material.premultipliedAlpha && material.blending === THREE.NormalBlending &&
    !material.alphaMap && material.color.getHex() === 0xffffff;
}

const sameFade = (a?: CompactFoliageViewFade, b?: CompactFoliageViewFade) =>
  a === b || (!!a && !!b && a.role === b.role && sameCompactFoliageViewFade(a, b));

/** Uniforms and GLSL of the view-dependent hand-over (see `CompactFoliageViewFade`). */
function fadeUniforms(fade: CompactFoliageViewFade) {
  const radians = (degrees: number) => (degrees * Math.PI) / 180;
  return {
    compactFadeNative: { value: new THREE.Vector3(...fade.nativeDirection) },
    compactFadeBand: { value: new THREE.Vector2(radians(fade.band.start), radians(fade.band.end)) },
  };
}
function injectFade(shader: THREE.WebGLProgramParametersWithUniforms, fade: CompactFoliageViewFade,
  uniforms: ReturnType<typeof fadeUniforms>) {
  Object.assign(shader.uniforms, uniforms);
  shader.vertexShader = shader.vertexShader.replace("#include <common>", `#include <common>
uniform vec3 compactFadeNative;
varying vec3 vCompactFadeRay; varying vec3 vCompactFadeNative;`);
  // The camera ray through this vertex in view space: the null direction of an affine
  // (orthographic or oblique) projection, else the direction from the eye. Into the scene.
  shader.vertexShader = shader.vertexShader.replace("#include <project_vertex>", `#include <project_vertex>
{
  vec3 compactRay = (projectionMatrix[0][3] == 0.0 && projectionMatrix[1][3] == 0.0 && projectionMatrix[2][3] == 0.0)
    ? cross(vec3(projectionMatrix[0][0], projectionMatrix[1][0], projectionMatrix[2][0]),
            vec3(projectionMatrix[0][1], projectionMatrix[1][1], projectionMatrix[2][1]))
    : mvPosition.xyz;
  vCompactFadeRay = compactRay.z > 0.0 ? -compactRay : compactRay;
  vCompactFadeNative = mat3(modelViewMatrix) * compactFadeNative;
}`);
  shader.fragmentShader = shader.fragmentShader.replace("#include <common>", `#include <common>
uniform vec2 compactFadeBand;
varying vec3 vCompactFadeRay; varying vec3 vCompactFadeNative;
float compactFadeWeight() {
  float c = dot(normalize(vCompactFadeRay), normalize(vCompactFadeNative));
  return smoothstep(compactFadeBand.x, compactFadeBand.y, acos(clamp(c, -1.0, 1.0)));
}
float compactFadeHandOver() {
  const float bayer[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0, 3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);
  ivec2 q = ivec2(mod(floor(gl_FragCoord.xy), 4.0));
  return 1.0 - (bayer[q.x + q.y * 4] + 0.5) / 16.0;
}`);
  // w = 0 keeps every shell fragment and discards every back-fill fragment.
  shader.fragmentShader = shader.fragmentShader.replace("#include <clipping_planes_fragment>",
    `#include <clipping_planes_fragment>
if (compactFadeWeight() ${fade.role === "shell" ? ">=" : "<"} compactFadeHandOver()) discard;`);
}
const fadeKey = (fade?: CompactFoliageViewFade) => (fade ? `:view-fade-${fade.role}:v1` : "");

export function installCompactFoliageMaterial(material: THREE.Material, atlas: THREE.Texture,
  fade?: CompactFoliageViewFade): void {
  if (!physical(material) || !atlas?.isTexture || (fade && fade.role !== "back-fill"))
    throw new Error("Invalid compact foliage physical material");
  const prior = hooks.get(material);
  if (prior) {
    if (prior.kind !== "instanced-leaf" || prior.atlas !== atlas || !sameFade(prior.fade, fade) ||
        !hasQualifiedCompactFoliageShader(material))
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
  const fadeValues = fade && fadeUniforms(fade);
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
    if (fade) injectFade(shader, fade, fadeValues!);
  };
  material.customProgramCacheKey = () => `${COMPACT_FOLIAGE_EXTENSION}:1:sided:inferred${fadeKey(fade)}`;
  hooks.set(material, {
    kind: "instanced-leaf", atlas, ...(fade ? { fade } : {}),
    compile: material.onBeforeCompile, key: material.customProgramCacheKey, display, shaders,
  });
  material.needsUpdate = true;
}

/** Observed source patches that hand over to back-fill away from the native camera. Only the
 * fade is added; ownership display stays with the ordinary foliage display hook. */
export function installCompactFoliageShellMaterial(material: THREE.Material, fade: CompactFoliageViewFade): void {
  if (!physical(material) || fade?.role !== "shell" || material.userData.foliage_physical_opacity !== true ||
      material.userData.foliage_observed !== true || !material.vertexColors)
    throw new Error("Invalid compact foliage shell material");
  const prior = hooks.get(material);
  if (prior) {
    if (prior.kind !== "observed-shell" || !sameFade(prior.fade, fade) || !hasQualifiedCompactFoliageShader(material))
      throw new Error("Compact foliage material hook was replaced");
    return;
  }
  if (material.onBeforeCompile !== THREE.Material.prototype.onBeforeCompile ||
      material.customProgramCacheKey !== THREE.Material.prototype.customProgramCacheKey)
    throw new Error("Compact foliage cannot compose an unqualified shader");
  const fadeValues = fadeUniforms(fade);
  material.onBeforeCompile = (shader) => injectFade(shader, fade, fadeValues);
  material.customProgramCacheKey = () => `${COMPACT_FOLIAGE_EXTENSION}:1:observed-shell${fadeKey(fade)}`;
  hooks.set(material, {
    kind: "observed-shell", fade, compile: material.onBeforeCompile, key: material.customProgramCacheKey,
    display: { synthesized: { value: true } }, shaders: new Set(),
  });
  material.needsUpdate = true;
}

/** Material.clone does not retain shader hooks or registered dependencies. */
export function inheritCompactFoliageMaterial(source: THREE.Material, target: THREE.Material): void {
  const hook = hooks.get(source);
  if (!hook) return;
  if (hook.kind === "observed-shell") installCompactFoliageShellMaterial(target, hook.fade!);
  else installCompactFoliageMaterial(target, hook.atlas!, hook.fade);
}

export function registerCompactFoliage(loader: GLTFLoader): GLTFLoader {
  loader.register((parser) => ({
    name: COMPACT_FOLIAGE_EXTENSION,
    async afterRoot(gltf) {
      const pending: Promise<void>[] = [];
      const fades: CompactFoliageViewFade[] = [];
      for (const scene of gltf.scenes) scene.traverse((object) => {
        if (!(object instanceof THREE.Mesh)) return;
        for (const material of Array.isArray(object.material) ? object.material : [object.material]) {
          const index = parser.associations.get(material)?.materials;
          const value = index === undefined ? undefined :
            parser.json.materials[index]?.extensions?.[COMPACT_FOLIAGE_EXTENSION];
          if (value === undefined) continue;
          const contract = parseCompactFoliageMaterialContract(value);
          if (contract.kind === "observed-shell") {
            validateCompactFoliageShellGeometry(object);
            installCompactFoliageShellMaterial(material, contract.viewFade);
            fades.push(contract.viewFade);
            continue;
          }
          if (!parser.json.textures?.[contract.atlas.index]) throw new Error("Missing compact foliage atlas");
          validateCompactFoliageGeometry(object as THREE.InstancedMesh);
          if (contract.viewFade) {
            fades.push(contract.viewFade);
            // Shadows do not follow the view; back-fill must never darken the native picture.
            object.castShadow = false;
            object.userData.noSunShadow = true;
          }
          pending.push(parser.getDependency("texture", contract.atlas.index).then((atlas: THREE.Texture) => {
            installCompactFoliageMaterial(material, atlas, contract.viewFade);
          }));
        }
      });
      // A hand-over needs both sides, described for the same camera and band.
      if (fades.length && (!fades.some((f) => f.role === "shell") || !fades.some((f) => f.role === "back-fill") ||
          !fades.every((f) => sameCompactFoliageViewFade(f, fades[0]!))))
        throw new Error("Compact foliage view fade needs a shell and back-fill with one native camera and band");
      await Promise.all(pending);
    },
  }));
  return loader;
}

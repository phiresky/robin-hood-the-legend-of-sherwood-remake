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
  /** Instanced leaves of a view-faded tree: off-angle crown shading (see `CompactFoliageShading`). */
  shading?: CompactFoliageShading;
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
/** The hand-over runs over a band wider than the authored one (start x 0.5 .. end x 1.6, e.g. 8..25 -> 4..40 degrees) with a
 * smootherstep, so the crossing is gradual; see `CompactFoliageViewFade`. */
export function compactFadeBandRadians(fade: CompactFoliageViewFade): [number, number] {
  const radians = (degrees: number) => (degrees * Math.PI) / 180;
  return [radians(fade.band.start * 0.5), radians(fade.band.end * 1.6)];
}
function fadeUniforms(fade: CompactFoliageViewFade) {
  return {
    compactFadeNative: { value: new THREE.Vector3(...fade.nativeDirection) },
    compactFadeBand: { value: new THREE.Vector2(...compactFadeBandRadians(fade)) },
  };
}
/** GLSL: eased weight w (0 at the native camera) and a hashed hand-over threshold in (0.02, 0.98). */
const FADE_FUNCTIONS = `
float compactSmootherstep(vec2 band, float angle) {
  float t = clamp((angle - band.x) / (band.y - band.x), 0.0, 1.0);
  return t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
}
float compactHash(vec3 p) { p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
float compactBayer() {
  const float bayer[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0, 3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);
  ivec2 q = ivec2(mod(floor(gl_FragCoord.xy), 4.0));
  return (bayer[q.x + q.y * 4] + 0.5) / 16.0;
}`;
// The camera ray through this vertex in view space: the null direction of an affine (orthographic or oblique) projection, else
// the direction from the eye. Into the scene.
const RAY = `vec3 compactRay = (projectionMatrix[0][3] == 0.0 && projectionMatrix[1][3] == 0.0 && projectionMatrix[2][3] == 0.0)
    ? cross(vec3(projectionMatrix[0][0], projectionMatrix[1][0], projectionMatrix[2][0]),
            vec3(projectionMatrix[0][1], projectionMatrix[1][1], projectionMatrix[2][1]))
    : mvPosition.xyz;`;
function injectFade(shader: THREE.WebGLProgramParametersWithUniforms, fade: CompactFoliageViewFade,
  uniforms: ReturnType<typeof fadeUniforms>) {
  Object.assign(shader.uniforms, uniforms);
  shader.vertexShader = shader.vertexShader.replace("#include <common>", `#include <common>
uniform vec3 compactFadeNative;
varying vec3 vCompactFadeRay; varying vec3 vCompactFadeNative; varying vec3 vCompactFadeKey;`);
  // Hand-over key: the shell hands over in world chunks of ~6 units (local position), the back-fill per cluster (instance centre).
  const key = fade.role === "shell" ? "vCompactFadeKey = transformed;" :
    "vCompactFadeKey = (instanceMatrix * vec4(0.0, 0.0, 0.0, 1.0)).xyz;";
  shader.vertexShader = shader.vertexShader.replace("#include <project_vertex>", `#include <project_vertex>
{
  ${RAY}
  vCompactFadeRay = compactRay.z > 0.0 ? -compactRay : compactRay;
  vCompactFadeNative = mat3(modelViewMatrix) * compactFadeNative;
  ${key}
}`);
  shader.fragmentShader = shader.fragmentShader.replace("#include <common>", `#include <common>
uniform vec2 compactFadeBand;
varying vec3 vCompactFadeRay; varying vec3 vCompactFadeNative; varying vec3 vCompactFadeKey;${FADE_FUNCTIONS}
float compactFadeWeight() {
  float c = dot(normalize(vCompactFadeRay), normalize(vCompactFadeNative));
  return compactSmootherstep(compactFadeBand, acos(clamp(c, -1.0, 1.0)));
}
float compactFadeHandOver() {
  vec3 key = floor(vCompactFadeKey * ${fade.role === "shell" ? "(1.0 / 6.0)" : "4.0"});
  return 0.02 + 0.96 * fract(compactHash(key) * 0.85 + compactBayer() * 0.15);
}`);
  // w = 0 keeps every shell fragment and discards every back-fill fragment.
  shader.fragmentShader = shader.fragmentShader.replace("#include <clipping_planes_fragment>",
    `#include <clipping_planes_fragment>
if (compactFadeWeight() ${fade.role === "shell" ? ">=" : "<"} compactFadeHandOver()) discard;`);
}
const fadeKey = (fade?: CompactFoliageViewFade) => (fade ? `:view-fade-${fade.role}:v2` : "");

/** Off-angle crown shading of a view-faded tree's inferred leaves (leaf and back-fill instances). Every term is weighted by the
 * view weight w of the tree's fade (exactly 0 at the native camera), so the native picture is unchanged. Per cluster, baked by
 * `bakeCompactFoliageShading` from the tree's own instances: self-shadow (light march through a coarse occupancy grid of the crown)
 * and ambient occlusion (short hemisphere rays x depth in the crown); per fragment: crown-ellipsoid normal, wrap light with a
 * terminator, warm lit side, cool shadow side, lit-top boost, value grouping toward the chart mean and a tone gain toward the
 * observed shell. One object per tree, shared by its leaf materials; uniforms are filled after loading. */
export type CompactFoliageShading = {
  nativeDirection: [number, number, number];
  band: [number, number];
  uniforms: {
    compactShadeOn: { value: number };
    compactShadeNative: { value: THREE.Vector3 };
    compactShadeBand: { value: THREE.Vector2 };
    compactShadeCentre: { value: THREE.Vector3 };
    compactShadeRadius: { value: THREE.Vector3 };
    compactShadeLight: { value: THREE.Vector3 };
    compactShadeGain: { value: THREE.Vector3 };
  };
  /** Per material: the baked per-instance texture (r = self-shadow, g = AO) and its width. */
  perMaterial: WeakMap<THREE.Material, { compactShadeTex: { value: THREE.Texture | null }; compactShadeWidth: { value: number } }>;
};
/** Light the C02/C03 art implies (trunks lit on the right in ~65% of rows): upper right, toward the native camera, in the leaf
 * nodes' local (Y-up display) frame. */
export const COMPACT_SHADE_LIGHT: [number, number, number] = [0.6, 0.7, 0.45];
/** Strong look (user decision 2026-11-26): ambient, direct, lit-top boost; median self-shadow; AO range; value grouping. */
const SHADE = { ambient: 0.30, direct: 1.20, boost: 0.60, shadowMedian: 0.38, aoLow: 0.35, grouping: 0.40 };

export function createCompactFoliageShading(fade: CompactFoliageViewFade): CompactFoliageShading {
  const band = compactFadeBandRadians(fade);
  return {
    nativeDirection: fade.nativeDirection, band,
    uniforms: {
      compactShadeOn: { value: 0 },
      compactShadeNative: { value: new THREE.Vector3(...fade.nativeDirection) },
      compactShadeBand: { value: new THREE.Vector2(...band) },
      compactShadeCentre: { value: new THREE.Vector3() },
      compactShadeRadius: { value: new THREE.Vector3(1, 1, 1) },
      compactShadeLight: { value: new THREE.Vector3(...COMPACT_SHADE_LIGHT).normalize() },
      compactShadeGain: { value: new THREE.Vector3(1, 1, 1) },
    },
    perMaterial: new WeakMap(),
  };
}
function shadeSlot(shading: CompactFoliageShading, material: THREE.Material) {
  let slot = shading.perMaterial.get(material);
  if (!slot) { slot = { compactShadeTex: { value: null }, compactShadeWidth: { value: 1 } }; shading.perMaterial.set(material, slot); }
  return slot;
}

/** Bake the per-cluster terms of one tree from its leaf (and back-fill) instances and switch its shading on. `shell` (optional)
 * gives the tone gain target; without readable images the gain stays 1. */
export function bakeCompactFoliageShading(shading: CompactFoliageShading, meshes: THREE.InstancedMesh[], shell?: THREE.Texture | null,
  atlas?: THREE.Texture | null): { instances: number; shadowMedian: number } {
  const m = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), s = new THREE.Vector3();
  const all: { c: [number, number, number]; r: number }[] = [];
  for (const mesh of meshes) for (let i = 0; i < mesh.count; i++) {
    mesh.getMatrixAt(i, m); m.decompose(p, q, s); all.push({ c: [p.x, p.y, p.z], r: 0.42 * Math.max(s.x, s.y, s.z) });
  }
  if (!all.length) throw new Error("Compact foliage shading needs instances");
  const lo = [0, 1, 2].map((k) => Math.min(...all.map((a) => a.c[k]! - a.r)));
  const hi = [0, 1, 2].map((k) => Math.max(...all.map((a) => a.c[k]! + a.r)));
  const N = 48, cell = Math.max(1e-3, ...[0, 1, 2].map((k) => (hi[k]! - lo[k]!) / N));
  const dims = [0, 1, 2].map((k) => Math.ceil((hi[k]! - lo[k]!) / cell) + 1) as [number, number, number];
  const grid = new Float32Array(dims[0] * dims[1] * dims[2]);
  const at = (x: number, y: number, z: number) => (x * dims[1] + y) * dims[2] + z;
  for (const a of all) {
    const g = a.c.map((v, k) => (v - lo[k]!) / cell), rr = a.r / cell;
    for (let x = Math.max(0, Math.floor(g[0]! - rr)); x <= Math.min(dims[0] - 1, Math.ceil(g[0]! + rr)); x++)
      for (let y = Math.max(0, Math.floor(g[1]! - rr)); y <= Math.min(dims[1] - 1, Math.ceil(g[1]! + rr)); y++)
        for (let z = Math.max(0, Math.floor(g[2]! - rr)); z <= Math.min(dims[2] - 1, Math.ceil(g[2]! + rr)); z++)
          if ((x - g[0]!) ** 2 + (y - g[1]!) ** 2 + (z - g[2]!) ** 2 <= rr * rr) grid[at(x, y, z)] = Math.min(1, grid[at(x, y, z)]! + 0.35);
  }
  const sample = (v: number[]) => {
    const g = v.map((x, k) => Math.floor((x - lo[k]!) / cell));
    return g.some((x, k) => x < 0 || x >= dims[k]!) ? 0 : grid[at(g[0]!, g[1]!, g[2]!)]!;
  };
  const march = (c: number[], d: number[], start: number, steps: number) => {
    let acc = 0;
    for (let i = 0; i < steps; i++) { const t = start + i * cell; acc += sample([c[0]! + d[0]! * t, c[1]! + d[1]! * t, c[2]! + d[2]! * t]); }
    return acc;
  };
  const hemi: number[][] = [];
  for (let i = 0; i < 10; i++) { const y = 1 - (i + 0.5) / 10, rr = Math.sqrt(1 - y * y), ph = i * 2.39996; hemi.push([Math.cos(ph) * rr, y, Math.sin(ph) * rr]); }
  const C = [0, 1, 2].map((k) => all.reduce((t, a) => t + a.c[k]!, 0) / all.length);
  const R = [0, 1, 2].map((k) => Math.max(...all.map((a) => Math.abs(a.c[k]! - C[k]!))) || 1);
  const L = shading.uniforms.compactShadeLight.value, l = [L.x, L.y, L.z];
  const od: number[] = [], aor: number[] = [];
  for (const a of all) {
    od.push(march(a.c, l, a.r + cell, 40));
    let occ = 0;
    for (const h of hemi) {
      const d = [h[0]!, h[1]!, h[2]!];
      if (d[0]! * (a.c[0] - C[0]!) / R[0]! + d[1]! * (a.c[1] - C[1]!) / R[1]! + d[2]! * (a.c[2] - C[2]!) / R[2]! < -0.3) d[1] = -d[1]!;
      occ += Math.min(1, march(a.c, d, a.r + 0.5 * cell, 6) / 3);
    }
    const depth = Math.hypot(...a.c.map((v, k) => (v - C[k]!) / R[k]!));
    aor.push((1 - occ / hemi.length) * (0.45 + 0.55 * Math.min(1, Math.max(0, (depth - 0.2) / 0.7))));
  }
  const pct = (v: number[], f: number) => [...v].sort((x, y) => x - y)[Math.floor(f * (v.length - 1))]!;
  const sigma = -Math.log(SHADE.shadowMedian) / Math.max(pct(od, 0.5), 1e-3), a10 = pct(aor, 0.1), a90 = pct(aor, 0.9);
  let k = 0;
  for (const mesh of meshes) {
    const width = 256, height = Math.max(1, Math.ceil(mesh.count / width)), data = new Float32Array(width * height * 4);
    for (let i = 0; i < mesh.count; i++, k++) {
      data[i * 4] = Math.exp(-sigma * od[k]!);
      data[i * 4 + 1] = SHADE.aoLow + (1 - SHADE.aoLow) * Math.min(1, Math.max(0, (aor[k]! - a10) / Math.max(a90 - a10, 1e-3)));
      data[i * 4 + 3] = 1;
    }
    const texture = new THREE.DataTexture(data, width, height, THREE.RGBAFormat, THREE.FloatType);
    texture.minFilter = texture.magFilter = THREE.NearestFilter; texture.needsUpdate = true;
    const material = mesh.material as THREE.Material, slot = shadeSlot(shading, material);
    slot.compactShadeTex.value?.dispose(); slot.compactShadeTex.value = texture; slot.compactShadeWidth.value = width;
    retainMaterialTextures(material, [texture]);
  }
  shading.uniforms.compactShadeCentre.value.set(C[0]!, C[1]!, C[2]!);
  shading.uniforms.compactShadeRadius.value.set(R[0]!, R[1]!, R[2]!);
  const gain = compactShadeToneGain(shell, atlas);
  shading.uniforms.compactShadeGain.value.set(...gain);
  shading.uniforms.compactShadeOn.value = 1;
  return { instances: all.length, shadowMedian: SHADE.shadowMedian };
}
/** Per-channel gain observed-shell mean / generated-atlas mean (sRGB), softened (gain^0.75, clipped 0.6..1.4); 1 when unreadable. */
function compactShadeToneGain(shell?: THREE.Texture | null, atlas?: THREE.Texture | null): [number, number, number] {
  const mean = (texture?: THREE.Texture | null, gate = false): number[] | null => {
    const image = texture?.image as CanvasImageSource & { width?: number; height?: number } | undefined;
    if (!image || !image.width || !image.height || typeof OffscreenCanvas === "undefined") return null;
    try {
      const size = 64, canvas = new OffscreenCanvas(size, size), context = canvas.getContext("2d");
      if (!context) return null;
      context.drawImage(image, 0, 0, size, size);
      const d = context.getImageData(0, 0, size, size).data, sum: [number, number, number] = [0, 0, 0]; let n = 0;
      for (let i = 0; i < d.length; i += 4) { if (gate && d[i + 3]! < 128) continue; sum[0] += d[i]!; sum[1] += d[i + 1]!; sum[2] += d[i + 2]!; n++; }
      return n ? sum.map((v) => v / n) : null;
    } catch { return null; }
  };
  const a = mean(shell, true), b = mean(atlas);
  if (!a || !b) return [1, 1, 1];
  return a.map((v, i) => Math.min(1.4, Math.max(0.6, (v / Math.max(b[i]!, 1)) ** 0.75))) as [number, number, number];
}
const SHADE_V = `
uniform vec3 compactShadeNative; uniform sampler2D compactShadeTex; uniform float compactShadeWidth;
varying vec3 vCompactShadeRay; varying vec3 vCompactShadeNative; varying vec3 vCompactShadeCentre; varying vec2 vCompactShadeTerms;`;
const SHADE_V_MAIN = `
{
  ${RAY}
  vCompactShadeRay = compactRay.z > 0.0 ? -compactRay : compactRay;
  vCompactShadeNative = mat3(modelViewMatrix) * compactShadeNative;
  vCompactShadeCentre = (instanceMatrix * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
  int compactW = int(compactShadeWidth);
  vCompactShadeTerms = texelFetch(compactShadeTex, ivec2(gl_InstanceID % compactW, gl_InstanceID / compactW), 0).rg;
}`;
const SHADE_F = `
uniform float compactShadeOn; uniform vec2 compactShadeBand; uniform vec3 compactShadeCentre; uniform vec3 compactShadeRadius;
uniform vec3 compactShadeLight; uniform vec3 compactShadeGain;
varying vec3 vCompactShadeRay; varying vec3 vCompactShadeNative; varying vec3 vCompactShadeCentre; varying vec2 vCompactShadeTerms;
float compactShadeSmootherstep(float angle) {
  float t = clamp((angle - compactShadeBand.x) / (compactShadeBand.y - compactShadeBand.x), 0.0, 1.0);
  return t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
}`;
const SHADE_F_COLOUR = `
if (compactShadeOn > 0.5) {
  float compactW = compactShadeSmootherstep(acos(clamp(dot(normalize(vCompactShadeRay), normalize(vCompactShadeNative)), -1.0, 1.0)));
  if (compactW > 0.0) {
    vec2 c0 = compactRect.xy + 0.5 * compactRect.zw, d = 0.3 * compactRect.zw;
    vec3 chartMean = 0.2 * (texture2D(compactFoliageAtlas, c0).rgb + texture2D(compactFoliageAtlas, c0 + d).rgb +
      texture2D(compactFoliageAtlas, c0 - d).rgb + texture2D(compactFoliageAtlas, c0 + vec2(d.x, -d.y)).rgb +
      texture2D(compactFoliageAtlas, c0 + vec2(-d.x, d.y)).rgb);
    vec3 grouped = mix(diffuseColor.rgb, diffuse * chartMean, ${SHADE.grouping.toFixed(2)});
    vec3 e = (vCompactShadeCentre - compactShadeCentre) / (compactShadeRadius * compactShadeRadius);
    vec3 n = length(e) > 1e-6 ? normalize(e) : vec3(0.0, 1.0, 0.0);
    float ndl = dot(n, compactShadeLight), lit = smoothstep(-0.15, 0.45, ndl);
    vec3 light = vec3(0.78, 0.88, 1.08) * (${SHADE.ambient.toFixed(2)} * vCompactShadeTerms.y) +
      vec3(1.10, 1.02, 0.84) * (${SHADE.direct.toFixed(2)} * lit * vCompactShadeTerms.x *
        (1.0 + ${SHADE.boost.toFixed(2)} * max(ndl, 0.0) * smoothstep(0.0, 0.6, n.y + 0.3)));
    diffuseColor.rgb = mix(diffuseColor.rgb, clamp(grouped * compactShadeGain * light, 0.0, 1.0), compactW);
  }
}`;

export function installCompactFoliageMaterial(material: THREE.Material, atlas: THREE.Texture,
  fade?: CompactFoliageViewFade, shading?: CompactFoliageShading): void {
  if (!physical(material) || !atlas?.isTexture || (fade && fade.role !== "back-fill"))
    throw new Error("Invalid compact foliage physical material");
  const prior = hooks.get(material);
  if (prior) {
    if (prior.kind !== "instanced-leaf" || prior.atlas !== atlas || !sameFade(prior.fade, fade) || prior.shading !== shading ||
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
    if (shading) {
      Object.assign(shader.uniforms, shading.uniforms, shadeSlot(shading, material));
      shader.vertexShader = shader.vertexShader.replace("#include <common>", "#include <common>" + SHADE_V)
        .replace("#include <project_vertex>", "#include <project_vertex>" + SHADE_V_MAIN);
      shader.fragmentShader = shader.fragmentShader.replace("#include <common>", "#include <common>" + SHADE_F);
      const colour = "diffuseColor.rgb = diffuse * texture2D(compactFoliageAtlas, compactRect.xy + vMapUv * compactRect.zw).rgb;";
      if (!shader.fragmentShader.includes(colour)) throw new Error("Compact foliage shading lost its colour hook");
      shader.fragmentShader = shader.fragmentShader.replace(colour, colour + SHADE_F_COLOUR);
    }
    if (fade) injectFade(shader, fade, fadeValues!);
  };
  material.customProgramCacheKey = () => `${COMPACT_FOLIAGE_EXTENSION}:1:sided:inferred${fadeKey(fade)}${shading ? ":shaded-v3" : ""}`;
  hooks.set(material, {
    kind: "instanced-leaf", atlas, ...(fade ? { fade } : {}), ...(shading ? { shading } : {}),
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
  else installCompactFoliageMaterial(target, hook.atlas!, hook.fade, hook.shading);
}

export function registerCompactFoliage(loader: GLTFLoader): GLTFLoader {
  loader.register((parser) => ({
    name: COMPACT_FOLIAGE_EXTENSION,
    async afterRoot(gltf) {
      const pending: Promise<void>[] = [];
      const fades: CompactFoliageViewFade[] = [];
      // A view-faded tree also gets its off-angle crown shading (one per model; filled once every leaf material is installed).
      let shading: CompactFoliageShading | undefined;
      const leaves: { mesh: THREE.InstancedMesh; atlas: Promise<THREE.Texture> }[] = [];
      let shellMap: THREE.Texture | null = null;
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
            shellMap = (material as THREE.MeshBasicMaterial).map;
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
          const atlasLoad = parser.getDependency("texture", contract.atlas.index) as Promise<THREE.Texture>;
          leaves.push({ mesh: object as THREE.InstancedMesh, atlas: atlasLoad });
          pending.push(atlasLoad.then((atlas: THREE.Texture) => {
            // `fades` is complete once the traversal has run, i.e. before any texture resolves.
            if (!shading && fades.length) shading = createCompactFoliageShading(fades[0]!);
            installCompactFoliageMaterial(material, atlas, contract.viewFade, fades.length ? shading : undefined);
          }));
        }
      });
      // A hand-over needs both sides, described for the same camera and band.
      if (fades.length && (!fades.some((f) => f.role === "shell") || !fades.some((f) => f.role === "back-fill") ||
          !fades.every((f) => sameCompactFoliageViewFade(f, fades[0]!))))
        throw new Error("Compact foliage view fade needs a shell and back-fill with one native camera and band");
      await Promise.all(pending);
      if (shading && leaves.length)
        bakeCompactFoliageShading(shading, leaves.map((l) => l.mesh), shellMap, await leaves[0]!.atlas);
    },
  }));
  return loader;
}

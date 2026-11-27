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

/** Off-angle crown shading of a view-faded tree's inferred leaves (leaf and back-fill instances), taken from the original art.
 * Per cluster, baked once in the loader by `bakeCompactFoliageShading` and independent of the view: the colour of the
 * light/shadow mass the cluster belongs to. Clusters on the art's visible surface (seen from the native camera) take the
 * low-passed observed-shell art at their native projection; hidden clusters take an inverse-distance blend of their nearest
 * visible clusters in 3D, so a mass that is dark in the art stays dark from the side and from behind. A small directional term
 * (crown-ellipsoid normal against the art's light, relative to the clusters the value came from) and the crown occlusion
 * (self-shadow along that light and interior AO, a grey multiplier) are the generated parts; one exposure per crown keeps its
 * overall value at the art's.
 * In the fragment the leaf texel keeps its own detail (value contrast raised toward the art) and is scaled so its chart mean
 * meets the cluster's colour; the result is mixed in by the tree's view weight w (exactly 0 at the native camera), so the
 * native picture is unchanged. Rotating the camera changes which clusters are seen, never their colour (once w = 1).
 * One object per tree, shared by its leaf materials; uniforms are filled after loading. */
export type CompactFoliageShading = {
  nativeDirection: [number, number, number];
  band: [number, number];
  uniforms: {
    compactShadeOn: { value: number };
    compactShadeNative: { value: THREE.Vector3 };
    compactShadeBand: { value: THREE.Vector2 };
  };
  /** Per material: the baked per-instance texture (rgb = linear target colour) and its width. */
  perMaterial: WeakMap<THREE.Material, { compactShadeTex: { value: THREE.Texture | null }; compactShadeWidth: { value: number } }>;
};
/** Light the C02/C03 art implies (trunks lit on the right in ~65% of rows): upper right, toward the native camera, in the leaf
 * nodes' local (Y-up display) frame. Only drives the small directional term of hidden clusters. */
export const COMPACT_SHADE_LIGHT: [number, number, number] = [0.6, 0.7, 0.45];
/** lowpass: Gaussian sigma (art pixels) of a light/shadow mass; bright: exponent of the luminance weight of the low-pass;
 * occlusion: exponent on the crown self-shadow x AO multiplier (1 = v3 strength; calibration shadowMedian, aoLow); exposure:
 * crown mean luminance relative to the art's plain mean; contrast: exponent on the leaf texel's value relative to its chart
 * mean (the art is more contrasted than the generated charts); directional: largest
 * relative change of a hidden cluster from the art's light; neighbours: visible clusters blended into a hidden one; gain: clamp
 * of the per-channel target / chart-mean scale. */
export const COMPACT_ART_SHADE = { lowpass: 4, bright: 0.5, contrast: 1.6, occlusion: 1.5, exposure: 0.75, shadowMedian: 0.38, aoLow: 0.35, directional: 0.2, neighbours: 12, gainLow: 0.2, gainHigh: 3.0 };

export function createCompactFoliageShading(fade: CompactFoliageViewFade): CompactFoliageShading {
  const band = compactFadeBandRadians(fade);
  return {
    nativeDirection: fade.nativeDirection, band,
    uniforms: {
      compactShadeOn: { value: 0 },
      compactShadeNative: { value: new THREE.Vector3(...fade.nativeDirection) },
      compactShadeBand: { value: new THREE.Vector2(...band) },
    },
    perMaterial: new WeakMap(),
  };
}
function shadeSlot(shading: CompactFoliageShading, material: THREE.Material) {
  let slot = shading.perMaterial.get(material);
  if (!slot) { slot = { compactShadeTex: { value: null }, compactShadeWidth: { value: 1 } }; shading.perMaterial.set(material, slot); }
  return slot;
}

/** Straight sRGB RGBA bytes, rows top-down (glTF UV origin top-left). */
export type CompactArtImage = { width: number; height: number; data: ArrayLike<number> };
/** Observed-shell triangles in the leaves' frame with their art. */
export type CompactArtShell = { positions: ArrayLike<number>; uvs: ArrayLike<number>; index: ArrayLike<number> | null; image: CompactArtImage };
export type CompactArtCluster = { c: [number, number, number]; r: number };

const SRGB_TO_LINEAR = Array.from({ length: 256 }, (_, i) => {
  const c = i / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
});

/** Per-cluster crown occlusion (view independent): self-shadow = exp(-sigma x optical depth along the light) through a 48-cell
 * occupancy grid of the crown, sigma calibrated so the median cluster gets `shadowMedian`; ambient occlusion = open share of 10
 * short hemisphere rays x depth in the crown, remapped p10..p90 -> aoLow..1. */
export function compactCrownOcclusion(all: CompactArtCluster[], light: readonly [number, number, number]) {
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
  const L = new THREE.Vector3(...light).normalize(), l = [L.x, L.y, L.z];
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
  const sigma = -Math.log(COMPACT_ART_SHADE.shadowMedian) / Math.max(pct(od, 0.5), 1e-3), a10 = pct(aor, 0.1), a90 = pct(aor, 0.9);
  const { aoLow } = COMPACT_ART_SHADE;
  return {
    shadow: od.map((v) => Math.exp(-sigma * v)),
    ao: aor.map((v) => aoLow + (1 - aoLow) * Math.min(1, Math.max(0, (v - a10) / Math.max(a90 - a10, 1e-3)))),
  };
}

/** Per-cluster linear colour from the art (see `CompactFoliageShading`). The art is rebuilt in the native camera's image plane
 * (one cell per art pixel: the native camera is orthographic at one pixel per unit) by rasterising the shell with its texture
 * (alpha cutout 0.5, nearest surface wins), then low-passed by a normalised Gaussian. */
export function bakeCompactFoliageArtValues(clusters: CompactArtCluster[], shells: CompactArtShell[],
  nativeDirection: readonly [number, number, number], light: readonly [number, number, number]) {
  if (!clusters.length) throw new Error("Compact foliage art shading needs clusters");
  if (!shells.length) throw new Error("Compact foliage art shading needs the observed shell");
  const d = new THREE.Vector3(...nativeDirection).normalize();
  const u = new THREE.Vector3(0, 1, 0).cross(d);
  if (u.lengthSq() < 1e-8) u.set(1, 0, 0).cross(d);
  u.normalize();
  const v = new THREE.Vector3().crossVectors(d, u).normalize();
  const project = (x: number, y: number, z: number): [number, number, number] =>
    [u.x * x + u.y * y + u.z * z, v.x * x + v.y * y + v.z * z, d.x * x + d.y * y + d.z * z];
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const shell of shells) for (let i = 0; i + 2 < shell.positions.length; i += 3) {
    const [x, y] = project(shell.positions[i]!, shell.positions[i + 1]!, shell.positions[i + 2]!);
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  if (!Number.isFinite(x0)) throw new Error("Compact foliage observed shell has no vertices");
  const ox = Math.floor(x0) - 2, oy = Math.floor(y0) - 2, W = Math.ceil(x1) + 3 - ox, H = Math.ceil(y1) + 3 - oy;
  if (W * H > 16_000_000) throw new Error(`Compact foliage observed shell image plane too large (${W}x${H})`);
  const depth = new Float32Array(W * H).fill(Infinity), rgb = new Float32Array(W * H * 3);
  for (const shell of shells) {
    const { width: IW, height: IH, data } = shell.image;
    const count = shell.index ? shell.index.length : shell.positions.length / 3;
    const p = [0, 0, 0].map(() => [0, 0, 0] as [number, number, number]), t = [0, 0, 0].map(() => [0, 0] as [number, number]);
    for (let k = 0; k + 2 < count; k += 3) {
      for (let j = 0; j < 3; j++) {
        const i = shell.index ? shell.index[k + j]! : k + j;
        p[j] = project(shell.positions[i * 3]!, shell.positions[i * 3 + 1]!, shell.positions[i * 3 + 2]!);
        t[j] = [shell.uvs[i * 2]!, shell.uvs[i * 2 + 1]!];
      }
      const [a, b, c] = p as [[number, number, number], [number, number, number], [number, number, number]];
      const area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (Math.abs(area) < 1e-9) continue;
      const cx0 = Math.max(0, Math.floor(Math.min(a[0], b[0], c[0]) - ox - 0.5)), cx1 = Math.min(W - 1, Math.ceil(Math.max(a[0], b[0], c[0]) - ox - 0.5));
      const cy0 = Math.max(0, Math.floor(Math.min(a[1], b[1], c[1]) - oy - 0.5)), cy1 = Math.min(H - 1, Math.ceil(Math.max(a[1], b[1], c[1]) - oy - 0.5));
      for (let cy = cy0; cy <= cy1; cy++) for (let cx = cx0; cx <= cx1; cx++) {
        const px = ox + cx + 0.5, py = oy + cy + 0.5;
        const l0 = ((b[0] - px) * (c[1] - py) - (b[1] - py) * (c[0] - px)) / area;
        const l1 = ((c[0] - px) * (a[1] - py) - (c[1] - py) * (a[0] - px)) / area, l2 = 1 - l0 - l1;
        if (l0 < -1e-6 || l1 < -1e-6 || l2 < -1e-6) continue;
        const z = l0 * a[2] + l1 * b[2] + l2 * c[2], cell = cy * W + cx;
        if (z >= depth[cell]!) continue;
        const tu = l0 * t[0]![0] + l1 * t[1]![0] + l2 * t[2]![0], tv = l0 * t[0]![1] + l1 * t[1]![1] + l2 * t[2]![1];
        const ix = Math.min(IW - 1, Math.max(0, Math.floor(tu * IW))), iy = Math.min(IH - 1, Math.max(0, Math.floor(tv * IH)));
        const o = (iy * IW + ix) * 4;
        if (data[o + 3]! < 128) continue;
        depth[cell] = z;
        rgb[cell * 3] = SRGB_TO_LINEAR[data[o]!]!; rgb[cell * 3 + 1] = SRGB_TO_LINEAR[data[o + 1]!]!; rgb[cell * 3 + 2] = SRGB_TO_LINEAR[data[o + 2]!]!;
      }
    }
  }
  // Brightness-weighted normalised Gaussian low-pass: (rgb x weight, weight, coverage, plain luminance), weight = (luminance + 0.01)^bright, so a
  // mass reads as its lit leaves rather than as the mean with the dark gaps between them (bright tops stay bright).
  const S = COMPACT_ART_SHADE.lowpass, R = Math.ceil(3 * S), kernel = Array.from({ length: 2 * R + 1 }, (_, i) => Math.exp(-((i - R) ** 2) / (2 * S * S)));
  const C5 = 6;
  let acc = new Float32Array(W * H * C5);
  for (let i = 0; i < W * H; i++) if (depth[i]! < Infinity) {
    const r = rgb[i * 3]!, g = rgb[i * 3 + 1]!, b = rgb[i * 3 + 2]!;
    const w = (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.01) ** COMPACT_ART_SHADE.bright;
    acc.set([r * w, g * w, b * w, w, 1, 0.2126 * r + 0.7152 * g + 0.0722 * b], i * C5);
  }
  for (const [dx, dy] of [[1, 0], [0, 1]] as const) {
    const out = new Float32Array(W * H * C5);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const o = (y * W + x) * C5;
      for (let k = -R; k <= R; k++) {
        const sx = x + dx * k, sy = y + dy * k;
        if (sx < 0 || sy < 0 || sx >= W || sy >= H) continue;
        const p = (sy * W + sx) * C5, f = kernel[k + R]!;
        for (let c = 0; c < C5; c++) out[o + c] = out[o + c]! + acc[p + c]! * f;
      }
    }
    acc = out;
  }
  const kernelSum = kernel.reduce((s, x) => s + x, 0) ** 2;
  /** Brightness-weighted colour and plain (unweighted) mean luminance of the mass at a native-plane point. */
  const lowpass = (x: number, y: number): [number, number, number, number] | null => {
    const fx = x - ox - 0.5, fy = y - oy - 0.5, ix = Math.floor(fx), iy = Math.floor(fy), ax = fx - ix, ay = fy - iy;
    if (fx < 0 || fy < 0 || fx > W - 1 || fy > H - 1) return null;
    const sum = new Float64Array(C5);
    for (const [jx, jy, f] of [[0, 0, (1 - ax) * (1 - ay)], [1, 0, ax * (1 - ay)], [0, 1, (1 - ax) * ay], [1, 1, ax * ay]] as const) {
      const cx = Math.min(W - 1, Math.max(0, ix + jx)), cy = Math.min(H - 1, Math.max(0, iy + jy)), o = (cy * W + cx) * C5;
      for (let k = 0; k < C5; k++) sum[k] = sum[k]! + acc[o + k]! * f;
    }
    // Under a fifth of the kernel covered: too far from the art to read a mass.
    return sum[4]! < 0.2 * kernelSum ? null : [sum[0]! / sum[3]!, sum[1]! / sum[3]!, sum[2]! / sum[3]!, sum[5]! / sum[4]!];
  };
  // Front surface near a cell (nearest covered depth in a 5x5 window).
  const front = (x: number, y: number) => {
    const cx = Math.floor(x - ox), cy = Math.floor(y - oy); let z = Infinity;
    for (let j = -2; j <= 2; j++) for (let i = -2; i <= 2; i++) {
      const sx = cx + i, sy = cy + j;
      if (sx >= 0 && sy >= 0 && sx < W && sy < H) z = Math.min(z, depth[sy * W + sx]!);
    }
    return z;
  };
  const n = clusters.length, colour = new Float32Array(n * 3), visible = new Uint8Array(n);
  let behind = 0, off = 0, covered = 0, artLum = 0;
  for (let i = 0; i < depth.length; i++) if (depth[i]! < Infinity) covered++;
  // A cluster reads the art when its centre lies within its radius plus a fifth of the crown's depth behind the art surface.
  const along = clusters.map((a) => project(...a.c)[2]), thickness = Math.max(...along) - Math.min(...along);
  for (let i = 0; i < n; i++) {
    const { c, r } = clusters[i]!, [x, y, z] = project(...c);
    if (z > front(x, y) + r + 2 + 0.2 * thickness) { behind++; continue; }
    const value = lowpass(x, y);
    if (!value) { off++; continue; }
    visible[i] = 1; colour.set(value.slice(0, 3), i * 3); artLum += value[3];
  }
  const seen = [...visible.keys()].filter((i) => visible[i]);
  const stats = { clusters: n, visible: seen.length, behind, off, covered, plane: [W, H, ox, oy] };
  if (seen.length < Math.max(8, 0.03 * n)) return { colour: null, stats };
  // Directional term relative to the art: crown-ellipsoid normal against the light.
  const C = [0, 1, 2].map((k) => clusters.reduce((s, a) => s + a.c[k]!, 0) / n);
  const Rad = [0, 1, 2].map((k) => Math.max(...clusters.map((a) => Math.abs(a.c[k]! - C[k]!))) || 1);
  const L = new THREE.Vector3(...light).normalize();
  const ndl = clusters.map((a) => {
    const e = new THREE.Vector3(...([0, 1, 2].map((k) => (a.c[k]! - C[k]!) / (Rad[k]! * Rad[k]!)) as [number, number, number]));
    return e.lengthSq() > 1e-12 ? e.normalize().dot(L) : 0;
  });
  const K = Math.min(COMPACT_ART_SHADE.neighbours, seen.length);
  const best = new Float64Array(K), bestAt = new Int32Array(K);
  for (let i = 0; i < n; i++) {
    if (visible[i]) continue;
    best.fill(Infinity); bestAt.fill(-1);
    const a = clusters[i]!.c;
    for (const j of seen) {
      const b = clusters[j]!.c, dd = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;
      if (dd >= best[K - 1]!) continue;
      let k = K - 1;
      while (k > 0 && best[k - 1]! > dd) { best[k] = best[k - 1]!; bestAt[k] = bestAt[k - 1]!; k--; }
      best[k] = dd; bestAt[k] = j;
    }
    let w = 0, r = 0, g = 0, b = 0, source = 0;
    for (let k = 0; k < K; k++) {
      const j = bestAt[k]!, f = 1 / (best[k]! + 1);
      w += f; r += colour[j * 3]! * f; g += colour[j * 3 + 1]! * f; b += colour[j * 3 + 2]! * f; source += ndl[j]! * f;
    }
    const scale = 1 + COMPACT_ART_SHADE.directional * Math.max(-1, Math.min(1, ndl[i]! - source / w));
    colour[i * 3] = (r / w) * scale; colour[i * 3 + 1] = (g / w) * scale; colour[i * 3 + 2] = (b / w) * scale;
  }
  // Crown occlusion as a grey multiplier (keeps the art's hue): (self-shadow x AO)^occlusion. Then one exposure for the whole
  // crown: the luminance mean over all clusters, each weighted by how exposed it is (1 on the art surface, else its AO openness),
  // meets `exposure` x the art's plain mean luminance under the visible clusters, so seen from any side the crown keeps the art's
  // value (the brightness-weighted colours and the occlusion change hue and depth, not overall brightness).
  const { shadow, ao } = compactCrownOcclusion(clusters, light);
  let weighted = 0, weights = 0;
  for (let i = 0; i < n; i++) {
    const occlusion = (shadow[i]! * ao[i]!) ** COMPACT_ART_SHADE.occlusion;
    for (let k = 0; k < 3; k++) colour[i * 3 + k] = colour[i * 3 + k]! * occlusion;
    const v = visible[i] ? 1 : ao[i]!;
    weighted += v * (0.2126 * colour[i * 3]! + 0.7152 * colour[i * 3 + 1]! + 0.0722 * colour[i * 3 + 2]!); weights += v;
  }
  const exposure = (COMPACT_ART_SHADE.exposure * artLum / seen.length) / Math.max(weighted / weights, 1e-6);
  for (let i = 0; i < n * 3; i++) colour[i] = colour[i]! * exposure;
  return { colour, stats };
}

/** Bake the per-cluster art colours of one tree from its leaf (and back-fill) instances and observed shell, then switch its
 * shading on. Instances and shell positions must already be in one frame (the leaves' local frame). */
export function bakeCompactFoliageShading(shading: CompactFoliageShading, meshes: THREE.InstancedMesh[],
  shells: CompactArtShell[]): { instances: number; visible: number } {
  const m = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), s = new THREE.Vector3();
  const all: CompactArtCluster[] = [];
  for (const mesh of meshes) for (let i = 0; i < mesh.count; i++) {
    mesh.getMatrixAt(i, m); m.decompose(p, q, s); all.push({ c: [p.x, p.y, p.z], r: 0.42 * Math.max(s.x, s.y, s.z) });
  }
  if (!all.length) throw new Error("Compact foliage shading needs instances");
  const { colour, stats } = bakeCompactFoliageArtValues(all, shells, shading.nativeDirection, COMPACT_SHADE_LIGHT);
  if (!colour) {
    // The observed shell covers too little of this crown to read its masses: the leaves keep their own charts.
    console.warn("Compact foliage art shading skipped: too few clusters on the observed art", stats);
    return { instances: all.length, visible: stats.visible };
  }
  let k = 0;
  for (const mesh of meshes) {
    const width = 256, height = Math.max(1, Math.ceil(mesh.count / width)), data = new Float32Array(width * height * 4);
    for (let i = 0; i < mesh.count; i++, k++) {
      data[i * 4] = colour[k * 3]!; data[i * 4 + 1] = colour[k * 3 + 1]!; data[i * 4 + 2] = colour[k * 3 + 2]!; data[i * 4 + 3] = 1;
    }
    const texture = new THREE.DataTexture(data, width, height, THREE.RGBAFormat, THREE.FloatType);
    texture.minFilter = texture.magFilter = THREE.NearestFilter; texture.needsUpdate = true;
    const material = mesh.material as THREE.Material, slot = shadeSlot(shading, material);
    slot.compactShadeTex.value?.dispose(); slot.compactShadeTex.value = texture; slot.compactShadeWidth.value = width;
    const atlas = hooks.get(material)?.atlas;
    retainMaterialTextures(material, atlas ? [atlas, texture] : [texture]);
  }
  shading.uniforms.compactShadeOn.value = 1;
  return { instances: all.length, visible: stats.visible };
}
const SHADE_V = `
uniform vec3 compactShadeNative; uniform sampler2D compactShadeTex; uniform float compactShadeWidth;
varying vec3 vCompactShadeRay; varying vec3 vCompactShadeNative; varying vec3 vCompactShadeTarget;`;
const SHADE_V_MAIN = `
{
  ${RAY}
  vCompactShadeRay = compactRay.z > 0.0 ? -compactRay : compactRay;
  vCompactShadeNative = mat3(modelViewMatrix) * compactShadeNative;
  int compactW = int(compactShadeWidth);
  vCompactShadeTarget = texelFetch(compactShadeTex, ivec2(gl_InstanceID % compactW, gl_InstanceID / compactW), 0).rgb;
}`;
const SHADE_F = `
uniform float compactShadeOn; uniform vec2 compactShadeBand;
varying vec3 vCompactShadeRay; varying vec3 vCompactShadeNative; varying vec3 vCompactShadeTarget;
float compactShadeSmootherstep(float angle) {
  float t = clamp((angle - compactShadeBand.x) / (compactShadeBand.y - compactShadeBand.x), 0.0, 1.0);
  return t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
}`;
const glsl = (x: number) => x.toFixed(3);
const SHADE_F_COLOUR = `
if (compactShadeOn > 0.5) {
  float compactW = compactShadeSmootherstep(acos(clamp(dot(normalize(vCompactShadeRay), normalize(vCompactShadeNative)), -1.0, 1.0)));
  if (compactW > 0.0) {
    vec2 c0 = compactRect.xy + 0.5 * compactRect.zw, d = 0.3 * compactRect.zw;
    vec3 chartMean = 0.2 * (texture2D(compactFoliageAtlas, c0).rgb + texture2D(compactFoliageAtlas, c0 + d).rgb +
      texture2D(compactFoliageAtlas, c0 - d).rgb + texture2D(compactFoliageAtlas, c0 + vec2(d.x, -d.y)).rgb +
      texture2D(compactFoliageAtlas, c0 + vec2(-d.x, d.y)).rgb);
    // Leaf detail relative to its chart mean, its value contrast raised toward the art's (luminance exponent).
    vec3 detail = diffuseColor.rgb / max(diffuse * chartMean, vec3(1e-3));
    float lumDetail = max(dot(detail * chartMean, vec3(0.2126, 0.7152, 0.0722)) / max(dot(chartMean, vec3(0.2126, 0.7152, 0.0722)), 1e-3), 1e-3);
    detail *= pow(lumDetail, ${glsl(COMPACT_ART_SHADE.contrast - 1)});
    vec3 target = clamp(vCompactShadeTarget / max(chartMean, vec3(1e-3)), ${glsl(COMPACT_ART_SHADE.gainLow)}, ${glsl(COMPACT_ART_SHADE.gainHigh)}) * chartMean;
    diffuseColor.rgb = mix(diffuseColor.rgb, clamp(diffuse * target * detail, 0.0, 1.0), compactW);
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
  material.customProgramCacheKey = () => `${COMPACT_FOLIAGE_EXTENSION}:1:sided:inferred${fadeKey(fade)}${shading ? ":shaded-art-v1" : ""}`;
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

/** The observed shell's art as straight sRGB bytes. Throws when the image cannot be read (no fallback lighting). */
function readCompactArtImage(texture: THREE.Texture | null): CompactArtImage {
  const image = texture?.image as (CanvasImageSource & { width?: number; height?: number }) | undefined;
  if (!texture?.isTexture || !image?.width || !image.height) throw new Error("Compact foliage shell has no readable art image");
  if (texture.flipY) throw new Error("Compact foliage shell art must keep glTF UV orientation (flipY false)");
  if (typeof OffscreenCanvas === "undefined") throw new Error("Compact foliage art shading needs OffscreenCanvas");
  const canvas = new OffscreenCanvas(image.width, image.height), context = canvas.getContext("2d");
  if (!context) throw new Error("Compact foliage art shading cannot read the shell image");
  context.drawImage(image, 0, 0);
  const data = context.getImageData(0, 0, image.width, image.height).data;
  return { width: image.width, height: image.height, data };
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
      const shells: { object: THREE.Mesh; map: THREE.Texture }[] = [];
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
            if (Array.isArray(object.material)) throw new Error("A compact foliage shell must have one material");
            shells.push({ object, map: (material as THREE.MeshBasicMaterial).map! });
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
      if (shading && leaves.length) {
        // Instances and shell in the first leaf node's frame (the frame of the fade's native direction).
        for (const scene of gltf.scenes) scene.updateMatrixWorld(true);
        const toFrame = leaves[0]!.mesh.matrixWorld.clone().invert();
        for (const { mesh } of leaves.slice(1)) {
          const relative = toFrame.clone().multiply(mesh.matrixWorld);
          if (!relative.equals(new THREE.Matrix4()))
            throw new Error("Compact foliage leaf meshes of one tree must share a frame"); // TODO: transform instead if a model needs it
        }
        const art = shells.map(({ object, map }) => {
          const geometry = object.geometry, position = geometry.getAttribute("position"), uv = geometry.getAttribute("uv");
          const relative = toFrame.clone().multiply(object.matrixWorld), v = new THREE.Vector3();
          const positions = new Float32Array(position.count * 3), uvs = new Float32Array(uv.count * 2);
          for (let i = 0; i < position.count; i++) {
            v.fromBufferAttribute(position, i).applyMatrix4(relative); positions.set([v.x, v.y, v.z], i * 3);
            uvs[i * 2] = uv.getX(i); uvs[i * 2 + 1] = uv.getY(i);
          }
          return { positions, uvs, index: geometry.index ? geometry.index.array : null, image: readCompactArtImage(map) };
        });
        bakeCompactFoliageShading(shading, leaves.map((l) => l.mesh), art);
      }
    },
  }));
  return loader;
}

/** Strict, renderer-independent definition of the `RLE_compact_foliage` v1
 * material contract. Anything not listed here is unsupported and must throw.
 *
 * TODO: app/src/compact-foliage.ts carries its own copy of the contract parser
 * and chart validation (it predates this module). Make the app import these
 * definitions so the two cannot drift. */

export const COMPACT_FOLIAGE_EXTENSION = "RLE_compact_foliage";
export const GPU_INSTANCING_EXTENSION = "EXT_mesh_gpu_instancing";

export type CompactFoliageContract = {
  version: 1;
  kind: "sided-instanced-leaf";
  atlas: { index: number };
  ownership: "inferred";
  cutout: { kind: "radial-smoothstep"; inner: 0.6; outer: 1; threshold: 0.5 };
  /** Opt-in. Absent: the leaves draw from every direction, exactly as before. */
  viewFade?: CompactFoliageViewFade & { role: "back-fill" };
};

/** View-dependent hand-over between the observed shell and inferred back-fill.
 *
 * `angle` (degrees) lies between the ray the current camera casts through a
 * fragment and `nativeDirection`, the native camera's projection ray (pointing
 * away from the camera) in the local frame of the node that draws the material.
 * The displayed weight eases over a band wider than the authored one:
 * `w = smootherstep(band.start * 0.5, band.end * 1.6, angle)` (8..25 authored ->
 * 4..40 degrees displayed). A fragment is kept against a threshold `s` in
 * (0.02, 0.98): mostly a hash of the shell's ~6-unit local-position chunk or of
 * the back-fill cluster's instance centre, plus 15% of the `bayer4x4-screen`
 * dither to soften chunk edges; the shell keeps it while `w < s`, the back-fill
 * while `w >= s`. Below `band.start * 0.5` the shell is untouched and every
 * back-fill fragment is discarded, so the native picture never changes. The same
 * weight gates the leaves' off-angle crown shading (app compact-foliage.ts). */
export type CompactFoliageViewFade = {
  version: 1;
  role: "back-fill" | "shell";
  nativeDirection: [number, number, number];
  band: { kind: "view-angle-smoothstep-deg"; start: number; end: number };
  dither: "bayer4x4-screen";
};

/** Observed source patches that fade out away from the native camera. Ordinary
 * (non-instanced) geometry with its own base map and observed COLOR_0. */
export type CompactFoliageShellContract = {
  version: 1;
  kind: "observed-shell";
  ownership: "observed";
  viewFade: CompactFoliageViewFade & { role: "shell" };
};

export type CompactFoliageMaterialContract = CompactFoliageContract | CompactFoliageShellContract;

/** Crossed-card planes addressed by the per-vertex plane attribute. */
export const COMPACT_FOLIAGE_PLANES = 3;
export const COMPACT_FOLIAGE_SIDES = ["FRONT", "BACK"] as const;
export type CompactFoliageSide = (typeof COMPACT_FOLIAGE_SIDES)[number];
/** glTF primitive attribute holding the plane number of each base vertex. */
export const COMPACT_FOLIAGE_PLANE_ATTRIBUTE = "_RLEPLANE";
export const compactFoliageChartAttribute = (side: CompactFoliageSide, plane: number): string =>
  `_RLE_${side}${plane}`;
/** The six per-instance atlas rectangles (x, y, width, height in atlas UV). */
export const COMPACT_FOLIAGE_CHART_ATTRIBUTES: readonly string[] = Array.from(
  { length: COMPACT_FOLIAGE_PLANES },
  (_, plane) => COMPACT_FOLIAGE_SIDES.map((side) => compactFoliageChartAttribute(side, plane)),
).flat();

function keys(value: unknown, expected: string[]): asserts value is Record<string, unknown> {
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.keys(value).sort().join() !== [...expected].sort().join()
  )
    throw new Error("Invalid compact foliage contract fields");
}

/** Native view directions are stored as JSON numbers of a unit vector. */
const UNIT_TOLERANCE = 1e-6;

export function parseCompactFoliageViewFade(value: unknown): CompactFoliageViewFade {
  keys(value, ["version", "role", "nativeDirection", "band", "dither"]);
  keys(value.band, ["kind", "start", "end"]);
  const direction = value.nativeDirection;
  const { start, end } = value.band;
  if (
    value.version !== 1 ||
    (value.role !== "back-fill" && value.role !== "shell") ||
    !Array.isArray(direction) ||
    direction.length !== 3 ||
    !direction.every((v) => typeof v === "number" && Number.isFinite(v)) ||
    Math.abs(Math.hypot(...(direction as number[])) - 1) > UNIT_TOLERANCE ||
    value.band.kind !== "view-angle-smoothstep-deg" ||
    typeof start !== "number" ||
    typeof end !== "number" ||
    // A zero start would let float noise at the native camera move pixels.
    !(start > 0) ||
    !(end > start) ||
    !(end <= 90) ||
    value.dither !== "bayer4x4-screen"
  )
    throw new Error("Unsupported compact foliage view fade");
  return structuredClone(value) as CompactFoliageViewFade;
}

/** Shell and back-fill of one asset must describe the same native camera and band. */
export function sameCompactFoliageViewFade(a: CompactFoliageViewFade, b: CompactFoliageViewFade) {
  return (
    a.version === b.version &&
    a.dither === b.dither &&
    a.band.kind === b.band.kind &&
    a.band.start === b.band.start &&
    a.band.end === b.band.end &&
    a.nativeDirection.every((v, i) => v === b.nativeDirection[i])
  );
}

/** Weight of the back-fill (and `1 - w` of the shell) at a view angle in degrees. */
export function compactFoliageViewFadeWeight(fade: CompactFoliageViewFade, angleDeg: number) {
  const t = Math.max(0, Math.min(1, (angleDeg - fade.band.start) / (fade.band.end - fade.band.start)));
  return t * t * (3 - 2 * t);
}

/** Any material carrying the extension: an instanced leaf (optionally back-fill) or a faded shell. */
export function parseCompactFoliageMaterialContract(value: unknown): CompactFoliageMaterialContract {
  if (value && typeof value === "object" && (value as Record<string, unknown>).kind === "observed-shell") {
    keys(value, ["version", "kind", "ownership", "viewFade"]);
    if (value.version !== 1 || value.ownership !== "observed")
      throw new Error("Unsupported compact foliage shell contract");
    const viewFade = parseCompactFoliageViewFade(value.viewFade);
    if (viewFade.role !== "shell") throw new Error("A compact foliage shell must fade as the shell");
    return { version: 1, kind: "observed-shell", ownership: "observed", viewFade: viewFade as CompactFoliageShellContract["viewFade"] };
  }
  return parseCompactFoliageContract(value);
}

export function parseCompactFoliageContract(value: unknown): CompactFoliageContract {
  const fade =
    value && typeof value === "object" && !Array.isArray(value) && "viewFade" in value;
  keys(value, ["version", "kind", "atlas", "ownership", "cutout", ...(fade ? ["viewFade"] : [])]);
  if (fade) {
    const viewFade = parseCompactFoliageViewFade(value.viewFade);
    // Only inferred back-fill fades in; ordinary leaves never fade.
    if (viewFade.role !== "back-fill")
      throw new Error("Instanced compact foliage can only fade in as back-fill");
  }
  keys(value.atlas, ["index"]);
  keys(value.cutout, ["kind", "inner", "outer", "threshold"]);
  if (
    value.version !== 1 ||
    value.kind !== "sided-instanced-leaf" ||
    value.ownership !== "inferred" ||
    !Number.isSafeInteger(value.atlas.index) ||
    (value.atlas.index as number) < 0 ||
    value.cutout.kind !== "radial-smoothstep" ||
    value.cutout.inner !== 0.6 ||
    value.cutout.outer !== 1 ||
    value.cutout.threshold !== 0.5
  )
    throw new Error("Unsupported compact foliage contract");
  return structuredClone(value) as CompactFoliageContract;
}

/** An atlas rectangle must be finite, non-empty and inside the atlas. */
export function assertCompactFoliageChart(x: number, y: number, w: number, h: number): void {
  if (
    ![x, y, w, h].every(Number.isFinite) ||
    x < 0 ||
    y < 0 ||
    w <= 0 ||
    h <= 0 ||
    x + w > 1.000001 ||
    y + h > 1.000001
  )
    throw new Error("Compact foliage chart lies outside its atlas");
}

/** Physical opacity the contract shader multiplies into the base-map alpha at
 * base-card coordinate (u, v): `1 - smoothstep(inner, outer, |2uv - 1|^2)`. */
export function compactFoliageCutoutAlpha(
  cutout: CompactFoliageContract["cutout"],
  u: number,
  v: number,
): number {
  const qx = u * 2 - 1,
    qy = v * 2 - 1;
  const t = Math.max(
    0,
    Math.min(1, (qx * qx + qy * qy - cutout.inner) / (cutout.outer - cutout.inner)),
  );
  return 1 - t * t * (3 - 2 * t);
}

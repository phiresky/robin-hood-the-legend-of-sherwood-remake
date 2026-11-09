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
};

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

export function parseCompactFoliageContract(value: unknown): CompactFoliageContract {
  keys(value, ["version", "kind", "atlas", "ownership", "cutout"]);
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

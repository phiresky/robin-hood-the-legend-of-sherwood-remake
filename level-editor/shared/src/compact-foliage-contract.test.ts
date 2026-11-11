import test from "node:test";
import assert from "node:assert/strict";
import {
  compactFoliageViewFadeWeight,
  parseCompactFoliageContract,
  parseCompactFoliageMaterialContract,
  parseCompactFoliageViewFade,
  sameCompactFoliageViewFade,
} from "./compact-foliage-contract.ts";

const leaf = {
  version: 1, kind: "sided-instanced-leaf", atlas: { index: 3 }, ownership: "inferred",
  cutout: { kind: "radial-smoothstep", inner: 0.6, outer: 1, threshold: 0.5 },
};
const s = Math.sin((35 * Math.PI) / 180), c = Math.cos((35 * Math.PI) / 180);
const fade = (role: string) => ({
  version: 1, role, nativeDirection: [0, -s, -c],
  band: { kind: "view-angle-smoothstep-deg", start: 8, end: 25 }, dither: "bayer4x4-screen",
});

test("a leaf contract without the opt-in field parses exactly as before", () => {
  assert.deepEqual(parseCompactFoliageContract(leaf), leaf);
  assert.equal("viewFade" in parseCompactFoliageContract(leaf), false);
  assert.deepEqual(parseCompactFoliageMaterialContract(leaf), leaf);
});

test("back-fill and shell carry a validated fade; anything else fails closed", () => {
  const backFill = { ...leaf, viewFade: fade("back-fill") };
  assert.deepEqual(parseCompactFoliageContract(backFill), backFill);
  const shell = { version: 1, kind: "observed-shell", ownership: "observed", viewFade: fade("shell") };
  assert.deepEqual(parseCompactFoliageMaterialContract(shell), shell);
  // Ordinary leaves never fade out, a shell never fades in, a shell is never instanced leaf data.
  assert.throws(() => parseCompactFoliageContract({ ...leaf, viewFade: fade("shell") }), /back-fill/);
  assert.throws(() => parseCompactFoliageMaterialContract({ ...shell, viewFade: fade("back-fill") }), /as the shell/);
  assert.throws(() => parseCompactFoliageContract(shell), /fields/);
  assert.throws(() => parseCompactFoliageMaterialContract({ ...shell, ownership: "inferred" }), /shell contract/);
  assert.throws(() => parseCompactFoliageMaterialContract({ ...shell, atlas: { index: 1 } }), /fields/);
  assert.throws(() => parseCompactFoliageMaterialContract({ ...shell, version: 2 }), /shell contract/);
  const bad: [string, unknown][] = [
    ["version", 2], ["role", "inferred"], ["dither", "blue-noise"], ["extra", true],
    ["nativeDirection", [0, -1, -1]], ["nativeDirection", [0, 0]], ["nativeDirection", [0, Number.NaN, 1]], ["nativeDirection", "down"],
    ["band", { kind: "view-angle-smoothstep-deg", start: 0, end: 25 }],
    ["band", { kind: "view-angle-smoothstep-deg", start: 25, end: 25 }],
    ["band", { kind: "view-angle-smoothstep-deg", start: 8, end: 120 }],
    ["band", { kind: "view-angle-smoothstep-rad", start: 0.1, end: 0.4 }],
    ["band", { kind: "view-angle-smoothstep-deg", start: "8", end: 25 }],
    ["band", { kind: "view-angle-smoothstep-deg", start: 8 }],
  ];
  for (const [key, value] of bad) {
    assert.throws(() => parseCompactFoliageViewFade({ ...fade("shell"), [key]: value }), /view fade|fields/, key);
    assert.throws(() => parseCompactFoliageContract({ ...leaf, viewFade: { ...fade("back-fill"), [key]: value } }), /view fade|fields/, key);
  }
  assert.throws(() => parseCompactFoliageViewFade(null), /fields/);
});

test("fade weight is exactly zero up to the band start and one past its end", () => {
  const f = parseCompactFoliageViewFade(fade("shell"));
  for (const angle of [0, 1e-3, 7.999]) assert.equal(compactFoliageViewFadeWeight(f, angle), 0);
  assert.equal(compactFoliageViewFadeWeight(f, 8), 0);
  assert.equal(compactFoliageViewFadeWeight(f, 16.5), 0.5);
  for (const angle of [25, 90, 180]) assert.equal(compactFoliageViewFadeWeight(f, angle), 1);
  assert.equal(sameCompactFoliageViewFade(f, parseCompactFoliageViewFade(fade("back-fill"))), true);
  assert.equal(sameCompactFoliageViewFade(f, { ...f, band: { ...f.band, end: 30 } }), false);
});

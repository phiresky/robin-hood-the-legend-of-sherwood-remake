import test from "node:test";
import assert from "node:assert/strict";
import { copyPreviewPixels } from "./preview-pixels.ts";

test("preview readback preserves RGB order, flips rows, and restores straight alpha", () => {
  const source = new Uint8Array([
    0, 0, 255, 255, 64, 32, 0, 128,
    255, 0, 0, 255, 0, 255, 0, 255,
  ]);
  const target = new Uint8ClampedArray(source.length);
  copyPreviewPixels(source, target, 2, 2);
  assert.deepEqual(Array.from(target), [
    255, 0, 0, 255, 0, 255, 0, 255,
    0, 0, 255, 255, 128, 64, 0, 128,
  ]);
});

test("transparent readback clears the previous image and rejects mismatched dimensions", () => {
  const target = new Uint8ClampedArray([255, 255, 255, 255]);
  copyPreviewPixels(new Uint8Array([10, 20, 30, 0]), target, 1, 1);
  assert.deepEqual(Array.from(target), [0, 0, 0, 0]);
  assert.throws(() => copyPreviewPixels(new Uint8Array(8), target, 1, 1));
});

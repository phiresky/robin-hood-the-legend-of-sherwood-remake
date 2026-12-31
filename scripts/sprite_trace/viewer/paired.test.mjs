import assert from "node:assert/strict";
import { test } from "node:test";
import { decodeSprite } from "./campaign.mjs";
import {
  combine,
  compare,
  directions,
  layered,
  sample,
  timeline,
} from "./paired.mjs";

test("the passenger shares the native frames, then holds through the stride", () => {
  const carrier = [0, 0.16, 0.28, 0.36];
  const up = { carrier, passenger: carrier };
  const walk = { carrier: [0, 0.08, 0.2, 0.3], passenger: [0, 0.04] };
  const seq = timeline([up, walk]);
  const early = sample(seq, 0.13);
  assert.equal(early.key.carrier, 0);
  assert.equal(early.passengerTime, early.carrierTime);
  assert.equal(sample(seq, 0.16).key.passenger, 1);
  assert.equal(sample(seq, 0.36).key.stage, walk);
  assert.equal(sample(seq, 0.36).carrierTime, 0);
  assert.equal(sample(seq, 0.51).key.carrier, 1);
  assert.equal(sample(seq, 0.51).key.passenger, 0);
  assert.equal(sample(seq, 0.51).passengerTime, 0);
  assert.throws(() => sample(seq, seq.duration), /Outside/);
  assert.throws(() => timeline([]), /Empty/);
  assert.throws(
    () => timeline([{ carrier, passenger: [0, 0.12, 0.28, 0.36] }]),
    /timing/,
  );
});

test("orbit preserves the quarter turn when crossing direction zero", () => {
  assert.deepEqual(directions(0), [8, 4]);
  assert.deepEqual(directions(180), [0, 12]);
  assert.deepEqual(directions(180 + 22.5), [15, 11]);
  assert.deepEqual(directions(-360), [8, 4]);
});

test("the reference palette distinguishes shadows, transparency and clothing", () => {
  const pixels = new Uint8ClampedArray([
    0, 251, 0, 255, 0, 0, 255, 255, 0, 0, 240, 255, 0, 0, 255, 0, 0, 251, 16,
    255,
  ]);
  assert.deepEqual(
    [...decodeSprite(pixels)],
    [0, 251, 0, 0, 0, 0, 0, 95, 0, 0, 240, 255, 0, 0, 255, 0, 0, 251, 16, 255],
  );
});

test("the upper actor covers the lower one, shadows never cover a body", () => {
  const shadow = [0, 0, 0, 95],
    clear = [0, 0, 0, 0],
    a = [12, 10, 5, 255],
    b = [2, 24, 16, 255];
  const one = new Uint8ClampedArray([...a, ...a, ...shadow, ...clear]);
  const two = new Uint8ClampedArray([...b, ...shadow, ...b, ...shadow]);
  const merged = combine(one, two);
  assert.deepEqual([...merged], [...b, ...a, ...b, ...shadow]);
  assert.deepEqual([...one.slice(0, 4)], a);
  const score = compare(one, two, false);
  assert.equal(score.overlap, 1 / 3);
  assert.equal(score.extra, 1);
  assert.equal(score.missing, 1);
  assert.equal(score.error, (10 + 14 + 11) / 3);
  assert.deepEqual(score.output, two);
  assert.notDeepEqual(compare(one, two, true).output, two);
  assert.equal(compare(one, new Uint8ClampedArray(16), true).error, null);
  assert.throws(() => combine(one, one.slice(4)), /sizes/);
});

test("the depth test changes only overlapping body pixels", () => {
  const a = [10, 64, 5, 255],
    b = [247, 226, 11, 255],
    shadow = [0, 0, 0, 95];
  const carrier = {
    color: new Uint8ClampedArray([...a, ...a, ...a, ...shadow]),
    depth: new Float32Array([7, 5, 2, 30]),
  };
  const passenger = {
    color: new Uint8ClampedArray([...b, ...b, ...b, ...b]),
    depth: new Float32Array([1, 2, 4, 10]),
  };
  assert.deepEqual(
    [...layered(carrier, passenger, 0)],
    [...a, ...a, ...b, ...b],
  );
  assert.deepEqual(
    [...layered(carrier, passenger, 6)],
    [...a, ...b, ...b, ...b],
  );
  assert.deepEqual(layered(carrier, passenger, Infinity), passenger.color);
});

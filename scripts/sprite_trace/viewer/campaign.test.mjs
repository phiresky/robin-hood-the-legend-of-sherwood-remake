import assert from "node:assert/strict";
import { test } from "node:test";
import {
  bowProjector,
  decodeBytes,
  materials,
  spriteHeight,
  spriteOutset,
  spriteProfile,
  spriteTimes,
  spriteTint,
  writeSpriteMatrix,
} from "./campaign.mjs";
import profiles from "./fitted.json" with { type: "json" };

test("equipment offsets are optional and bounded in metres", () => {
  assert.equal(spriteOutset({}), 0);
  assert.equal(spriteOutset({ spriteOutset: 0.005 }), 0.005);
  for (const d of [null, NaN, Infinity, -0.01, 0.011, "0.003", false])
    assert.throws(() => spriteOutset({ spriteOutset: d }), /spriteOutset/);
});

test("partial bow flex moves both pins and preserves the shared arrow seat", () => {
  const nodes = [{ children: [1, 2] }, {}, {}, {}, {}];
  const parser = {
    json: { asset: {}, nodes },
    associations: new Map(nodes.map((n, i) => [n, { nodes: i }])),
  };
  const bindings = nodes.map((node, i) =>
    i < 3 ? { joint: node } : { mesh: node },
  );
  bindings.push(...bindings.slice(0, 3));
  assert.equal(bowProjector(parser, bindings), null);
  const strings = [
    { node: 3, pin: [0, 2, -1], length: 2 },
    { node: 4, pin: [0, -2, -1], length: 2 },
  ];
  const spriteBow = { grip: 0, bend: 0.25, strings };
  parser.json.asset.extras = { spriteBow };
  const apply = bowProjector(parser, bindings);
  const values = new Float32Array(bindings.length * 16);
  for (const [j, { joint }] of bindings.entries()) {
    const sign = j === 3 ? 1 : -1;
    const scale = joint === nodes[0] ? 0 : 1;
    const y = joint ? 0 : sign;
    // Both strings end at (3, 0, -4).
    values.set(
      [
        1,
        0,
        0,
        0,
        0,
        joint ? 1 : -y / 2,
        joint ? 0 : -1,
        0,
        0,
        0,
        1,
        0,
        3,
        y,
        -2 * scale,
        1,
      ],
      16 * j,
    );
  }
  apply(values);
  for (const j of [1, 2, 6, 7]) assert.equal(values[16 * j + 14], -0.5);
  for (const j of [3, 4]) {
    const offset = 16 * j;
    assert.equal(values[offset + 13], j === 3 ? 1.75 : -1.75);
    assert.equal(values[offset + 14], -1.25);
    assert.deepEqual(
      [0, 1, 2].map(
        (k) => values[offset + 12 + k] + 2 * values[offset + 4 + k],
      ),
      [3, 0, -4],
    );
  }
  for (const bad of [
    { bend: 1.2 },
    { grip: 19 },
    { strings: [strings[0], strings[0]] },
    { strings: [{ ...strings[0], length: 0 }, strings[1]] },
  ]) {
    parser.json.asset.extras.spriteBow = { ...spriteBow, ...bad };
    assert.throws(() => bowProjector(parser, bindings), /spriteBow/);
  }
});

test("the viewer preserves binary bytes above 127 and embedded zeros", () => {
  assert.deepEqual(decodeBytes("AGf+/wA="), Uint8Array.of(0, 103, 254, 255, 0));
  assert.throws(() => decodeBytes("not*base64"));
});

test("sprite tint is an optional opaque display-space multiplier", () => {
  const position = { count: 2 };
  assert.equal(spriteTint({ position })(0, 0), 1);
  const attr = {
    itemSize: 4,
    count: 2,
    normalized: false,
    array: Uint8Array.of(128, 128, 128, 255, 96, 128, 192, 255),
    getComponent(i, k) {
      return this.array[4 * i + k];
    },
  };
  const read = (updates) =>
    spriteTint({ position, _sprite_tint: { ...attr, ...updates } });
  const gain = read();
  const other = {
    ...attr,
    array: Uint8Array.of(64, 128, 128, 255, 64, 128, 128, 255),
  };
  const variants = { position, _sprite_tint: attr, _sprite_tint_3: other };
  assert.equal(spriteTint(variants, 3)(1, 0), 0.5);
  assert.equal(spriteTint(variants)(1, 0), 0.75);
  assert.throws(() => spriteTint(variants, 4), /missing/);
  for (const slot of [true, -1, "3", 1.5])
    assert.throws(() => spriteTint(variants, slot), /spriteTintSlot/);
  assert.deepEqual(
    [0, 1, 2].map((k) => gain(1, k)),
    [0.75, 1, 1.5],
  );
  assert.throws(() => read({ normalized: true }), /unnormalized/);
  assert.throws(() => read({ count: 1 }), /per vertex/);
  assert.throws(() => read({ itemSize: 3 }), /byte vector/);
  assert.throws(() => read({ array: new Float32Array(8) }), /byte vector/);
  attr.array[3] = 0;
  assert.throws(() => read(), /coverage/);
});

test("world travel keeps the exact registered joint translation", () => {
  const matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.1, 0.2, -0.3, 1];
  const out = new Float32Array(32);
  writeSpriteMatrix(out, 0, matrix, { x: 0, y: 0, z: 0 });
  const x = 1 / 32,
    y = 3 / 4,
    z = -1 / 16;
  const moved = matrix.slice();
  moved[12] += x;
  moved[13] += y;
  moved[14] += z;
  writeSpriteMatrix(out, 16, moved, { x, y, z });
  assert.deepEqual(out.slice(16), new Float32Array(matrix));
  assert.deepEqual(out.slice(0, 16), out.slice(16));
  assert.notEqual(Math.fround(moved[13]) - y, out[13]);
});

test("headgear changes keep the reference scale", () => {
  assert.equal(spriteHeight(undefined, 1.8), 1.8);
  assert.equal(spriteHeight({}, 1.8), 1.8);
  assert.equal(spriteHeight({ spriteReferenceHeight: 1.7 }, 1.8), 1.7);
  for (const bad of [null, 0, "1.7", NaN, -1, Infinity])
    assert.throws(() => spriteHeight({ spriteReferenceHeight: bad }, 1.8));
});

test("each appearance has a complete sprite profile", () => {
  assert.equal(Object.keys(profiles).length, 83);
  assert.equal(spriteProfile("Unknown"), null);
  assert.equal(spriteProfile("toString"), null);
  assert.notDeepEqual(
    spriteProfile("Soldier B00"),
    spriteProfile("Soldier B01"),
  );
  for (const p of Object.values(profiles)) {
    assert.equal(p.camera.length, 6);
    assert.equal(p.light.length, 4);
    assert.equal(p.shadow.length, 7);
    if (p.gain) assert.equal(p.gain.length, 3);
    if (p.table) assert.equal(atob(p.table).length, 768);
    if (p.rim)
      assert.deepEqual(
        p.rim.map((r) => r.length),
        [6, 6, 6],
      );
    assert.ok([1, 2, 3].includes(p.camera[5]));
    assert.ok([1, 2, 3, 4].includes(p.shadow[6]));
    assert.ok([...p.camera, ...p.light, ...p.shadow].every(Number.isFinite));
  }
});

test("the model can share a view without sharing uniform colors or shadows", () => {
  const camera = [33.625, 0, 0, 1, 1, 2];
  const light = [-45, 46, 0.28, 0.9];
  const spriteView = { camera, light };
  for (const name of ["Archer00", "Archer01", "Archer05"]) {
    const base = spriteProfile(name);
    const active = spriteProfile(name, { spriteView });
    assert.deepEqual(active, { ...base, camera, light });
    assert.notEqual(active, base);
    assert.notDeepEqual(base.camera, camera);
    assert.equal(spriteProfile(name), base);
  }
  assert.equal(spriteProfile("Unknown", { spriteView }), null);
  for (const invalid of [
    null,
    {},
    { camera, light: [0] },
    { camera, light, shadow: [] },
    { camera, light: [0, NaN, 0, 0] },
    { camera: [43, 0, 0, 1, 1, 2], light },
    { camera: [33, 0, 0, 1, 1, 0], light },
    { camera, light: [0, 46, false, 1] },
  ]) {
    assert.throws(
      () => spriteProfile("Archer00", { spriteView: invalid }),
      /spriteView/,
    );
  }
});

test("sprite stepping skips interpolated samples and follows native holds", () => {
  const frames = [[0], [2], [1]];
  const clock = Float32Array.of(0, 0.02, 0.04, 0.09, 0.16, 0.21, 0.24);
  assert.deepEqual(spriteTimes(frames, clock), [
    clock[0],
    clock[2],
    clock[4],
    clock[6],
  ]);
  const plain = Float32Array.of(0, 0.04, 0.16, 0.24);
  assert.deepEqual(spriteTimes(frames, plain), [...plain]);
  assert.deepEqual(spriteTimes([[3]], [0, 0.16]), [0, 0.16]);
});

test("inconsistent time tracks fail before indexing the reference sheet", () => {
  assert.throws(() => spriteTimes([[0]], [0, 0.04, 0.08]));
  assert.throws(() => spriteTimes([[0], [1]], [0, 0.08, 0.12]));
  assert.throws(() => spriteTimes([[0], [1]], [0, 0.04, 0.04001, 0.12]));
  assert.throws(() => spriteTimes([[-1], [1]], [0, 0.08]));
  assert.throws(() => spriteTimes([], [0]));
});

function fixture(mappings) {
  const key = "KHR_materials_variants";
  const paint = ["red", "yellow", "leather", "dark"].map((name) => ({ name }));
  const json = {
    extensions: {
      [key]: { variants: [{ name: "B00" }, { name: "B01" }, { name: "B02" }] },
    },
    meshes: [
      {
        primitives: [
          { material: 0, extensions: { [key]: { mappings } } },
          {
            material: 2,
            extensions: {
              [key]: { mappings: [{ material: 3, variants: [2] }] },
            },
          },
          { material: 2 },
        ],
      },
    ],
    materials: paint,
  };
  const meshes = json.meshes[0].primitives.map((p) => ({
    isMesh: true,
    material: paint[p.material],
  }));
  const parser = {
    json,
    associations: new Map(
      meshes.map((m, i) => [m, { meshes: 0, primitives: i }]),
    ),
    getDependency(kind, i) {
      assert.equal(kind, "material");
      return Promise.resolve(paint[i]);
    },
    assignFinalMaterial(mesh) {
      assert.ok(mesh.material);
    },
  };
  const scene = { traverse: (callback) => meshes.forEach(callback) };
  return {
    model: { parser, scene },
    colors: () => meshes.map((m) => m.material.name),
  };
}

test("variants switch per primitive and discard obsolete selections", async () => {
  const { model, colors } = fixture([
    { material: 0, variants: [0] },
    { material: 1, variants: [1, 2] },
  ]);
  const bank = materials(model);
  assert.equal(bank.initial, 0);
  assert.deepEqual(bank.names, ["B00", "B01", "B02"]);
  const change = await bank.prepare(1);
  assert.deepEqual(colors(), ["red", "leather", "leather"]);
  change();
  assert.deepEqual(colors(), ["yellow", "leather", "leather"]);
  (await bank.prepare(2))();
  assert.deepEqual(colors(), ["yellow", "dark", "leather"]);
  await bank.prepare(0);
  assert.deepEqual(colors(), ["yellow", "dark", "leather"]);
  (await bank.prepare(1))();
  assert.deepEqual(colors(), ["yellow", "leather", "leather"]);
  (await bank.prepare(-1))();
  assert.deepEqual(colors(), ["red", "leather", "leather"]);
});

test("unsupported and ambiguous material mappings", () => {
  const { model } = fixture([{ material: 3, variants: [1, 1] }]);
  assert.throws(() => materials(model));
  delete model.parser.json.extensions;
  assert.equal(materials(model), null);
  const missing = fixture([{ material: 42, variants: [0] }]);
  assert.throws(() => materials(missing.model));
});

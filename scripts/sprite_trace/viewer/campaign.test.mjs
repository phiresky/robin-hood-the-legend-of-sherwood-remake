import assert from "node:assert/strict";
import { test } from "node:test";
import { materials, spriteTimes } from "./campaign.mjs";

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

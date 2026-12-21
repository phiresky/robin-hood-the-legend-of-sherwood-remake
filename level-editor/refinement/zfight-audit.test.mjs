import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const root = fileURLToPath(new URL("../../tmp/", import.meta.url));
const tool = fileURLToPath(new URL("./zfight-audit.mjs", import.meta.url));

// All faces cover the same triangle. Looking down the Z axis makes the depth
// separation explicit and lets the test distinguish hidden from visible ties.
function triangles(faces) {
  const points = new Float32Array([0, 0, 0, 20, 0, 0, 0, 20, 0]);
  const doc = {
    asset: { version: "2.0" },
    scene: 0,
    scenes: [{ name: "default", nodes: faces.map((_, i) => i) }],
    nodes: faces.map(([z], i) => ({ translation: [0, 0, z], mesh: i })),
    meshes: faces.map((_, i) => ({ primitives: [{ attributes: { POSITION: 0 }, material: i }] })),
    materials: faces.map(([, color, alpha = 1]) => ({
      alphaMode: "MASK",
      pbrMetallicRoughness: { baseColorFactor: [color, 0, 0, alpha] },
    })),
    buffers: [{ byteLength: points.byteLength }],
    bufferViews: [{ buffer: 0, byteLength: points.byteLength }],
    accessors: [
      {
        bufferView: 0,
        componentType: 5126,
        type: "VEC3",
        count: 3,
        min: [0, 0, 0],
        max: [20, 20, 0],
      },
    ],
  };
  const raw = JSON.stringify(doc);
  const json = Buffer.from(raw.padEnd(Math.ceil(raw.length / 4) * 4));
  const words = (...args) => Buffer.from(new Uint32Array(args).buffer);
  return Buffer.concat([
    words(0x46546c67, 2, 28 + json.length + points.byteLength, json.length, 0x4e4f534a),
    json,
    words(points.byteLength, 0x004e4942),
    Buffer.from(points.buffer),
  ]);
}
test("z-fighting audit counts only visible, differently coloured overlaps", async (t) => {
  await mkdir(root, { recursive: true });
  const dir = await mkdtemp(path.join(root, "audit-"));
  t.after(() => rm(dir, { recursive: true }));
  await mkdir(path.join(dir, "scenes"));
  await writeFile(
    path.join(dir, "scenes/test.rhlos-map.json"),
    JSON.stringify({
      camera: { elevation_deg: 35 },
      sceneAssets: [],
      assetSources: [{ id: "wall", model: "wall.glb", model_scene: "default" }],
      placements: [{ assets: ["wall"], transform: { dx: 0, dy: 0, dz: 0 } }],
    }),
  );
  for (const [label, faces, expected] of [
    [
      "visible",
      [
        [0, 0],
        [0, 1],
      ],
      true,
    ],
    [
      "occluded",
      [
        [0, 0],
        [0, 1],
        [1, 1],
      ],
      false,
    ],
    [
      "cutout",
      [
        [0, 0],
        [0, 1, 0],
      ],
      false,
    ],
    [
      "same color",
      [
        [0, 1],
        [0, 1],
      ],
      false,
    ],
    [
      "separated",
      [
        [0, 0],
        [0.1, 1],
      ],
      false,
    ],
  ]) {
    await writeFile(path.join(dir, "wall.glb"), triangles(faces));
    const result = spawnSync(
      process.execPath,
      [
        tool,
        "--map",
        "test",
        "--library",
        dir,
        "--out",
        dir,
        "--yaws",
        "0",
        "--els",
        "0",
        "--max-area",
        "0",
      ],
      { encoding: "utf8" },
    );
    assert.equal(result.status, expected ? 1 : 0, label + " " + result.stderr);
    const audit = JSON.parse(await readFile(path.join(dir, "zfight-test.json"), "utf8"));
    assert.equal(audit.total_fights_area > 0, expected, label);
  }
});

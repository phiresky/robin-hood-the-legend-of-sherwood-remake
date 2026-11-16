import test from "node:test";
import assert from "node:assert/strict";
import { gameToScene, sceneToMap } from "@rle/shared";
import { validateAssetGameplay } from "../../shared/src/asset-gameplay.ts";
import { compileSceneryAnimation } from "../../shared/src/compile-scenery-animation.ts";
import {
  sceneryAmbianceOf,
  sceneryDisplayAnchor,
  sceneryResourceDirectory,
} from "./scenery-ambiance.ts";
import { loadSceneryBank } from "./scenery-thumbnail.ts";
import { sceneryThumbnailFixture } from "../tests/scenery-thumbnail-fixture.ts";

const camera = { kind: "oblique-orthographic", elevation_deg: 35 } as const;

test("view lift keeps every map pixel and only moves the sprite toward the camera", () => {
  const sprite = { position_x: 1949, position_y: 427, elevation: 0 };
  const base = sceneryDisplayAnchor(sprite, [0, 0]);
  const lifted = sceneryDisplayAnchor(sprite, [0, 0], 254);
  assert.deepEqual(base, [1949, 427, 0]);
  assert.deepEqual(lifted, [1949, 681, 254]);
  for (const below of [0, 12, 63]) {
    // A point `below` screen pixels under the anchor on the upright sprite plane.
    const a = sceneToMap(camera, gameToScene(camera, base[0], base[1], base[2] - below));
    const b = sceneToMap(camera, gameToScene(camera, lifted[0], lifted[1], lifted[2] - below));
    assert.ok(Math.abs(a[0] - b[0]) < 1e-9 && Math.abs(a[1] - b[1]) < 1e-9);
  }
  // Depth along the camera ray (toward the viewer) grows by exactly the lift.
  const s = Math.sin((35 * Math.PI) / 180),
    c = Math.cos((35 * Math.PI) / 180);
  const depth = ([, y, z]: number[]) => y * c * c + z * s * s;
  assert.ok(Math.abs(depth(lifted) - depth(base) - 254) < 1e-9);
});

test("view lift never changes the compiled native record", async () => {
  const { descriptor } = await sceneryThumbnailFixture();
  const animation = descriptor.gameplay!.animations![0]!;
  const plain = compileSceneryAnimation(animation, (_n, p) => p);
  const lifted = compileSceneryAnimation({ ...animation, viewLift: 300 }, (_n, p) => p);
  assert.deepEqual(lifted, plain);
});

test("ambiance banks follow the native folder and fall back to Day", () => {
  const animation = {
    resourceDirectory: "scenery/york-native-corbeau01.rhs.d",
    ambianceResourceDirectories: { Fog: "scenery/york-native-corbeau01-fog.rhs.d" },
  };
  assert.equal(sceneryResourceDirectory(animation, "Day"), animation.resourceDirectory);
  assert.equal(
    sceneryResourceDirectory(animation, "Fog"),
    "scenery/york-native-corbeau01-fog.rhs.d",
  );
  // No Night bank shipped for the crows: the original loads the Day bank.
  assert.equal(sceneryResourceDirectory(animation, "Night"), animation.resourceDirectory);
  assert.equal(
    sceneryResourceDirectory({ resourceDirectory: "a.rhs.d" }, "Night"),
    "a.rhs.d",
    "assets without ambiance banks keep their single bank (C1/C3 behaviour)",
  );
  assert.equal(sceneryAmbianceOf(null), "Day");
  assert.equal(sceneryAmbianceOf("Fog"), "Fog");
  assert.equal(sceneryAmbianceOf("Night"), "Night");
  for (const other of ["Day", "Attack", "Custom1", "Custom4"])
    assert.equal(sceneryAmbianceOf(other), "Day");
});

test("descriptor validation admits only well-formed ambiance banks and lifts", async () => {
  const { descriptor } = await sceneryThumbnailFixture();
  const animation = descriptor.gameplay!.animations![0]!;
  animation.ambianceResourceDirectories = {
    Fog: "effects/fire-fog.rhs.d",
    Night: "effects/fire-night.rhs.d",
  };
  animation.viewLift = 40;
  validateAssetGameplay(descriptor.gameplay, descriptor);
  for (const bad of [
    { Day: "effects/x.rhs.d" },
    { Fog: "effects/fire.rhs.d" },
    { Fog: "../escape.rhs.d" },
    { Fog: "effects/fire-fog" },
    { Night: null },
    {},
  ]) {
    animation.ambianceResourceDirectories = bad as never;
    assert.throws(
      () => validateAssetGameplay(descriptor.gameplay, descriptor),
      /ambiance resource/,
    );
  }
  animation.ambianceResourceDirectories = { Night: "effects/fire-night.rhs.d" };
  for (const bad of [-1, Number.NaN, Infinity, "3"]) {
    animation.viewLift = bad as never;
    assert.throws(() => validateAssetGameplay(descriptor.gameplay, descriptor), /view lift/);
  }
});

test("the bank loader reads an explicit ambiance directory with its own pins", async () => {
  const { descriptor, read } = await sceneryThumbnailFixture();
  const animation = descriptor.gameplay!.animations![0]!;
  await assert.rejects(
    loadSceneryBank(descriptor, animation, read, "effects/fire-night.rhs.d"),
    /Missing pinned scenery thumbnail manifest/,
  );
  const bank = await loadSceneryBank(descriptor, animation, read, "effects/fire.rhs.d");
  assert.equal(bank.profile.name, "burning");
});

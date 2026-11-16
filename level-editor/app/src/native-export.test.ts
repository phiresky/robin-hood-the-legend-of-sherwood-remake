import test from "node:test";
import { unzipSync } from "fflate";
import { packageCompiledMap } from "./map-compile.ts";
import assert from "node:assert/strict";
import * as THREE from "three";
import { encode } from "fast-png";
import { prepareNativeExport, type NativeExportRecipe } from "./compile-mission.ts";
import { compileExportRequest } from "./map-export-worker.ts";
import { bindBakeAppearances } from "./map-appearance-bake.ts";
import {
  nativeBytesHash,
  validateNativeFrameRequest,
  type NativePhysicalFrameRequest,
} from "./native-export-sampler.ts";
import type { Level3D } from "@rle/shared";

async function fixture() {
  const json = (v: unknown) => new TextEncoder().encode(JSON.stringify(v));
  const document = {
    version: 1,
    map: "Source",
    size: [16, 16],
    camera: { kind: "oblique-orthographic", elevation_deg: 35 },
    sceneAssets: [],
    objects: [],
    groups: [],
    appearances: [],
  } as unknown as Level3D;
  const mission = {
    format: "Fullgame",
    header: { map_filename: "Source", ambiance: 1 },
    element_chunk_order: ["Patch", "Element", "Bonus", "Scroll", "Mobile"],
    element_group_order: ["Animal", "BeamMe", "Civilian", "PcToRescue", "Soldier", "Target"],
    mission_patches: [],
    beam_mes: [],
    soldiers: [],
    civilians: [],
    targets: [{}],
    bonuses: [],
    pcs_to_rescue: [],
    scrolls: [],
    building_tenants: [],
    hiking_paths: [],
    mobile_elements: [],
    script_objects: {},
    tactic_data: {},
  };
  const level = {
    format: "Fullgame",
    element_chunk_order: ["Animation", "Patch"],
    patches: [],
    animations: [],
    masks: [],
    sight_obstacles: [],
    buildings: [],
    lifts: [],
    motion_data: {},
  };
  const files: Record<string, Uint8Array> = {
    "Data/Levels/Mission.rhm.json": json(mission),
    "Data/Levels/Source.rhp.json": json(level),
    "Data/Levels/Mission.scb": new Uint8Array([1, 2, 3]),
    "Data/Levels/Day/Source.map.png": encode({
      width: 16,
      height: 16,
      channels: 4,
      data: new Uint8Array(16 * 16 * 4),
    }),
  };
  const pin = async (path: string) => ({ path, sha256: await nativeBytesHash(files[path]!) });
  const hash = await nativeBytesHash(json(document));
  const qualification = {
    version: 1,
    status: "reviewed-clean-color-and-depth",
    mission: "Mission",
    document_sha256: hash,
    exclude_parts: [],
    owners: ["mission-target:0"],
    painted_source_artwork: "removed-from-receiver",
  };
  files["qualifications/receiver.json"] = json(qualification);
  const recipe: NativeExportRecipe = {
    version: 1,
    source: {
      version: 1,
      mission: "Mission",
      map: "Source",
      mission_data: await pin("Data/Levels/Mission.rhm.json"),
      level_data: await pin("Data/Levels/Source.rhp.json"),
      script: await pin("Data/Levels/Mission.scb"),
      runtime_resources: [await pin("Data/Levels/Day/Source.map.png")],
    },
    bindings: [
      { source: { kind: "mission-target", index: 0 }, delivery: { kind: "source-native" } },
    ],
    appearance_bindings: {},
    receiver: {
      document_sha256: hash,
      exclude_parts: [],
      qualification: await pin("qualifications/receiver.json"),
    },
  };
  const read = async (path: string) => {
    if (!files[path]) throw Error(`Missing ${path}`);
    return files[path]!;
  };
  const prepare = async () => {
    files["native-exports/Mission.json"] = json(recipe);
    return prepareNativeExport(document, "Mission", read, read);
  };
  return { document, files, recipe, prepare, json, qualification, pin };
}
test("native request survives structured clone and worker compilation keeps full scripted source", async () => {
  const f = await fixture(),
    native = await f.prepare();
  const request = structuredClone({
    kind: "compile" as const,
    document: f.document,
    bounds: [0, 0, 16, 16] as [number, number, number, number],
    assets: new Map(),
    native,
  });
  const compiled = compileExportRequest(request);
  assert.equal(compiled.descriptor.native_mission?.mission, "Mission");
  assert.equal(compiled.descriptor.asset_geometry, undefined);
  assert.throws(
    () => compileExportRequest({ ...request, bounds: [0, 0, 8, 8] }),
    /complete pinned source/,
  );
  request.native.nativeBindings = [];
  assert.throws(() => compileExportRequest(request), /Incomplete native/);
});
test("native receiver requires matching document, terrain qualification, exhaustive owners and exact receipt pin", async () => {
  const f = await fixture();
  f.document.map = "Changed";
  await assert.rejects(f.prepare(), /selected map/);
  f.document.map = "Source";
  f.document.exportBounds = [0, 0, 8, 8];
  await assert.rejects(f.prepare(), /stale/);
  delete f.document.exportBounds;
  f.files["qualifications/receiver.json"]![0] = 0;
  await assert.rejects(f.prepare(), /hash differs/);
  f.qualification.painted_source_artwork = "unknown";
  f.files["qualifications/receiver.json"] = f.json(f.qualification);
  f.recipe.receiver.qualification = await f.pin("qualifications/receiver.json");
  await assert.rejects(f.prepare(), /painted-ground qualification/);
});
test("native replacement bindings reject vanished bake geometry", () => {
  const f = { objects: [], groups: [] } as unknown as Level3D;
  assert.throws(
    () =>
      bindBakeAppearances(
        new THREE.Group(),
        f,
        new Map(),
        [{ id: "gate" }],
        undefined,
        new Map([["absent", { local: "gate" }]]),
      ),
    /geometry missing/,
  );
});
test("frame sampling validates source rows and explicit reviewed times before opening GPU", () => {
  const pin = { path: "x", sha256: "a".repeat(64) };
  const request = {
    version: 1,
    owner: { kind: "map-animation", index: 1 },
    source: pin,
    profile: "Tree",
    model: pin,
    clip: "c",
    placement: { matrix: new THREE.Matrix4().toArray(), sha256: "a".repeat(64) },
    camera: { kind: "oblique-orthographic", elevation_deg: 35 },
    source_bounds: [0, 0, 100, 100],
    crop: [0, 0, 10, 10],
    native_anchor_minus_center: [0, 0],
    receiver: pin,
    rows: [
      {
        row: 0,
        action: 0,
        action_done_frame: 0,
        frames: [
          {
            source_delay: 3,
            source_distance: 0,
            source_offset: [0, 0],
            source_sound: 0,
            clip_time_seconds: 0,
          },
        ],
      },
    ],
  } as NativePhysicalFrameRequest;
  validateNativeFrameRequest(request);
  request.rows.push(structuredClone(request.rows[0]!));
  assert.throws(() => validateNativeFrameRequest(request), /duplicate/);
  request.rows.pop();
  request.rows[0]!.frames[0]!.clip_time_seconds = NaN;
  assert.throws(() => validateNativeFrameRequest(request), /reviewed clip/);
});

test("native archive pins generated receiver color, depth and minimap before descriptor serialization", async () => {
  const f = await fixture();
  const native = await f.prepare();
  const compiled = compileExportRequest({
    kind: "compile",
    document: f.document,
    bounds: [0, 0, 16, 16],
    assets: new Map(),
    native,
  });
  const color = new Uint8Array(16 * 16 * 4).fill(255),
    depth = new Uint16Array(16 * 16).fill(12345);
  const archive = unzipSync(await packageCompiledMap(compiled, { color, depth }));
  const descriptor = JSON.parse(
    new TextDecoder().decode(archive[`Data/Levels/${compiled.name}.level.json`]),
  );
  assert.deepEqual(
    archive["Data/Levels/Mission.level.json"],
    archive[`Data/Levels/${compiled.name}.level.json`],
    "Campaign mission overlay retains exact descriptor bytes while map resources remain namespaced",
  );
  assert.deepEqual(
    JSON.parse(new TextDecoder().decode(archive["details.json"])).hackable_missions,
    [],
  );
  assert.match(new TextDecoder().decode(archive["README.txt"]), /normal campaign\/HQ flow/);
  const prefix = `Data/Levels/Day/${compiled.name}`;
  for (const suffix of ["map.png", "occlusion-depth.png", "min.png"]) {
    const path = `${prefix}.${suffix}`;
    const pins = descriptor.native_mission.runtime_resources.filter(
      (pin: { path: string }) => pin.path === path,
    );
    assert.equal(pins.length, 1, path);
    assert.equal(pins[0].sha256, await nativeBytesHash(archive[path]!));
  }
  assert.equal(
    compiled.descriptor.native_mission!.runtime_resources.length,
    native.nativeSource.request.runtime_resources.length,
    "Packaging must not mutate the compiled source closure on repeat exports",
  );
});

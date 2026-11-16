import { nativeAppearanceTransitions } from "./compile-mission.ts";
import { transformedObstacle, serializeStoredMap, type Level3D, type Point } from "@rle/shared";
import { encode } from "fast-png";
import { strToU8, zip } from "fflate";
import {
  compileAssetGameplay,
  type CompiledScenerySource,
  type CompiledPassageCollision,
} from "../../shared/src/compile-asset-gameplay.ts";
import type { ProjectionAssetDescriptor } from "@rle/shared";
import type { CompiledAssetGeometry } from "../../shared/src/asset-gameplay.ts";
import { packageAppearanceRegions, type BakedAppearanceRegion } from "./map-appearance.ts";
import { compileMission, type PreparedNativeMissionSource } from "./compile-mission.ts";
import {
  validateNativeAppearanceBindings,
  type NativeCompiledAppearanceBinding,
} from "../../shared/src/compile-appearance-bindings.ts";
import {
  compileLiftApproaches,
  compileBuildingApproaches,
} from "../../shared/src/compile-lift-approaches.ts";
import { prepareJoinedStairClearance } from "../../shared/src/prepare-joined-stair-clearance.ts";
import { quantizePassageReceivers } from "../../shared/src/quantize-passage-receivers.ts";
import { prepareOrdinaryStairPassages } from "../../shared/src/prepare-ordinary-stair-passages.ts";
import {
  compileBuildingPassageStates,
  compileLiftPassageStates,
  compileOrdinaryPassageStates,
} from "../../shared/src/compile-passage-states.ts";
import { prepareStairPassages } from "../../shared/src/prepare-stair-passages.ts";
import type { SceneryResources } from "./scenery-resources.ts";

export type BakeBounds = [number, number, number, number];
export interface CompiledVolume {
  name: string;
  footprint: Point[];
  z_bottom: number;
  z_top: number;
  motion_blocking: boolean;
  opaque: boolean;
}
export interface BakePixels {
  color: Uint8Array;
  depth: Uint16Array;
}

export function validateBakeBounds(bounds: BakeBounds): BakeBounds {
  const [x, y, width, height] = bounds;
  if (!bounds.every(Number.isFinite) || width <= 0 || height <= 0)
    throw new Error("The export frame must have finite coordinates and a positive size.");
  const result: BakeBounds = [
    Math.floor(x),
    Math.floor(y),
    Math.ceil(x + width) - Math.floor(x),
    Math.ceil(y + height) - Math.floor(y),
  ];
  if (result[2] > 16384 || result[3] > 16384 || result[2] * result[3] > 64 * 1024 * 1024)
    throw new Error(
      "The export frame exceeds 16,384 pixels per side or 64 megapixels. Choose a smaller frame.",
    );
  return result;
}

function coordinate(value: number) {
  const rounded = Math.round(value);
  if (!Number.isFinite(value) || rounded < -32768 || rounded > 32767)
    throw new Error(
      "Compiled geometry exceeds the game's signed 16-bit coordinate range. Move it closer to the export frame.",
    );
  return rounded;
}

export function compileVolumes(document: Level3D, bounds: BakeBounds): CompiledVolume[] {
  const hidden = new Set(document.groups.filter((group) => group.hidden).map((group) => group.id));
  return document.objects.flatMap((part) => {
    if (part.hidden || (part.group && hidden.has(part.group)) || !part.obstacle) return [];
    const obstacle = transformedObstacle(document, part);
    if (obstacle.points.length < 3) return [];
    const footprint: Point[] = obstacle.points.map((point) => [
      coordinate(point.x - bounds[0]),
      coordinate(point.y - bounds[1]),
    ]);
    if (
      footprint.every(([x]) => x < 0) ||
      footprint.every(([x]) => x > bounds[2]) ||
      footprint.every(([, y]) => y < 0) ||
      footprint.every(([, y]) => y > bounds[3])
    )
      return [];
    const bottom = Math.min(...obstacle.points.map((point) => point.z_bottom));
    const top = Math.max(...obstacle.points.map((point) => point.z_top));
    if (!Number.isFinite(bottom) || !Number.isFinite(top) || top <= bottom)
      throw new Error(`Object ${part.id} has an invalid collision height.`);
    return [
      {
        name: part.name ?? part.id,
        footprint,
        z_bottom: bottom,
        z_top: top,
        motion_blocking: obstacle.solid && bottom <= 0 && top > 0,
        opaque: obstacle.opaque,
      },
    ];
  });
}

export function compileMap(
  document: Level3D,
  requestedBounds: BakeBounds,
  assets?: ReadonlyMap<string, ProjectionAssetDescriptor>,
  options: {
    bestEffort?: boolean;
    onProgress?: (stage: string) => void;
    onPassageCollision?: (collision: CompiledPassageCollision) => void;
    missionMode?: "sandbox" | "native-scripted";
    nativeSource?: PreparedNativeMissionSource;
    nativeBindings?: NativeCompiledAppearanceBinding[];
  } = {},
) {
  if (
    options.missionMode !== undefined &&
    !["sandbox", "native-scripted"].includes(options.missionMode)
  )
    throw new Error("Unknown mission export mode");
  const native = options.missionMode === "native-scripted" ? options.nativeSource : undefined;
  if (options.missionMode === "native-scripted" && !native)
    throw new Error(
      "Native scripted export requires pinned source resources; sandbox fallback is forbidden.",
    );
  if (native) {
    if (options.bestEffort || document.map.toLowerCase() !== native.request.map.toLowerCase())
      throw new Error("Native export cannot use best effort or another source map");
    for (const binding of options.nativeBindings ?? []) {
      if (binding.delivery.kind !== "compiled-source-frames") continue;
      const pin = binding.delivery.manifest;
      if (
        !native.files.has(pin.path) ||
        !native.request.runtime_resources.some(
          (p) => p.path === pin.path && p.sha256 === pin.sha256,
        )
      )
        throw new Error(`Missing pinned physical source-frame manifest: ${pin.path}`);
    }
    const transitions = nativeAppearanceTransitions(native, options.nativeBindings ?? []);
    validateNativeAppearanceBindings(native.identities, options.nativeBindings ?? [], transitions);
  }
  // TODO: Compile visual/depth state resources and recover remaining asset mask definitions.
  const bounds = validateBakeBounds(requestedBounds);
  if (
    native &&
    (!native.sourceFrame ||
      bounds[0] !== 0 ||
      bounds[1] !== 0 ||
      bounds[2] !== native.sourceFrame[0] ||
      bounds[3] !== native.sourceFrame[1])
  )
    throw new Error("Native mission export needs the complete pinned source background frame");
  const slug =
    document.map
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-")
      .replace(/^-+|-+$/g, "") || "map";
  // Namespace map and mission names so installation cannot replace a base-game map.
  const name = `editor-${slug}${native ? "-" + native.request.mission.toLowerCase() : ""}`;
  const nativeFiles: Record<string, Uint8Array> = {};
  const relocate = (pin: { path: string; sha256: string }) => {
    const path = `Data/Levels/${name}-source/${pin.path.split("/").at(-1)}`;
    nativeFiles[path] = new Uint8Array(native!.files.get(pin.path)!);
    return { ...pin, path };
  };
  const nativeMission = native
    ? {
        ...structuredClone(native.request),
        mission_data: relocate(native.request.mission_data),
        level_data: relocate(native.request.level_data),
        script: relocate(native.request.script),
        appearance_bindings: structuredClone(options.nativeBindings!),
      }
    : undefined;
  if (native) {
    for (const pin of native.request.runtime_resources) {
      if (nativeFiles[pin.path])
        throw new Error("Duplicate native resource destination: " + pin.path);
      const bytes = native.files.get(pin.path);
      if (!bytes) throw new Error("Missing pinned native runtime resource: " + pin.path);
      nativeFiles[pin.path] = new Uint8Array(bytes);
    }
  }
  let scenerySources: CompiledScenerySource[] = [];
  let preparedBuildingPassages = new Set<CompiledAssetGeometry["doors"][number]>();
  let preparedNavigationPassages = new Set<CompiledAssetGeometry["doors"][number]>();
  const assetGeometry =
    !native && (assets || document.terrain?.cells.length || document.splines?.length)
      ? compileAssetGameplay(document, assets ?? new Map(), bounds, {
          ...options,
          onSceneryCompiled: (sources) => {
            scenerySources = sources;
          },
          onBuildingPassagesPrepared: (doors) => {
            preparedBuildingPassages = new Set(doors);
          },
          onNavigationPassagesPrepared: (doors) => {
            preparedNavigationPassages = new Set(doors);
          },
        })
      : undefined;
  if (assetGeometry) {
    options.onProgress?.("Preparing joined stair clearance");
    prepareJoinedStairClearance(assetGeometry);
    options.onProgress?.("Preparing passage approaches");
    compileLiftApproaches(assetGeometry);
    quantizePassageReceivers(assetGeometry);
    prepareOrdinaryStairPassages(assetGeometry);
    prepareStairPassages(assetGeometry);
    compileBuildingApproaches(assetGeometry);
    const ordinaryStates = compileOrdinaryPassageStates(assetGeometry, preparedNavigationPassages);
    assetGeometry.doors.forEach((door, index) => {
      const requirements = [...(door.passage_states ?? []), ...ordinaryStates[index]!];
      if (requirements.length) door.passage_states = requirements;
      if (requirements.some((requirement) => requirement.allowed_states.length === 0))
        (assetGeometry.warnings ??= []).push(
          `Door ${index}: the animated passage intersects a permanent movement obstacle; this passage is unavailable.`,
        );
    });
    const buildingStates = compileBuildingPassageStates(assetGeometry, preparedBuildingPassages);
    assetGeometry.buildings?.forEach(({ Building }, index) => {
      Building.doors.forEach((door, doorIndex) => {
        const requirements = [
          ...(door.passage_states ?? []),
          ...buildingStates[index]![doorIndex]!,
        ];
        if (requirements.length) door.passage_states = requirements;
        if (requirements.some((requirement) => requirement.allowed_states.length === 0))
          (assetGeometry.warnings ??= []).push(
            `Building ${index} door ${doorIndex}: the outdoor passage intersects a permanent movement obstacle; this passage is unavailable.`,
          );
      });
    });
    const passageStates = compileLiftPassageStates(assetGeometry);
    assetGeometry.lifts?.forEach((lift, index) => {
      lift.doors.forEach((door, doorIndex) => {
        const requirements = passageStates[index]![doorIndex]!;
        if (requirements.length) door.passage_states = requirements;
        if (requirements.some((requirement) => requirement.allowed_states.length === 0))
          (assetGeometry.warnings ??= []).push(
            `Lift ${index} door ${doorIndex}: the animated passage intersects a permanent movement obstacle; this entrance is unavailable.`,
          );
      });
    });
  }
  const volumes = native || assetGeometry ? [] : compileVolumes(document, bounds);
  const mission = native
    ? { spawn_points: [], soldiers: [], warnings: [] }
    : compileMission(document, bounds, assetGeometry, options.bestEffort, volumes);
  const warnings = native
    ? [
        "Native source topology, actors and scripts retained. Explicit non-animated endpoint appearance bindings use original patch slots. Animated replacement requires separate source-clock and presentation ownership.",
      ]
    : assetGeometry
      ? [
          ...(assetGeometry.warnings ?? []),
          "Compiled from asset-local surfaces, sight geometry and doors. Route graphs and passage approaches are prepared during export; the engine binds navigation grids at load. Only explicitly authored Mission spawns and soldiers are exported.",
          "Visual/depth state resources and mask recovery for existing assets remain incomplete. This export is not a full gameplay-parity certification.",
        ]
      : [
          "This is an unscripted map sandbox. Mission scripts and triggers are not exported.",
          "Navigation uses one ground layer. Raised walkways, lifts, jumps, and sloped obstacle heights are not compiled; sight volumes use their full height range.",
          "Scenery without authored obstacles and spline surfaces are visual only. Add obstacle-bearing assets where gameplay collision is required.",
        ];
  const descriptor = {
    title: document.map,
    map_filename: name,
    ...(nativeMission ? { native_mission: nativeMission } : {}),
    spawn_points: mission.spawn_points,
    ...(document.mission ? { soldiers: mission.soldiers } : {}),
    walkable_polygon: [
      [0, 0],
      [bounds[2] - 1, 0],
      [bounds[2] - 1, bounds[3] - 1],
      [0, bounds[3] - 1],
    ],
    volumes,
    ...(assetGeometry ? { asset_geometry: assetGeometry } : {}),
  };
  const details = {
    slug: name,
    title: document.map,
    page_url: "",
    author: "",
    map: name,
    uploaded: "",
    description: native
      ? "Compiled source-backed native mission"
      : "Compiled level-editor map sandbox",
    hackable_missions: native ? [] : [name],
  };
  const editorDocument = assets ? serializeStoredMap(document, assets) : structuredClone(document);
  warnings.push(...mission.warnings);
  return {
    name,
    bounds,
    descriptor,
    details,
    warnings,
    editorDocument,
    scenerySources,
    nativeFiles,
    nativeAppearance: native
      ? nativeAppearanceTransitions(native, options.nativeBindings ?? [])
      : undefined,
    ambiance: native?.ambiance ?? "Day",
  };
}

export type CompiledMap = ReturnType<typeof compileMap>;

/** PNGs are already compressed; store them in ZIP without a second deflate pass. */
export async function packageCompiledMap(
  compiled: CompiledMap,
  pixels: BakePixels,
  appearance: readonly BakedAppearanceRegion[] = [],
  scenery: SceneryResources = {},
): Promise<Uint8Array> {
  const {
    name,
    bounds: [, , width, height],
  } = compiled;
  if (pixels.color.length !== width * height * 4 || pixels.depth.length !== width * height)
    throw new Error("Rendered map dimensions do not match the export frame.");
  const miniWidth = Math.max(1, Math.round(width / 14)),
    miniHeight = Math.max(1, Math.round(height / 14));
  const mini = new Uint8Array(miniWidth * miniHeight * 3);
  // Area averaging avoids losing narrow features in the minimap.
  for (let y = 0; y < miniHeight; y++)
    for (let x = 0; x < miniWidth; x++) {
      const sums = [0, 0, 0];
      let count = 0;
      for (
        let sy = Math.floor((y * height) / miniHeight);
        sy < Math.floor(((y + 1) * height) / miniHeight);
        sy++
      )
        for (
          let sx = Math.floor((x * width) / miniWidth);
          sx < Math.floor(((x + 1) * width) / miniWidth);
          sx++
        ) {
          for (let c = 0; c < 3; c++) sums[c]! += pixels.color[(sy * width + sx) * 4 + c]!;
          count++;
        }
      for (let c = 0; c < 3; c++) mini[(y * miniWidth + x) * 3 + c] = Math.round(sums[c]! / count);
    }
  const json = (value: unknown) => strToU8(JSON.stringify(value, null, 2) + "\n");
  const prefix = `Data/Levels/${compiled.ambiance}/${name}`;
  if (compiled.descriptor.native_mission) {
    for (const pin of [
      compiled.descriptor.native_mission.mission_data,
      compiled.descriptor.native_mission.level_data,
      compiled.descriptor.native_mission.script,
      ...compiled.descriptor.native_mission.runtime_resources,
    ]) {
      const bytes = compiled.nativeFiles[pin.path];
      if (!bytes) throw new Error("Missing packaged native source " + pin.path);
      const actual = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array(bytes))),
      )
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
      if (actual !== pin.sha256)
        throw new Error("Packaged native resource hash differs: " + pin.path);
    }
  }
  for (const path of Object.keys(scenery))
    if (
      !/^Data\/Animations\/Day\/[a-zA-Z0-9_-]+\.rhs\.d\//.test(path) ||
      path.split("/").some((part) => !part || part === "." || part === "..") ||
      /[\\\0]/.test(path)
    )
      throw new Error(`Invalid scenery resource destination: ${path}`);
  const appearanceFiles = packageAppearanceRegions(
    prefix,
    width,
    height,
    pixels,
    appearance,
    compiled.nativeAppearance ?? compiled.descriptor.asset_geometry?.movement_transitions ?? [],
  );
  const receiverFiles = {
    [`${prefix}.map.png`]: encode({ width, height, data: pixels.color, channels: 4, depth: 8 }),
    [`${prefix}.min.png`]: encode({
      width: miniWidth,
      height: miniHeight,
      data: mini,
      channels: 3,
      depth: 8,
    }),
    [`${prefix}.occlusion-depth.png`]: encode({
      width,
      height,
      data: pixels.depth,
      channels: 1,
      depth: 16,
    }),
  };
  const descriptor = structuredClone(compiled.descriptor);
  if (descriptor.native_mission) {
    for (const [path, bytes] of Object.entries({
      ...scenery,
      ...appearanceFiles,
      ...receiverFiles,
    })) {
      if (descriptor.native_mission.runtime_resources.some((pin) => pin.path === path))
        throw new Error("Generated resource conflicts with native source: " + path);
      const sha256 = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array(bytes))),
      )
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
      descriptor.native_mission.runtime_resources.push({ path, sha256 });
    }
  }
  const generatedFiles = {
    ...scenery,
    ...appearanceFiles,
    ...receiverFiles,
    "details.json": json(compiled.details),
    [`editor/${name}.rhlos-map.json`]: json(compiled.editorDocument),
    [`Data/Levels/${name}.level.json`]: json(descriptor),
    "compile-report.json": json({
      bounds: compiled.bounds,
      warnings: compiled.warnings,
      editor_document: `editor/${name}.rhlos-map.json`,
    }),
    "README.txt": strToU8(
      `${descriptor.native_mission ? `Install and enable this ZIP in the game's configured mods directory, then select ${descriptor.native_mission.mission} through its normal campaign/HQ flow. The overlay retains campaign character and team selection.` : `Install this ZIP in the game's configured mods directory and select ${compiled.details.title} from Custom Missions.`} The base game datadir supplies characters and other shared resources.\n\nReopen editor/${name}.rhlos-map.json in the level editor with the referenced pinned asset library. This is the editable scene at export time, including unsaved edits; the ZIP does not duplicate the library models and textures.\n\n${compiled.warnings.join("\n")}\n`,
    ),
  };
  if (descriptor.native_mission) {
    // Campaign selection retains its native profile/team; only presentation resources use an alias.
    const canonical = `Data/Levels/${descriptor.native_mission.mission}.level.json`;
    if (Object.hasOwn(generatedFiles, canonical))
      throw new Error(
        `Canonical mission descriptor collides with an export resource: ${canonical}`,
      );
    (generatedFiles as Record<string, Uint8Array>)[canonical] =
      generatedFiles[`Data/Levels/${name}.level.json`]!;
  }
  for (const path of Object.keys(compiled.nativeFiles))
    if (Object.hasOwn(generatedFiles, path))
      throw new Error("Generated resource conflicts with pinned native source: " + path);
  const destinations = new Set<string>();
  for (const path of [...Object.keys(compiled.nativeFiles), ...Object.keys(generatedFiles)]) {
    const folded = path.toLowerCase();
    if (destinations.has(folded))
      throw new Error(`Case-insensitive package resource collision: ${path}`);
    destinations.add(folded);
  }
  const files = { ...compiled.nativeFiles, ...generatedFiles };
  return new Promise((resolve, reject) =>
    zip(files, { level: 0 }, (error, bytes) => (error ? reject(error) : resolve(bytes))),
  );
}

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { encode } from "fast-png";
import type { Level3D, MapCamera } from "@rle/shared";
import { renderMapBakeAsync, type BakeProgress } from "./map-bake-render.ts";
import type { BakeBounds } from "./map-compile.ts";
import { validateNativeEffectMaterial } from "./native-physical-effect-preview.ts";
import { bakeTextureDisplay } from "./bake-appearance.ts";
import { disposeObjectResources } from "./resources.ts";
import { selectNativeComponentRole, type NativeComponentRole } from "./native-component-roles.ts";
export interface NativeFramePin {
  path: string;
  sha256: string;
}
export interface NativeFrameSample {
  source_delay: number;
  source_distance: number;
  source_offset: [number, number];
  source_sound: number;
  /** Explicit reviewed time, never an independent clock or inferred interpolation. */
  clip_time_seconds: number;
}
export interface NativePhysicalFrameRequest {
  version: 1;
  owner: {
    kind: "map-patch" | "mission-patch" | "map-animation" | "mission-target";
    index: number;
  };
  source: NativeFramePin;
  profile: string;
  model: NativeFramePin;
  clip: string;
  /** Column-major GLB-local to map Z-up, including native placement. Hash is JSON array bytes. */
  placement: { matrix: number[]; sha256: string };
  camera: MapCamera;
  source_bounds: BakeBounds;
  crop: BakeBounds;
  native_anchor_minus_center: [number, number];
  receiver: NativeFramePin;
  component_selection?: { manifest: NativeFramePin; role: NativeComponentRole };
  lighting: Level3D["lighting"];
  rows: { row: number; action: number; action_done_frame: number; frames: NativeFrameSample[] }[];
}
export interface NativePhysicalFrameManifest {
  version: 1;
  owner: NativePhysicalFrameRequest["owner"];
  source: NativeFramePin;
  profile: string;
  source_bounds: BakeBounds;
  camera: MapCamera;
  receiver: NativeFramePin;
  component_selection?: { manifest: NativeFramePin; role: NativeComponentRole; nodes: number[] };
  alpha: "straight-binary-cutout";
  rows: {
    row: number;
    action: number;
    action_done_frame: number;
    frames: {
      source_delay: number;
      source_distance: number;
      source_offset: [number, number];
      source_sound: number;
      color: NativeFramePin & { width: number; height: number; encoding: "png-rgba8" };
      depth: NativeFramePin & {
        width: number;
        height: number;
        encoding: "map-ground-depth-u16";
        container: "png-gray16";
      };
      render_offset: [number, number];
      provenance: {
        model_sha256: string;
        clip: string;
        clip_time_seconds: number;
        placement_sha256: string;
      };
    }[];
  }[];
}
export async function nativeBytesHash(bytes: Uint8Array): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array(bytes))))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
export function validateNativeFrameRequest(request: NativePhysicalFrameRequest) {
  const u16 = (n: number) => Number.isInteger(n) && n >= 0 && n <= 65535;
  if (
    request.version !== 1 ||
    !request.rows.length ||
    !request.profile ||
    !request.clip ||
    request.placement.matrix.length !== 16 ||
    !request.placement.matrix.every(Number.isFinite) ||
    request.native_anchor_minus_center.some((n) => !Number.isFinite(n))
  )
    throw new Error("Invalid native physical frame request.");
  for (const pin of [
    request.model, request.source, request.receiver,
    ...(request.component_selection ? [request.component_selection.manifest] : []),
  ])
    if (!/^[a-f0-9]{64}$/.test(pin.sha256) || !pin.path)
      throw new Error("Physical frame inputs must be pinned.");
  if (
    request.component_selection &&
    !["static-receiver", "source-owner"].includes(request.component_selection.role)
  )
    throw new Error("Invalid native component selection role.");
  const [x, y, width, height] = request.source_bounds;
  const [cx, cy, cw, ch] = request.crop;
  if (
    ![x, y, width, height, cx, cy, cw, ch].every(Number.isSafeInteger) ||
    width <= 0 ||
    height <= 0 ||
    cw <= 0 ||
    ch <= 0 ||
    cx < 0 ||
    cy < 0 ||
    cx + cw > width ||
    cy + ch > height ||
    request.camera.kind !== "oblique-orthographic" ||
    request.camera.elevation_deg <= 0 ||
    request.camera.elevation_deg >= 90 ||
    !Number.isSafeInteger(request.owner.index) ||
    request.owner.index < 0 ||
    !["map-patch", "mission-patch", "map-animation", "mission-target"].includes(request.owner.kind)
  )
    throw new Error("Invalid native source frame, crop, camera or owner.");
  const rows = new Set<number>();
  for (const row of request.rows) {
    if (
      !u16(row.row) ||
      !u16(row.action) ||
      !u16(row.action_done_frame) ||
      rows.has(row.row) ||
      !row.frames.length
    )
      throw new Error("Invalid or duplicate native source row.");
    rows.add(row.row);
    for (const frame of row.frames)
      if (
        ![frame.source_delay, frame.source_distance, frame.source_sound].every(u16) ||
        frame.source_offset.length !== 2 ||
        !frame.source_offset.every(Number.isSafeInteger) ||
        !Number.isFinite(frame.clip_time_seconds) ||
        frame.clip_time_seconds < 0
      )
        throw new Error("Invalid native frame metadata or reviewed clip sample.");
  }
}
/** Exact physical poses use the production color/depth bake. The host alone selects source row/frame. */
export async function sampleNativePhysicalFrames(
  request: NativePhysicalFrameRequest,
  read: (path: string) => Promise<Uint8Array>,
  prefix: string,
  progress: (value: BakeProgress) => void = () => {},
  checkCurrent: () => void = () => {},
): Promise<{ manifest: NativePhysicalFrameManifest; files: Record<string, Uint8Array> }> {
  validateNativeFrameRequest(request);
  if (!/^Data\/[A-Za-z0-9_/-]+$/.test(prefix) || prefix.split("/").some((p) => !p || p === ".."))
    throw new Error("Invalid native frame output prefix.");
  const sourceBytes = await read(request.source.path),
    receiverBytes = await read(request.receiver.path);
  if (
    (await nativeBytesHash(sourceBytes)) !== request.source.sha256 ||
    (await nativeBytesHash(receiverBytes)) !== request.receiver.sha256
  )
    throw new Error("Native source sprite or receiver qualification hash differs.");
  const bytes = await read(request.model.path);
  if (
    (await nativeBytesHash(bytes)) !== request.model.sha256 ||
    (await nativeBytesHash(new TextEncoder().encode(JSON.stringify(request.placement.matrix)))) !==
      request.placement.sha256
  )
    throw new Error("Native physical model or placement hash differs.");
  const componentBytes = request.component_selection
    ? await read(request.component_selection.manifest.path) : undefined;
  if (
    componentBytes &&
    await nativeBytesHash(componentBytes) !== request.component_selection!.manifest.sha256
  )
    throw new Error("Native component role manifest hash differs.");
  const manager = new THREE.LoadingManager();
  manager.setURLModifier((url) => {
    if (!url.startsWith("blob:") && !url.startsWith("data:"))
      throw new Error("Native physical model must embed its resources.");
    return url;
  });
  const model = await new GLTFLoader(manager).parseAsync(new Uint8Array(bytes).buffer, "");
  const root = new THREE.Group();
  root.matrixAutoUpdate = false;
  root.matrix.fromArray(request.placement.matrix);
  root.add(model.scene);
  const mixer = new THREE.AnimationMixer(model.scene);
  const receiverPath = `${prefix}/receiver.json`;
  const files: Record<string, Uint8Array> = { [receiverPath]: receiverBytes };
  let componentSelection: ReturnType<typeof selectNativeComponentRole> | undefined;
  try {
    if (request.component_selection && componentBytes) {
      componentSelection = selectNativeComponentRole(
        model.scene, model.parser.associations,
        JSON.parse(new TextDecoder().decode(componentBytes)), request.model.sha256,
        request.owner, request.component_selection.role,
      );
      files[`${prefix}/component-roles.json`] = componentBytes;
    }
    bakeTextureDisplay("native-source").apply(model.scene);
    model.scene.traverse((node) => {
      if (!(node instanceof THREE.Mesh)) return;
      if (node instanceof THREE.SkinnedMesh)
        throw new Error("Native frame export needs qualified skinning support.");
      for (const material of Array.isArray(node.material) ? node.material : [node.material])
        validateNativeEffectMaterial(material);
    });
    const clips = model.animations.filter((clip) => clip.name === request.clip);
    if (clips.length !== 1) throw new Error("Native physical clip is missing or ambiguous.");
    const clip = clips[0]!;
    const action = mixer.clipAction(clip).setLoop(THREE.LoopOnce, 1);
    action.clampWhenFinished = true;
    action.play();
    const manifest: NativePhysicalFrameManifest = {
      version: 1,
      owner: request.owner,
      source: request.source,
      profile: request.profile,
      source_bounds: request.source_bounds,
      camera: request.camera,
      receiver: { path: receiverPath, sha256: request.receiver.sha256 },
      ...(componentSelection && request.component_selection ? { component_selection: {
        manifest: { path: `${prefix}/component-roles.json`, sha256: request.component_selection.manifest.sha256 },
        role: request.component_selection.role, nodes: componentSelection.selectedNodes,
      } } : {}),
      alpha: "straight-binary-cutout",
      rows: [],
    };
    for (const row of request.rows) {
      const output: NativePhysicalFrameManifest["rows"][number] = { ...row, frames: [] };
      for (const [index, frame] of row.frames.entries()) {
        checkCurrent();
        if (frame.clip_time_seconds > clip.duration)
          throw new Error(`Native row ${row.row} frame ${index} exceeds the approved clip.`);
        action.reset().play();
        mixer.setTime(frame.clip_time_seconds);
        root.updateMatrixWorld(true);
        const pixels = await renderMapBakeAsync(
          root,
          request.camera,
          request.source_bounds,
          request.lighting,
          null,
          new Set(),
          progress,
          checkCurrent,
          request.crop,
          true,
          "native-source",
        );
        const [, , width, height] = request.crop;
        const colorPath = `${prefix}/row-${row.row}-frame-${index}.png`;
        const depthPath = `${prefix}/row-${row.row}-frame-${index}.depth.png`;
        files[colorPath] = encode({ width, height, data: pixels.color, channels: 4, depth: 8 });
        files[depthPath] = encode({ width, height, data: pixels.depth, channels: 1, depth: 16 });
        const { clip_time_seconds, ...source } = frame;
        output.frames.push({
          ...source,
          color: {
            path: colorPath,
            sha256: await nativeBytesHash(files[colorPath]!),
            width,
            height,
            encoding: "png-rgba8",
          },
          depth: {
            path: depthPath,
            sha256: await nativeBytesHash(files[depthPath]!),
            width,
            height,
            encoding: "map-ground-depth-u16",
            container: "png-gray16",
          },
          render_offset: [
            request.source_bounds[0] +
              request.crop[0] -
              Math.floor(request.native_anchor_minus_center[0]),
            request.source_bounds[1] +
              request.crop[1] -
              Math.floor(request.native_anchor_minus_center[1]),
          ],
          provenance: {
            model_sha256: request.model.sha256,
            clip: request.clip,
            clip_time_seconds,
            placement_sha256: request.placement.sha256,
          },
        });
      }
      manifest.rows.push(output);
    }
    return { manifest, files };
  } finally {
    mixer.stopAllAction();
    componentSelection?.restore();
    mixer.uncacheRoot(model.scene);
    disposeObjectResources([model.scene]);
  }
}

/** Private source-ordered receiver acceptance; no library mutations. */
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { createTerrainGrid } from "@rle/shared";
import { EditorViewport } from "../src/editor-viewport";
import { NativeStatePresentation } from "../src/native-state-presentation";
const assert = (v: unknown, m: string) => {
  if (!v) throw Error(m);
};
const result = document.querySelector("#result")!;
const json = async (url: string) => {
  const r = await fetch(url);
  assert(r.ok, url);
  return r.json();
};
const digest = async (b: ArrayBuffer) =>
  Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", b)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
const image = (p: any) => {
  const c = document.createElement("canvas");
  c.width = 456;
  c.height = 265;
  const ctx = c.getContext("2d")!;
  ctx.putImageData(new ImageData(new Uint8ClampedArray(p.data), p.width, p.height), 0, 0);
  return c.toDataURL("image/png");
};
let viewport: EditorViewport | undefined;
try {
  const config = await json(new URLSearchParams(location.search).get("config")!);
  const entry = config.entry;
  const read = async (path: string) => {
    const r = await fetch("/library/" + path);
    assert(r.ok, path);
    return r.arrayBuffer();
  };
  const checked = async (ref: any) => {
    const b = await read(ref.path);
    assert((await digest(b)) === ref.sha256, "Changed " + ref.path);
    return JSON.parse(new TextDecoder().decode(b));
  };
  const contract = await checked(entry.contract),
    level = await checked(entry.level_data),
    data = await checked(entry.mission_data);
  const animations = contract.native.elements.filter((e: any) => e.source.kind === "map-animation");
  assert(animations.length === 15, "full 15 source animations");
  assert(
    animations
      .map((e: any) => e.source.index)
      .sort((a: number, b: number) => a - b)
      .every((index: number, i: number) => index === i),
    "exact source animation indices 0..14",
  );
  assert(
    animations.reduce((n: number, e: any) => n + e.frames.length, 0) === 493,
    "complete 493 source frames",
  );
  const boundaries = contract.native.elements.filter(
    (e: any) => e.source.kind === "mission-target",
  );
  assert(
    boundaries.length === 15 && boundaries.every((e: any) => e.frames.length === 0),
    "retain 15 order-only target boundaries",
  );
  assert(
    animations.find((e: any) => e.id === contract.focus_element_id)?.frames.length === 14,
    "14 focus phases",
  );
  const source = {
    name: entry.mission,
    data,
    level,
    camera: { kind: "oblique-orthographic" as const, elevation_deg: 35 },
  };
  const readonlyDir = (prefix = ""): any => ({
    kind: "directory",
    getDirectoryHandle: async (n: string, o: any) => {
      assert(!o?.create, "No writes");
      assert(!n.includes("/") && n !== "..", "segment");
      return readonlyDir(prefix + n + "/");
    },
    getFileHandle: async (n: string, o: any) => {
      assert(!o?.create, "No writes");
      return { kind: "file", getFile: async () => new File([await read(prefix + n)], n) };
    },
  });
  const current: any = {
    version: 1,
    map: "Croisement03 private receiver",
    size: [1408, 960],
    sceneAssets: [],
    camera: { ...source.camera },
    terrain: createTerrainGrid([0, 0, 1408, 960], 256, 0),
    groups: [],
    objects: [],
  };
  viewport = new EditorViewport({
    document: () => current,
    selection: () => null,
    level: () => level,
    showObstacles: () => false,
    showElevation: () => false,
    onSelection: () => {},
    commitTransform: () => {},
  });
  viewport.setup(document.querySelector<HTMLDivElement>("#view")!);
  let unloaded = false;
  try {
    viewport.setNativePhysicalReceiver(true);
  } catch {
    unloaded = true;
  }
  assert(unloaded, "unloaded receiver must reject");
  const receiver = await read(config.receiver.path);
  assert((await digest(receiver)) === config.receiver.sha256, "receiver pin");
  const gltf = await new GLTFLoader().parseAsync(receiver, "");
  gltf.scene.traverse((o) =>
    assert(
      !/observed native (frame0 provisional cells|proposed static samples)/i.test(
        o.name.replaceAll("_", " "),
      ),
      "duplicate observed source ownership",
    ),
  );
  const internals = viewport as any;
  internals.mapRoot.updateMatrixWorld(true);
  gltf.scene.applyMatrix4(internals.mapRoot.matrixWorld.clone().invert());
  internals.objectsRoot.add(gltf.scene);
  internals.scene.updateMatrixWorld(true);
  const frozenMatrices: string[] = [];
  gltf.scene.traverse((o) => frozenMatrices.push(JSON.stringify(o.matrixWorld.toArray())));
  assert(
    await viewport.setNativeLoopPresentation(contract, readonlyDir(), source),
    "source loaded",
  );
  viewport.setNativeArtPlaying(false);
  viewport.setStatePresentationMode("native-art");
  assert(viewport.statePresentationMode === "native-art", "actual native mode");
  const images: Record<string, string> = {};
  const phases = [];
  for (let phase = 0; phase < 14; phase++) {
    result.textContent = "RUNNING phase " + phase;
    viewport.seekNativeArt(phase * 4);
    viewport.setNativePhysicalReceiver(false);
    const expected = viewport.nativePreviewPixels();
    viewport.setNativePhysicalReceiver(true);
    const actual = viewport.nativePreviewPixels();
    let mismatches = 0;
    for (const [x, y] of config.conflicts[phase]) {
      const i = (y * actual.width + x) * 4;
      for (let c = 0; c < 4; c++) if (actual.data[i + c] !== expected.data[i + c]) mismatches++;
    }
    assert(!mismatches, "native source mismatch phase " + phase);
    images["phase-" + String(phase).padStart(2, "0")] = image(actual);
    phases.push({ phase, conflicts: config.conflicts[phase].length, mismatches });
  }
  current.camera.elevation_deg = 34;
  let cameraRejected = false;
  try {
    viewport.nativePreviewPixels();
  } catch {
    cameraRejected = true;
  }
  assert(cameraRejected, "camera mismatch must fail");
  current.camera.elevation_deg = 35;
  viewport.setNativePhysicalReceiver(false);
  const restored = viewport.nativePreviewPixels();
  const art = internals.currentNativeArt.pixels();
  assert(
    restored.data.every((v: number, i: number) => v === art.data[i]),
    "source receiver restoration",
  );
  viewport.setStatePresentationMode("physical");
  assert(viewport.statePresentationMode === "physical", "free-camera mode");
  let j = 0;
  gltf.scene.traverse((o) =>
    assert(JSON.stringify(o.matrixWorld.toArray()) === frozenMatrices[j++], "geometry moved"),
  );
  const invalid = structuredClone(contract.native);
  invalid.background.sha256 = "0".repeat(64);
  const isolated = new NativeStatePresentation();
  let changedRejected = false;
  try {
    await isolated.set(invalid, source, async (r) => new Uint8Array(await read(r.path)));
  } catch {
    changedRejected = true;
  } finally {
    isolated.dispose();
  }
  assert(changedRejected, "changed source hash must fail");
  (window as any).__migrationImages = images;
  (window as any).proof = {
    phases,
    unloaded,
    cameraRejected,
    changedRejected,
    receiverRestored: true,
    freeCameraGeometryUnchanged: true,
    limits: [
      "Native composition only; physical legacy depth conflicts remain",
      "No geometry, texture or bank completion approval",
    ],
  };
  result.textContent = "PASS " + JSON.stringify((window as any).proof);
} catch (e) {
  result.textContent = "FAIL " + String(e);
  console.error(e);
} finally {
  viewport?.dispose();
}

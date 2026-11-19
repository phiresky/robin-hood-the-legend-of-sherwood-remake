import { matchingDelivery, readModelDeliveries, type LossyModel } from "./model-deliveries.ts";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { createGltfLoader } from "./gltf-loader.ts";
import {
  assetNodeKey,
  assetPartAppearanceExtras,
  assetVariantId,
  descriptorForSource,
  parseExternalAssetSources,
  parseProjectionAssetDescriptor,
  parseProjectionAssetIndex,
  safeLibraryPath,
  selectGlbScene,
  type ExternalAssetSource,
  type GameplayAssetDescriptor,
  type SceneAssetSource,
  type ProjectionAssetDescriptor,
  type ProjectionAssetEntry,
} from "@rle/shared";
import { isNotFound, readJson, subdir } from "./fs.ts";
import { SceneAssetLoader, retainSceneAnimations } from "./scene-assets.ts";
import { readLossyModel, lossyApplies } from "./lossy-models.ts";
import { disposeObjectResources } from "./resources.ts";
import {
  hasGameplayEndpoints,
  type PlacementAsset,
  type PlacementAppearanceIds,
} from "./asset-commands.ts";

export async function libraryFile(root: FileSystemDirectoryHandle, path: string): Promise<File> {
  if (!safeLibraryPath(path)) throw new Error(`Unsafe library path: ${path}`);
  const parts = path.split("/");
  const name = parts.pop()!;
  const dir = await subdir(root, parts);
  if (!dir) throw new Error(`Missing asset directory: ${path}`);
  return (await dir.getFileHandle(name)).getFile();
}

async function hash(bytes: ArrayBuffer): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

/**
 * Restore gameplay that the catalog keeps out of its rows (bulky typed masks). The referenced
 * file is read only when a descriptor is actually used and must match its catalog hash.
 */
export async function withGameplay<
  T extends Pick<ProjectionAssetEntry, "id" | "editor" | "gameplay_ref">,
>(
  root: FileSystemDirectoryHandle,
  entry: T,
): Promise<T> {
  const ref = entry.gameplay_ref;
  if (!ref || !entry.editor || (entry.editor as GameplayAssetDescriptor).gameplay !== undefined)
    return entry;
  const bytes = await (await libraryFile(root, ref.path)).arrayBuffer();
  if ((await hash(bytes)) !== ref.sha256)
    throw new Error(`Asset gameplay changed: ${entry.id}`);
  const document: unknown = JSON.parse(new TextDecoder().decode(bytes));
  const gameplay = ref.key ? (document as Record<string, unknown> | null)?.[ref.key] : document;
  if (!gameplay || typeof gameplay !== "object" || Array.isArray(gameplay))
    throw new Error(`Asset gameplay reference is invalid: ${entry.id}`);
  const editor = parseProjectionAssetDescriptor({ ...entry.editor, gameplay });
  if (editor.id !== entry.editor.id)
    throw new Error(`Asset gameplay identity mismatch: ${entry.id}`);
  return { ...entry, editor };
}

async function indexedAsset(
  root: FileSystemDirectoryHandle,
  entry: Pick<ProjectionAssetEntry, "id" | "editor" | "descriptor_sha256" | "gameplay_ref">,
  gameplay = false,
): Promise<ProjectionAssetEntry> {
  let indexed: ProjectionAssetEntry | undefined;
  if (entry.editor && entry.descriptor_sha256) indexed = entry as ProjectionAssetEntry;
  else {
    const id = entry.id.replace(/--state-(initial|applied)$/, "");
    indexed = (await listProjectionAssets(root)).find((asset) => asset.id === id);
    if (!indexed?.editor || !indexed.descriptor_sha256)
      throw new Error(`Asset index lacks editor data: ${id}`);
  }
  return gameplay ? withGameplay(root, indexed) : indexed;
}

function restoreNodeNames(gltf: Awaited<ReturnType<GLTFLoader["parseAsync"]>>) {
  gltf.scene.traverse((node) => {
    const index = gltf.parser?.associations.get(node)?.nodes;
    if (index !== undefined) {
      const name = gltf.parser.json.nodes[index]?.name;
      if (typeof name === "string") node.name = name;
    }
  });
}

function previewLoader() {
  return createGltfLoader();
}

/** The projection-model index is separate from the cutout library index. */
export async function listProjectionAssets(
  root: FileSystemDirectoryHandle,
  map?: string,
): Promise<ProjectionAssetEntry[]> {
  const dir = await subdir(root, ["3d-assets"]);
  if (!dir) return [];
  let index: unknown;
  try {
    index = await readJson(dir, "index.json");
  } catch (error) {
    if (isNotFound(error)) return [];
    throw error;
  }
  const entries = parseProjectionAssetIndex(index)
    .filter((entry) => !map || entry.source_map.toLowerCase() === map.toLowerCase())
    .map((entry) => ({
      ...entry,
      descriptor: `3d-assets/${entry.descriptor}`,
      model: `3d-assets/${entry.model}`,
      ...(entry.preview_model ? { preview_model: `3d-assets/${entry.preview_model}` } : {}),
      ...(entry.lossy_model ? { lossy_model: `3d-assets/${entry.lossy_model}` } : {}),
      ...(entry.gameplay_ref
        ? { gameplay_ref: { ...entry.gameplay_ref, path: `3d-assets/${entry.gameplay_ref.path}` } }
        : {}),
    }));
  return entries;
}

/** Read alternate appearances only for a card the user opens, not for every catalog entry. */
export async function listProjectionAppearances(
  root: FileSystemDirectoryHandle,
  entry: ProjectionAssetEntry,
): Promise<ProjectionAssetEntry[]> {
  const indexed = await indexedAsset(root, entry, true);
  const descriptor = parseProjectionAssetDescriptor(indexed.editor);
  if (
    descriptor.id !== entry.id ||
    descriptor.source_map.toLowerCase() !== entry.source_map.toLowerCase()
  )
    throw new Error(`Asset catalog identity mismatch: ${entry.id}`);
  if (entry.model_scene !== descriptor.model_scene)
    throw new Error(`Asset catalog scene mismatch: ${entry.id}`);
  const variants = descriptor.state_variants ?? descriptor.standalone_variants;
  if (hasGameplayEndpoints(descriptor)) return [indexed];
  if (!variants) return [indexed];
  const parent = entry.descriptor.split("/").slice(0, -1).join("/");
  return [
    ...(descriptor.standalone_variants ? [indexed] : []),
    ...(["initial", "applied"] as const).flatMap((state) => {
      const variant = variants[state];
      return variant
        ? [
            {
              ...indexed,
              id: assetVariantId(entry.id, state),
              name: variant.name,
              state_variant: state,
              model: `${parent}/${variant.model}`,
              model_scene: variant.model_scene,
              preview_model:
                variant.model === descriptor.model && variant.model_scene
                  ? entry.preview_model
                  : undefined,
              lossy_model: variant.model === descriptor.model ? entry.lossy_model : undefined,
              model_sha256: variant.model === descriptor.model ? entry.model_sha256 : undefined,
            },
          ]
        : [];
    }),
  ];
}

/** Library model path -> lossy model path, both prefixed like saved references. */
export async function listLossyModels(
  root: FileSystemDirectoryHandle,
): Promise<Map<string, LossyModel>> {
  const models = new Map<string, LossyModel>();
  const dir = await subdir(root, ["3d-assets"]);
  if (dir) {
    try {
      for (const entry of parseProjectionAssetIndex(await readJson(dir, "index.json")))
        if (entry.lossy_model) models.set(`3d-assets/${entry.model}`, `3d-assets/${entry.lossy_model}`);
    } catch (error) {
      if (!isNotFound(error)) throw error;
    }
  }
  for (const entry of await readModelDeliveries(root)) models.set(entry.model, entry);
  return models;
}

export interface PreparedProjectionAsset {
  descriptor: ProjectionAssetDescriptor;
  reference: ExternalAssetSource;
  asset: THREE.Object3D;
  sources: Map<string, THREE.Object3D>;
  appearanceIds: PlacementAppearanceIds;
}

/** Owns resources until the caller adopts the result. Failed loads clean up. */
export async function readPinnedAssetDescriptors(
  root: FileSystemDirectoryHandle,
  references: ExternalAssetSource[],
  sceneAssets: SceneAssetSource[] = [],
  onWarning: (message: string) => void = console.warn,
): Promise<Map<string, ProjectionAssetDescriptor>> {
  parseExternalAssetSources(references);
  const pinned = [...references, ...sceneAssets.filter((source) => source.descriptor)];
  if (!pinned.length) return new Map();
  const catalog = new Map((await listProjectionAssets(root)).map((entry) => [entry.id, entry]));
  // Hydrate each referenced catalog entry once, however many saved references share it.
  const hydrated = new Map<string, Promise<ProjectionAssetEntry>>();
  const entries = await Promise.all(
    pinned.map((reference) => {
      const id = reference.id.replace(/--state-(initial|applied)$/, "");
      const entry = catalog.get(id);
      if (!entry?.editor) throw new Error(`Missing asset descriptor: ${reference.id}`);
      if (!hydrated.has(id)) hydrated.set(id, withGameplay(root, entry));
      return hydrated.get(id)!;
    }),
  );
  return new Map(
    pinned.map((reference, index) => {
      const entry = entries[index]!;
      if (!entry.editor) throw new Error(`Missing asset descriptor: ${reference.id}`);
      if (entry.descriptor !== reference.descriptor)
        throw new Error(`Asset descriptor path changed: ${reference.id}`);
      if (entry.descriptor_sha256 !== reference.descriptor_sha256)
        onWarning(`Asset descriptor changed: ${reference.id}. Using the current library version.`);
      const descriptor =
        "role" in reference
          ? parseProjectionAssetDescriptor(entry.editor)
          : descriptorForSource(reference, entry.editor);
      return [reference.id, descriptor] as const;
    }),
  );
}

export async function prepareProjectionAsset(
  root: FileSystemDirectoryHandle,
  entry: Pick<
    ProjectionAssetEntry,
    "id" | "descriptor" | "model" | "state_variant" | "model_scene" | "lossy_model" | "model_sha256"
  >,
  _map: string,
  expected?: ExternalAssetSource,
  sharedLoader?: SceneAssetLoader,
  pinnedDescriptor?: ProjectionAssetDescriptor,
): Promise<PreparedProjectionAsset> {
  if (expected) parseExternalAssetSources([expected]);
  const indexed = pinnedDescriptor ? undefined : await indexedAsset(root, entry, true);
  const descriptorHash = indexed?.descriptor_sha256 ?? expected?.descriptor_sha256;
  if (!descriptorHash) throw new Error(`Missing descriptor pin: ${entry.id}`);
  if (expected && expected.descriptor_sha256 !== descriptorHash)
    console.warn(`Asset descriptor changed: ${entry.id}. Using the current library version.`);
  const original = pinnedDescriptor ?? parseProjectionAssetDescriptor(indexed!.editor);
  const variant =
    !pinnedDescriptor && entry.state_variant
      ? (original.state_variants ?? original.standalone_variants)?.[entry.state_variant]
      : undefined;
  if (entry.state_variant && !variant && !pinnedDescriptor)
    throw new Error(`Unknown static asset variant: ${entry.state_variant}`);
  const descriptor = variant
    ? {
        ...original,
        id: assetVariantId(original.id, entry.state_variant!),
        name: `${original.name} — ${variant.name}`,
        model: variant.model,
        model_scene: variant.model_scene,
        parts: variant.parts ?? original.parts,
        state_variants: undefined,
        standalone_variants: undefined,
      }
    : original;
  if (descriptor.id !== entry.id) throw new Error(`Asset identity mismatch: ${entry.id}`);
  if (descriptor.editor_usage === "map-background")
    throw new Error("Map backgrounds are part of the map and cannot be inserted as objects");
  const parent = entry.descriptor.split("/").slice(0, -1).join("/");
  const modelPath = parent ? `${parent}/${descriptor.model}` : descriptor.model;
  if (entry.model_scene !== descriptor.model_scene)
    throw new Error(`Asset model scene mismatch: ${entry.id}`);
  if (
    expected &&
    ["id", "descriptor", "model", "state_variant", "model_scene"].some(
      (key) => expected[key as keyof ExternalAssetSource] !== entry[key as keyof typeof entry],
    )
  )
    throw new Error(`Asset saved reference mismatch: ${entry.id}`);
  if (modelPath !== entry.model) throw new Error(`Asset model path mismatch: ${entry.id}`);
  // Deployments can supply the verified source hash without serving original model bytes.
  // Local catalogs without that hash still read the original for new insertions.
  const indexedLossy = entry.lossy_model && lossyApplies(entry.model) ? entry.lossy_model : undefined;
  const read = (path: string) => libraryFile(root, path);
  if (expected && entry.model_sha256 && expected.model_sha256 !== entry.model_sha256)
    throw new Error(`Asset model changed: ${entry.id}`);
  const registered = sharedLoader
    ? sharedLoader.registeredDelivery(entry.model)
    : (await listLossyModels(root)).get(entry.model);
  const sourceHash = entry.model_sha256 ?? expected?.model_sha256 ??
    (typeof registered === "object" ? registered.model_sha256 : undefined);
  const lossy = lossyApplies(entry.model)
    ? (registered ? matchingDelivery(registered, sourceHash) : indexedLossy)
    : undefined;
  let lossyBytes = lossy && sourceHash ? await readLossyModel(read, lossy) : null;
  let modelBytes: ArrayBuffer | null = null,
    modelHash: string;
  if (lossyBytes) modelHash = sourceHash!;
  else {
    modelBytes = await (await libraryFile(root, entry.model)).arrayBuffer();
    modelHash = await hash(modelBytes);
    if (expected && expected.model_sha256 !== modelHash)
      throw new Error(`Asset model changed: ${entry.id}`);
    if (lossy && !expected) lossyBytes = await readLossyModel(read, lossy);
  }
  const displayBytes = (lossyBytes ?? modelBytes)!;
  const resourcePins = (resources: ExternalAssetSource["resources"]) =>
    (resources ?? [])
      .map((resource) => `${resource.path}:${resource.sha256}`)
      .sort()
      .join("\n");
  if (expected && resourcePins(expected.resources) !== resourcePins(descriptor.resources))
    throw new Error(`Asset saved resource pins mismatch: ${entry.id}`);
  const reference = {
    id: entry.id,
    descriptor: entry.descriptor,
    model: entry.model,
    descriptor_sha256: descriptorHash,
    model_sha256: modelHash,
    ...(descriptor.resources ? { resources: descriptor.resources } : {}),
    ...(entry.model_scene ? { model_scene: entry.model_scene } : {}),
    ...(entry.state_variant ? { state_variant: entry.state_variant } : {}),
  };
  parseExternalAssetSources([reference]);
  let asset: THREE.Object3D | null = null;
  try {
    if (entry.model.endsWith(".gltf") || descriptor.resources !== undefined) {
      const loader = sharedLoader ?? new SceneAssetLoader(root);
      try {
        asset = await loader.load(
          { ...reference, role: "objects", resources: descriptor.resources ?? [] },
          lossyBytes ?? undefined,
        );
      } finally {
        if (!sharedLoader) loader.dispose();
      }
    } else {
      const gltf = await createGltfLoader().parseAsync(
        selectGlbScene(displayBytes, entry.model_scene),
        "",
      );
      asset = gltf.scene;
      retainSceneAnimations(asset, gltf.animations, gltf.scenes);
      restoreNodeNames(gltf);
    }
    const mapRoot = asset.children.find((child) => child.name === "map");
    if (!mapRoot || mapRoot.children.length !== 1)
      throw new Error(`Standalone asset requires exactly one group: ${entry.id}`);
    const group = mapRoot.children[0]!;
    // Keep UUID-bound clips with the logical group when insertion extracts it.
    group.animations = asset.animations;
    // Pinned descriptors already carry the appearance ID, but model groups
    // retain the base asset ID for every state.
    const groupId = entry.state_variant
      ? descriptor.id.replace(/--state-(initial|applied)$/, "")
      : descriptor.id;
    if (group.userData.asset_group !== groupId)
      throw new Error(`Standalone group mismatch: ${entry.id}`);
    // Children below the map wrapper are Z-up. Their transforms must match the
    // local collision frame; the exporter bakes all parent transforms in meshes.
    const identity = new THREE.Matrix4();
    group.updateMatrix();
    if (!group.matrix.equals(identity))
      throw new Error(`Standalone group has an unbaked transform: ${entry.id}`);
    const sources = new Map<string, THREE.Object3D>();
    const parts = new Map(descriptor.parts.map((part) => [part.node, part]));
    for (const node of group.children) {
      const part = parts.get(node.name);
      const key = assetNodeKey(entry.id, node.name);
      if (
        !part ||
        sources.has(key) ||
        node.userData.source_obstacle !== part.source_obstacle ||
        JSON.stringify(node.userData.source_components) !==
          JSON.stringify(part.source_components) ||
        (part.mission_profile !== undefined &&
          node.userData.mission_patch_profile !== part.mission_profile) ||
        (part.scenery !== undefined) !== (node.userData.scenery === true)
      )
        throw new Error(`Unexpected or duplicate standalone part: ${node.name}`);
      let meshes = 0;
      node.traverse((child) => {
        if ((child as THREE.Mesh).isMesh) meshes++;
      });
      if (part.gameplay_only === true) {
        if (meshes || node.userData.gameplay_only !== true)
          throw new Error(`Invalid gameplay-only frame: ${node.name}`);
      } else if (!meshes || node.userData.gameplay_only === true)
        throw new Error(`Standalone part has no mesh: ${node.name}`);
      node.userData = assetPartAppearanceExtras(node.userData, part.appearance);
      sources.set(key, node);
    }
    if (sources.size !== parts.size) throw new Error(`Missing standalone asset parts: ${entry.id}`);
    const appearanceIds = new Set<string>();
    for (const node of sources.values())
      node.traverse((child) => {
        const extras = child.userData;
        for (const field of ["reveal_hide_when_applied", "reveal_show_when_applied"] as const) {
          const ids = extras[field];
          if (ids === undefined) continue;
          if (
            !Array.isArray(ids) ||
            ids.some((id) => typeof id !== "string" || !id) ||
            (field === "reveal_show_when_applied" && !ids.length)
          )
            throw new Error(`Invalid appearance IDs on ${child.name}`);
          for (const id of ids) appearanceIds.add(id);
        }
        const patch = extras.reveal_material_patch,
          state = extras.reveal_material_state;
        if (patch !== undefined || state !== undefined) {
          if (typeof patch !== "string" || !patch || (state !== "covered" && state !== "revealed"))
            throw new Error(`Invalid appearance material on ${child.name}`);
          appearanceIds.add(patch);
        }
      });
    return {
      descriptor,
      reference,
      asset,
      sources,
      appearanceIds: appearanceIds.size ? { [reference.id]: [...appearanceIds].sort() } : {},
    };
  } catch (error) {
    if (asset) disposeObjectResources([asset]);
    throw error;
  }
}

/** Load all render states before publishing a new gameplay-enabled placement. */
export async function prepareProjectionPlacement(
  root: FileSystemDirectoryHandle,
  entry: ProjectionAssetEntry,
  map: string,
): Promise<PreparedProjectionAsset & { additionalAssets: PlacementAsset[] }> {
  if (
    entry.state_variant &&
    hasGameplayEndpoints(
      parseProjectionAssetDescriptor((await indexedAsset(root, entry, true)).editor),
    )
  )
    throw new Error("Insert the complete gameplay asset instead of a single endpoint");
  const primary = await prepareProjectionAsset(root, entry, map);
  const additionalAssets: PlacementAsset[] = [];
  if (!hasGameplayEndpoints(primary.descriptor)) return { ...primary, additionalAssets };
  try {
    const variant = primary.descriptor.state_variants?.applied;
    const initial = primary.descriptor.state_variants?.initial;
    if (
      initial &&
      (initial.model !== primary.descriptor.model ||
        initial.model_scene !== primary.descriptor.model_scene ||
        JSON.stringify(initial.parts ?? primary.descriptor.parts) !==
          JSON.stringify(primary.descriptor.parts))
    )
      throw new Error("Gameplay asset primary model must be its initial endpoint");
    if (!variant || entry.state_variant)
      throw new Error("Gameplay asset needs an applied model variant");
    const parent = entry.descriptor.split("/").slice(0, -1).join("/");
    const applied = await prepareProjectionAsset(
      root,
      {
        ...entry,
        id: assetVariantId(primary.descriptor.id, "applied"),
        state_variant: "applied",
        model: parent ? `${parent}/${variant.model}` : variant.model,
        model_scene: variant.model_scene,
        lossy_model: variant.model === primary.descriptor.model ? entry.lossy_model : undefined,
        model_sha256: variant.model === primary.descriptor.model ? entry.model_sha256 : undefined,
      },
      map,
    );
    primary.asset.add(applied.asset);
    primary.appearanceIds = { ...primary.appearanceIds, ...applied.appearanceIds };
    for (const [key, node] of applied.sources) {
      if (primary.sources.has(key)) throw new Error(`Duplicate endpoint model node ${key}`);
      primary.sources.set(key, node);
    }
    additionalAssets.push({
      descriptor: { ...applied.descriptor, state_variants: primary.descriptor.state_variants },
      reference: applied.reference,
    });
    return { ...primary, additionalAssets };
  } catch (error) {
    disposeObjectResources([primary.asset]);
    throw error;
  }
}

/** The caller owns preview model resources and must dispose them when retired. */
export async function loadProjectionAssetPreview(
  root: FileSystemDirectoryHandle,
  entry: ProjectionAssetEntry,
): Promise<THREE.Object3D> {
  const indexed = await indexedAsset(root, entry);
  if (entry.editor_usage === "map-background") {
    const descriptor = parseProjectionAssetDescriptor(indexed.editor);
    const bytes = await (await libraryFile(root, entry.model)).arrayBuffer();
    const loader = new SceneAssetLoader(root);
    try {
      return await loader.load({
        id: entry.id,
        role: "ground",
        model: entry.model,
        model_scene: entry.model_scene,
        model_sha256: await hash(bytes),
        resources: descriptor.resources ?? [],
      });
    } finally {
      loader.dispose();
    }
  }
  if (entry.preview_model) {
    const original = parseProjectionAssetDescriptor(indexed.editor);
    const variant = entry.state_variant
      ? (original.state_variants ?? original.standalone_variants)?.[entry.state_variant]
      : undefined;
    if (entry.state_variant && !variant)
      throw new Error(`Unknown static asset variant: ${entry.state_variant}`);
    if (entry.model_scene !== (variant ? variant.model_scene : original.model_scene))
      throw new Error(`Asset preview scene mismatch: ${entry.id}`);
    const bytes = await (await libraryFile(root, entry.preview_model)).arrayBuffer();
    let selected: ArrayBuffer;
    try {
      selected = selectGlbScene(bytes, entry.model_scene);
    } catch (error) {
      // An older preview may predate the shared state file; use the exact full model.
      if (!entry.model_scene) throw error;
      const prepared = await prepareProjectionAsset(root, entry, entry.source_map);
      for (const part of prepared.descriptor.parts)
        prepared.sources.get(assetNodeKey(prepared.descriptor.id, part.node))!.visible =
          !part.default_hidden;
      return prepared.asset;
    }
    const gltf = await previewLoader().parseAsync(selected, "");
    retainSceneAnimations(gltf.scene, gltf.animations, gltf.scenes);
    restoreNodeNames(gltf);
    const preview = gltf.scene;
    const mapRoot = preview.children.find((child) => child.name === "map");
    const group = mapRoot?.children[0];
    if (group) group.animations = preview.animations;
    if (group)
      for (const part of variant?.parts ?? original.parts) {
        const node = group.children.find((child) => child.name === part.node);
        if (node) node.visible = !part.default_hidden;
      }
    return preview;
  }
  const prepared = await prepareProjectionAsset(root, entry, entry.source_map);
  for (const part of prepared.descriptor.parts) {
    const node = prepared.sources.get(assetNodeKey(prepared.descriptor.id, part.node));
    if (node) node.visible = !part.default_hidden;
  }
  return prepared.asset;
}

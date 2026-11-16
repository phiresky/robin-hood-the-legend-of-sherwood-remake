import * as THREE from "three";

export type NativeComponentRole = "static-receiver" | "source-owner";
export interface NativeComponentManifest {
  version: 1;
  model_sha256: string;
  owner: { kind: string; index: number };
  components: { node: number; role: NativeComponentRole }[];
}
export interface NativeNodeAssociation {
  nodes?: number;
}

/** Roles apply to complete physical mesh nodes, including every material primitive. */
export function selectNativeComponentRole(
  scene: THREE.Object3D,
  associations: Pick<ReadonlyMap<THREE.Object3D, NativeNodeAssociation>, "get">,
  value: unknown,
  modelSha256: string,
  owner: { kind: string; index: number },
  selected: NativeComponentRole,
): { restore: () => void; selectedNodes: number[]; excludedNodes: number[] } {
  const manifest = value as NativeComponentManifest;
  if (
    !manifest || manifest.version !== 1 ||
    manifest.model_sha256 !== modelSha256 ||
    !manifest.owner || manifest.owner.kind !== owner.kind || manifest.owner.index !== owner.index ||
    !Array.isArray(manifest.components) || !manifest.components.length ||
    !["static-receiver", "source-owner"].includes(selected)
  ) throw new Error("Invalid native component manifest, model hash, owner or selected role.");
  const roles = new Map<number, NativeComponentRole>();
  for (const component of manifest.components) {
    if (!component || !Number.isSafeInteger(component.node) || component.node < 0 ||
      !["static-receiver", "source-owner"].includes(component.role) || roles.has(component.node))
      throw new Error("Invalid or duplicate native component node role.");
    roles.set(component.node, component.role);
  }
  const meshes: { mesh: THREE.Mesh; node: number }[] = [];
  const used = new Set<number>();
  scene.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    let ancestor: THREE.Object3D | null = object;
    let node: number | undefined;
    while (ancestor) {
      const candidate = associations.get(ancestor)?.nodes;
      if (candidate !== undefined) { node = candidate; break; }
      if (ancestor === scene) break;
      ancestor = ancestor.parent;
    }
    if (node === undefined || !Number.isSafeInteger(node) || !roles.has(node))
      throw new Error("Loaded native mesh lacks an explicit component node role.");
    used.add(node);
    meshes.push({ mesh: object, node });
  });
  if (!meshes.length || roles.size !== used.size || [...roles.keys()].some((node) => !used.has(node)))
    throw new Error("Component manifest contains unknown or unloaded mesh nodes.");
  const selectedNodes = [...used].filter((node) => roles.get(node) === selected).sort((a, b) => a - b);
  if (!selectedNodes.length) throw new Error("Selected native component role has no physical meshes.");
  const excludedNodes = [...used].filter((node) => roles.get(node) !== selected).sort((a, b) => a - b);
  const changed: { mesh: THREE.Mesh; mask: number }[] = [];
  for (const { mesh, node } of meshes) {
    if (roles.get(node) === selected) continue;
    changed.push({ mesh, mask: mesh.layers.mask });
    // Layers exclude only this draw, preserving transforms and independently assigned descendants.
    mesh.layers.mask = 0;
  }
  return { selectedNodes, excludedNodes, restore() {
    for (const { mesh, mask } of changed) mesh.layers.mask = mask;
  } };
}

import { safeLibraryPath } from "@rle/shared";
import { isNotFound, readJson } from "./fs.ts";

export interface ModelDelivery {
  model: string;
  lossy_model: string;
  model_sha256: string;
  lossy_sha256: string;
  preserves_material_indices?: true;
}
export type LossyModel = string | ModelDelivery;

/** Separate from palette entries: state-only and animated models also have deliveries. */
export function parseModelDeliveries(value: unknown): ModelDelivery[] {
  const doc = value as { version?: unknown; models?: unknown } | null;
  if (!doc || doc.version !== 1 || !Array.isArray(doc.models))
    throw new Error("Invalid model delivery registry");
  const seen = new Set<string>();
  return doc.models.map((entry: ModelDelivery) => {
    if (!entry || typeof entry !== "object") throw new Error("Invalid model delivery");
    for (const key of ["model", "lossy_model"] as const)
      if (typeof entry[key] !== "string" || !safeLibraryPath(entry[key]) || !entry[key].endsWith(".glb"))
        throw new Error(`Unsafe model delivery ${key}`);
    for (const key of ["model_sha256", "lossy_sha256"] as const)
      if (typeof entry[key] !== "string" || !/^[a-f0-9]{64}$/.test(entry[key]))
        throw new Error(`Invalid model delivery ${key}`);
    if (entry.model === entry.lossy_model || seen.has(entry.model))
      throw new Error(`Duplicate or self-replacing model delivery: ${entry.model}`);
    if (entry.preserves_material_indices !== undefined && entry.preserves_material_indices !== true)
      throw new Error("Invalid model delivery material-index capability");
    seen.add(entry.model);
    return { model: entry.model, lossy_model: entry.lossy_model,
      model_sha256: entry.model_sha256, lossy_sha256: entry.lossy_sha256,
      ...(entry.preserves_material_indices ? { preserves_material_indices: true as const } : {}) };
  });
}

export function matchingDelivery(delivery: LossyModel | undefined, sourceHash?: string): LossyModel | undefined {
  return typeof delivery === "string" || delivery?.model_sha256 === sourceHash ? delivery : undefined;
}

export async function readModelDeliveries(root: FileSystemDirectoryHandle): Promise<ModelDelivery[]> {
  try { return parseModelDeliveries(await readJson(root, "model-deliveries.json")); }
  catch (error) { if (isNotFound(error)) return []; throw error; }
}

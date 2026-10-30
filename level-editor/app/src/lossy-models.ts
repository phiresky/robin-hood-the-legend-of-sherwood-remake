import type { LossyModel } from "./model-deliveries.ts";
/** Lossy models are validated against their sources when the asset index is published. */
export async function readLossyModel(
  read: (path: string) => Promise<File>,
  lossy: LossyModel,
): Promise<ArrayBuffer> {
  const bytes = await (await read(typeof lossy === "string" ? lossy : lossy.lossy_model)).arrayBuffer();
  if (typeof lossy !== "string") {
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
      (value) => value.toString(16).padStart(2, "0")).join("");
    if (digest !== lossy.lossy_sha256) throw new Error(`Model delivery changed: ${lossy.lossy_model}`);
  }
  return bytes;
}

/** Lossy derivatives are self-contained GLBs (shared resources embedded); only GLB sources have them. */
export function lossyApplies(model: string): boolean {
  return model.endsWith(".glb");
}

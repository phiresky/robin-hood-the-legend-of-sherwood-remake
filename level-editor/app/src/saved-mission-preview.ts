import type { Level3D } from "@rle/shared";
import type { MissionData } from "./mission.ts";

/** Resolve source-only context without importing or modifying authored mission data. */
export async function savedMissionPreviewSource(
  document: Pick<Level3D, "map" | "sourceMap" | "mission">,
  read: (name: string) => Promise<MissionData>,
): Promise<MissionData | null> {
  const name = document.mission?.importedFrom;
  if (!name) return null;
  const source = await read(name);
  const map = document.sourceMap ?? document.map;
  if (source.map.toLowerCase() !== map.toLowerCase())
    throw new Error(`Saved mission ${name} belongs to ${source.map}, not map ${map}`);
  return source;
}

import type { AssetSceneryAnimation } from "../../shared/src/asset-gameplay.ts";

export type SceneryAmbiance = "Day" | "Fog" | "Night";

/** Select the supported Day/Fog/Night preview bank. Other mission ambiances retain
 * the existing Day preview; this does not promise Attack/Custom bank support. */
export function sceneryAmbianceOf(missionAmbiance: string | null): SceneryAmbiance {
  return missionAmbiance === "Fog" || missionAmbiance === "Night" ? missionAmbiance : "Day";
}

/** The bank the native game would load for this sprite in a mission of `ambiance`: its declared
 * Fog/Night replacement, else the Day `resourceDirectory` (the native missing-folder fallback). */
export function sceneryResourceDirectory(
  animation: Pick<AssetSceneryAnimation, "resourceDirectory" | "ambianceResourceDirectories">,
  ambiance: SceneryAmbiance,
): string | undefined {
  if (ambiance === "Day") return animation.resourceDirectory;
  return animation.ambianceResourceDirectories?.[ambiance] ?? animation.resourceDirectory;
}

/** Game-space point of the preview sprite anchor, moved `viewLift` along the view ray. The map
 * projection (y - z) is unchanged; only the depth used for occlusion moves toward the camera. */
export function sceneryDisplayAnchor(
  sprite: { position_x: number; position_y: number; elevation: number },
  center: readonly [number, number],
  viewLift = 0,
): [number, number, number] {
  return [
    sprite.position_x + center[0],
    sprite.position_y + center[1] + sprite.elevation + viewLift,
    sprite.elevation + viewLift,
  ];
}

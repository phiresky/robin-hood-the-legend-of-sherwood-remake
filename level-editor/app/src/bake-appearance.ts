import type * as THREE from "three";
import type { Level3D } from "@rle/shared";
import { SunLighting } from "./sun-lighting.ts";
import { TextureDisplay } from "./texture-display.ts";

/** Native source-emissive materials already contain their complete authored color. */
export type BakeAppearance = "map" | "native-source";

export function bakeTextureDisplay(appearance: BakeAppearance): TextureDisplay {
  const display = new TextureDisplay();
  if (appearance === "native-source") display.smooth = false;
  return display;
}

export function syncBakeLighting(
  sunlight: SunLighting,
  appearance: BakeAppearance,
  lighting: Level3D["lighting"],
  roots: THREE.Object3D[],
  bounds: THREE.Box3,
): void {
  if (appearance === "native-source") {
    // Disabling the directional sun alone retains ambient diffuse illumination.
    // Source-emissive sampling must exclude both to avoid adding color twice.
    sunlight.root.visible = false;
    return;
  }
  sunlight.sync(lighting, roots, bounds);
}

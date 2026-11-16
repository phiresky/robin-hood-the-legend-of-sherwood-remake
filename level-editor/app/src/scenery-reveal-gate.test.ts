import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { assetPartAppearanceExtras } from "@rle/shared";
import { PatchDisplay, applyPlacementPatches, isShownBelow } from "./patch-display.ts";
import { SceneryLayer } from "./scenery-layer.ts";

const ASSET = "york-native-bougie02";
const NODE = `asset:${ASSET}:scenery-animation`;

/** The viewport's part view for a placed scenery-animation part, built the way the viewport does. */
function placedPart(mapping: Record<string, string> | undefined) {
  const objectsRoot = new THREE.Group();
  const wrapper = new THREE.Group();
  const rot = new THREE.Group();
  wrapper.add(rot);
  objectsRoot.add(wrapper);
  const source = new THREE.Object3D();
  source.name = "scenery-animation";
  // Descriptor part appearance (author-scenery-animation-asset `appearance.show`) as the
  // projection library applies it to the standalone part node.
  source.userData = assetPartAppearanceExtras({ gameplay_only: true }, { show: ["appearance-1"] });
  const node = source.clone(true);
  const document = {
    groups: [
      {
        id: ASSET,
        transform: { dx: 0, dy: 0, dz: 0, rot_deg: 0 },
        ...(mapping ? { patches: { [ASSET]: mapping } } : {}),
      },
    ],
  };
  applyPlacementPatches(node, document as never, { node: NODE, group: ASSET }, new Set([NODE]));
  rot.add(node);
  return { objectsRoot, wrapper, rot, node };
}

test("a revealed-only scenery part follows the placement's reveal patch through PatchDisplay", () => {
  const { objectsRoot, rot, node } = placedPart({ "appearance-1": "patch-001" });
  assert.deepEqual(node.userData.reveal_show_when_applied, ["patch-001"]);
  const display = new PatchDisplay();
  display.apply(objectsRoot);
  assert.equal(isShownBelow(node, rot), false, "covered keep: candle part hidden");
  display.set("patch-001", true);
  display.apply(objectsRoot);
  assert.equal(isShownBelow(node, rot), true, "revealed keep: candle part shown");
  display.set("patch-002", true);
  display.set("patch-001", false);
  display.apply(objectsRoot);
  assert.equal(isShownBelow(node, rot), false, "an unrelated patch does not reveal it");
});

test("the gate ignores hidden flags above the part view (they are the layer's own rules)", () => {
  const { objectsRoot, wrapper, rot, node } = placedPart({ "appearance-1": "patch-001" });
  const display = new PatchDisplay();
  display.set("patch-001", true);
  display.apply(objectsRoot);
  wrapper.visible = false;
  objectsRoot.visible = false; // e.g. assets hidden while a heavy map loads
  assert.equal(isShownBelow(node, rot), true);
});

test("without a placement mapping the local appearance ID is never revealed by a mission patch", () => {
  const { objectsRoot, rot, node } = placedPart(undefined);
  assert.deepEqual(node.userData.reveal_show_when_applied, ["appearance-1"]);
  const display = new PatchDisplay();
  display.set("patch-001", true);
  display.apply(objectsRoot);
  assert.equal(isShownBelow(node, rot), false);
});

function layerWithEffect(shown: () => boolean) {
  const layer = new SceneryLayer(
    () => {},
    () => {},
    () => undefined,
    shown,
  );
  const internal = layer as any;
  const frames = [{ geometry: { id: 0 }, texture: { id: 0 }, delay: 2 }];
  const mesh = { name: "candle", visible: true, material: { map: null as unknown }, geometry: {} };
  internal.effects.set(`${ASSET}:scenery-animation/candle`, {
    start: 0,
    frames: { frames },
    mesh,
    partId: `${ASSET}:scenery-animation`,
  });
  return { layer, mesh, frames };
}

test("SceneryLayer hides a gated sprite while its part is not shown and draws it once revealed", () => {
  let revealed = false;
  const { layer, mesh, frames } = layerWithEffect(() => revealed);
  layer.update(1000);
  assert.equal(mesh.visible, false);
  assert.equal(mesh.material.map, null, "no frame is bound while hidden");
  revealed = true;
  mesh.visible = true; // place() runs before the gate on every update
  layer.update(1000);
  assert.equal(mesh.visible, true);
  assert.equal(mesh.material.map, frames[0]!.texture);
});

test("effects without a recorded part keep the previous ungated behaviour", () => {
  const layer = new SceneryLayer(
    () => {},
    () => {},
    () => undefined,
    () => false,
  );
  const internal = layer as any;
  const frames = [{ geometry: {}, texture: { id: 1 }, delay: 2 }];
  const mesh = { name: "fx", visible: true, material: { map: null as unknown }, geometry: {} };
  internal.effects.set("legacy/fx", { start: 0, frames: { frames }, mesh });
  layer.update(1000);
  assert.equal(mesh.visible, true);
  assert.equal(mesh.material.map, frames[0]!.texture);
});

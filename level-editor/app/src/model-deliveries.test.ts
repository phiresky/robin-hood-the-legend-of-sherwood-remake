import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { listLossyModels } from "./projection-library.ts";
import { SceneAssetLoader } from "./scene-assets.ts";
import { parseModelDeliveries } from "./model-deliveries.ts";

const hash = (value: string) => createHash("sha256").update(value).digest("hex");
function fixture() {
  const files = new Map<string, File>(), reads: string[] = [];
  const root = (prefix = ""): FileSystemDirectoryHandle => ({
    async getDirectoryHandle(name: string) { return root(prefix + name + "/"); },
    async getFileHandle(name: string) {
      const path = prefix + name; reads.push(path);
      if (!files.has(path)) throw new DOMException(path, "NotFoundError");
      return { getFile: async () => files.get(path)! };
    },
  }) as unknown as FileSystemDirectoryHandle;
  const delivery = { model: "mission-states/cart/model.glb", lossy_model: "mission-states/cart/model.lossy.glb",
    model_sha256: hash("source"), lossy_sha256: hash("delivery") };
  files.set("model-deliveries.json", new File([JSON.stringify({ version: 1, models: [delivery] })], "registry"));
  files.set(delivery.lossy_model, new File(["delivery"], "delivery"));
  return { files, reads, root: root(), delivery };
}

test("state-only delivery loads without source downloads and retains playable motion", async (t) => {
  const f = fixture(), deliveries = await listLossyModels(f.root);
  assert.deepEqual(deliveries.get(f.delivery.model), f.delivery);
  const scene = new THREE.Group(), cart = new THREE.Object3D(); cart.name = "cart"; scene.add(cart);
  const clip = new THREE.AnimationClip("move", 1, [new THREE.VectorKeyframeTrack("cart.position", [0, 1], [0, 0, 0, 10, 0, 0])]);
  t.mock.method(GLTFLoader.prototype, "parseAsync", async (bytes: ArrayBuffer) => {
    assert.equal(new TextDecoder().decode(bytes), "delivery");
    return { scene, animations: [clip] };
  });
  const loader = new SceneAssetLoader(f.root);
  const loaded = await loader.load({ id: "cart-state", role: "objects", model: f.delivery.model,
    model_sha256: f.delivery.model_sha256, resources: [{ path: "mission-states/original.bin", sha256: hash("buffer") }] });
  assert.equal(loaded.animations.length, 1);
  const mixer = new THREE.AnimationMixer(loaded); mixer.clipAction(loaded.animations[0]!).play(); mixer.update(0.5);
  assert.equal(cart.position.x, 5);
  assert.ok(!f.reads.includes(f.delivery.model)); assert.ok(!f.reads.includes("mission-states/original.bin"));
  loader.dispose();
});

test("stale state binding falls back to pinned source; corrupt output fails before decoding", async (t) => {
  const f = fixture();
  const loader = new SceneAssetLoader(f.root, await listLossyModels(f.root));
  f.files.set(f.delivery.model, new File(["new source"], "source"));
  let decodes = 0;
  t.mock.method(GLTFLoader.prototype, "parseAsync", async (bytes: ArrayBuffer) => {
    decodes++; assert.equal(new TextDecoder().decode(bytes), "new source"); return { scene: new THREE.Group() };
  });
  const reference = { id: "cart-state", role: "objects" as const, model: f.delivery.model, model_sha256: hash("new source"), resources: [] };
  await loader.load(reference); assert.equal(decodes, 1);
  f.files.set(f.delivery.lossy_model, new File(["corrupt"], "delivery"));
  await assert.rejects(loader.load({ ...reference, model_sha256: f.delivery.model_sha256 }), /Model delivery changed/);
  assert.equal(decodes, 1); loader.dispose();
});

test("optional registry rejects unsafe, duplicate and unbound mappings", async () => {
  const f = fixture();
  for (const entry of [{ ...f.delivery, model: "../escape.glb" }, { ...f.delivery, lossy_sha256: "no" },
    { ...f.delivery, lossy_model: f.delivery.model }])
    assert.throws(() => parseModelDeliveries({ version: 1, models: [entry] }));
  assert.throws(() => parseModelDeliveries({ version: 1, models: [f.delivery, f.delivery] }));
  f.files.delete("model-deliveries.json"); assert.equal((await listLossyModels(f.root)).size, 0);
});

test("phase playback uses only deliveries with validated material-index preservation", async (t) => {
  const f = fixture();
  f.files.set(f.delivery.model, new File(["source"], "source"));
  const requested: number[] = [], decoded: string[] = [];
  t.mock.method(GLTFLoader.prototype, "parseAsync", async (bytes: ArrayBuffer) => {
    decoded.push(new TextDecoder().decode(bytes));
    return { scene: new THREE.Group(), parser: { associations: new Map(), json: { materials: [{ name: "phase", pbrMetallicRoughness: {baseColorTexture: {index:0}} }] },
      getDependency: async (_kind: string, index: number) => { requested.push(index); return new THREE.MeshBasicMaterial(); } } };
  });
  const reference = { id: "net", role: "objects" as const, model: f.delivery.model, model_sha256: f.delivery.model_sha256, resources: [] };
  const ordinary = new SceneAssetLoader(f.root); await ordinary.load(reference, undefined, [0]); ordinary.dispose();
  assert.deepEqual(decoded, ["source"]);
  f.files.set("model-deliveries.json", new File([JSON.stringify({version:1,models:[{...f.delivery,preserves_material_indices:true}]})], "registry"));
  const exact = new SceneAssetLoader(f.root); await exact.load(reference, undefined, [0]); exact.dispose();
  assert.deepEqual(decoded, ["source", "delivery"]); assert.deepEqual(requested, [0,0]);
});

test("registry extends palette mappings and supersedes a stale unbound entry", async () => {
  const f = fixture();
  const entry = {id:"house",name:"House",source_map:"York",descriptor:"house/asset.json",model:"house/model.glb",lossy_model:"house/lossy.glb"};
  f.files.set("3d-assets/index.json", new File([JSON.stringify({version:1,assets:[entry]})],"index"));
  let models=await listLossyModels(f.root);
  assert.equal(models.get("3d-assets/house/model.glb"),"3d-assets/house/lossy.glb");
  assert.deepEqual(models.get(f.delivery.model),f.delivery);
  const replacement={...f.delivery,model:"3d-assets/house/model.glb"};
  f.files.set("model-deliveries.json",new File([JSON.stringify({version:1,models:[replacement]})],"registry"));
  models=await listLossyModels(f.root);assert.deepEqual(models.get(replacement.model),replacement);
});

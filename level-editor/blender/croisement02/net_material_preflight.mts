/** CPU-only private net export preflight; never rewrites assets. */
import assert from "node:assert/strict";
import { decodeNativeResource } from "../../app/src/native-state-presentation.ts";
import { readFile, writeFile } from "node:fs/promises";
import { resolve, dirname } from "node:path";
import { createHash } from "node:crypto";
import {
  validateStateDelivery,
  type StateDeliveryContract,
} from "../../shared/src/state-delivery.ts";
const [contractPath, libraryPath, reportPath] = process.argv.slice(2);
assert.ok(
  contractPath && libraryPath && reportPath,
  "Usage: node net_material_preflight.mts CONTRACT PRIVATE_LIBRARY REPORT",
);
const sha = (bytes: Uint8Array) => createHash("sha256").update(bytes).digest("hex");
const contract = JSON.parse(await readFile(contractPath, "utf8")) as StateDeliveryContract;
validateStateDelivery(contract);
const root = resolve(libraryPath),
  rows: unknown[] = [];
async function pinned(path: string, hash: string) {
  const file = resolve(root, path);
  assert.ok(file.startsWith(root + "/"));
  const bytes = await readFile(file);
  assert.equal(sha(bytes), hash, `Hash mismatch ${path}`);
  return bytes;
}
for (const family of contract.families) {
  const motion = family.physical.motion;
  if (motion?.kind !== "native-patch-clips") continue;
  const patch = contract.native.patch_states!.find((p) => p.id === motion.patch_id)!;
  if (motion.transparent_initial_frames) {
    for (const frame of motion.transparent_initial_frames) {
      const pixels = await decodeNativeResource(frame, (resource) =>
        pinned(resource.path, resource.sha256),
      );
      for (let offset = 3; offset < pixels.data.length; offset += 4)
        assert.equal(pixels.data[offset], 0, `Nontransparent initial frame ${frame.path}`);
    }
  }
  for (const phaseName of ["transition", "final"] as const) {
    const phase = motion[phaseName];
    if ("kind" in phase) continue;
    assert.ok(
      phase.material_frames?.length,
      `${family.id}/${phaseName}: missing appearance frames`,
    );
    const bytes = await pinned(phase.binding.model, phase.binding.model_sha256);
    assert.equal(bytes.readUInt32LE(0), 0x46546c67);
    assert.equal(bytes.readUInt32LE(4), 2);
    assert.equal(bytes.readUInt32LE(8), bytes.length);
    let doc: any, bin: Buffer | undefined;
    for (let offset = 12; offset < bytes.length;) {
      const length = bytes.readUInt32LE(offset),
        kind = bytes.readUInt32LE(offset + 4),
        chunk = bytes.subarray(offset + 8, offset + 8 + length);
      assert.equal(chunk.length, length);
      if (kind === 0x4e4f534a) doc = JSON.parse(chunk.toString());
      if (kind === 0x004e4942) bin = chunk;
      offset += 8 + length;
    }
    assert.ok(doc && bin, "Missing JSON/BIN");
    const resources = new Map<string, Buffer>();
    for (const r of phase.binding.resources)
      resources.set(resolve(root, r.path), await pinned(r.path, r.sha256));
    const selected = (phase.binding.model_scene === undefined ? doc.scenes[doc.scene ?? 0] : doc.scenes.find((scene: {name?:string}) => scene.name === phase.binding.model_scene));
    assert.ok(selected);
    const nodes: any[] = [];
    const visit = (i: number) => {
      const n = doc.nodes[i];
      assert.ok(n);
      nodes.push(n);
      for (const c of n.children ?? []) visit(c);
    };
    selected.nodes.forEach(visit);
    const clips = (doc.animations ?? []).filter((clip: { name?: string }) => clip.name === phase.clip);
    assert.equal(clips.length, 1, `Missing or ambiguous phase clip ${phase.clip}`);
    const retainedClips = (doc.animations ?? []).filter((candidate: any) =>
      candidate.channels.some((channel: any) => nodes.includes(doc.nodes[channel.target.node])));
    assert.equal(retainedClips.length, 1,
      "Current StateDelivery production constraint: selected scene must retain exactly one clip; use separate phase models");
    const clip = clips[0];
    const channels = clip.channels.filter((channel: any) => nodes.includes(doc.nodes[channel.target.node]));
    assert.ok(channels.length, "Selected phase clip has no channels in the selected scene");
    for (const channel of channels) {
      const sampler = clip.samplers[channel.sampler];
      const accessor = doc.accessors[sampler.input];
      assert.equal(accessor.componentType, 5126, "Animation times must be FLOAT");
      assert.equal(accessor.type, "SCALAR");
      assert.ok(!accessor.sparse, "Net exporter uses dense timing accessors");
      const view = doc.bufferViews[accessor.bufferView];
      assert.equal(view.buffer, 0, "Net timing accessor must use embedded buffer");
      const offset = (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0);
      const stride = view.byteStride ?? 4;
      assert.ok(accessor.count > 0);
      let previous = -1;
      for (let index = 0; index < accessor.count; index++) {
        const scaled = bin.readFloatLE(offset + index * stride) * 25;
        const nearest = Math.round(scaled);
        const tick = Math.fround(Math.abs(scaled - nearest) <= Math.max(1, Math.abs(scaled)) * 2 ** -24 ? nearest : scaled);
        assert.ok(Number.isFinite(tick) && tick > previous && tick >= 0 && tick <= 2 ** 24 - 1, "Invalid clip knot");
        if (index === 0) assert.equal(tick, 0, "Clip must start at zero");
        previous = tick;
      }
      assert.ok(previous >= phase.duration_ticks, "Selected clip track does not cover phase duration");
    }
    const textures = new Map<number, unknown>(),
      targets = new Set<string>();
    let ticks = 0;
    for (const [frameIndex, frame] of phase.material_frames.entries()) {
      assert.equal(frame.duration_ticks, patch[phaseName][frameIndex]!.delay + 1);
      for (const b of frame.materials) {
        const matches = nodes.filter((n) => n.name === b.node && n.mesh !== undefined);
        assert.equal(matches.length, 1, `Mesh ${b.node}`);
        const primitives = doc.meshes[matches[0].mesh].primitives;
        // This private preflight targets the net export shape confirmed by its author:
        // one primitive per named mesh. It is not a restriction on all runtime assets.
        assert.equal(primitives.length, 1, "Net export shape changed: expected single primitive");
        assert.equal(b.slot, 0);
        const primitive = primitives[0];
        assert.ok(
          Number.isInteger(primitive.attributes[`TEXCOORD_${b.tex_coord}`]),
          "Missing UV accessor",
        );
        const material = doc.materials[b.material_index],
          original = doc.materials[primitive.material];
        assert.equal(material.name, b.material_name);
        const info = material.pbrMetallicRoughness.baseColorTexture;
        assert.equal(info.index, b.texture_index);
        assert.equal(
          info.extensions?.KHR_texture_transform?.texCoord ?? info.texCoord ?? 0,
          b.tex_coord,
        );
        assert.equal(material.alphaMode ?? "OPAQUE", b.alpha_mode);
        for (const key of [
          "source_ownership_fill",
          "opacity_semantics",
          "source_ownership_semantics",
          "source_ownership_channel",
          "foliage_physical_opacity",
          "export_complementary_binary_ownership",
        ])
          assert.deepEqual(
            material.extras?.[key],
            original.extras?.[key],
            `Ownership metadata ${key}`,
          );
        assert.deepEqual(
          material.extensions?.KHR_materials_unlit,
          original.extensions?.KHR_materials_unlit,
          "Unlit changed",
        );
        assert.equal(
          material.alphaMode ?? "OPAQUE",
          original.alphaMode ?? "OPAQUE",
          "Alpha mode changed",
        );
        if (material.extras?.foliage_physical_opacity)
          assert.ok(
            Number.isInteger(primitive.attributes.COLOR_0),
            "Missing foliage ownership colors",
          );
        if (!textures.has(b.texture_index)) {
          const texture = doc.textures[b.texture_index];
          assert.ok(texture && Number.isInteger(texture.source));
          const image = doc.images[texture.source];
          let payload: Buffer;
          if (image.uri) {
            const resource = resources.get(resolve(root, dirname(phase.binding.model), image.uri));
            assert.ok(resource, "Unpinned image");
            payload = resource;
          } else {
            const view = doc.bufferViews[image.bufferView];
            assert.equal(view.buffer, 0);
            payload = bin.subarray(view.byteOffset ?? 0, (view.byteOffset ?? 0) + view.byteLength);
            assert.equal(payload.length, view.byteLength);
          }
          assert.equal(
            payload.subarray(0, 8).toString("hex"),
            "89504e470d0a1a0a",
            "Expected PNG atlas",
          );
          textures.set(b.texture_index, {
            texture_index: b.texture_index,
            sha256: sha(payload),
            width: payload.readUInt32BE(16),
            height: payload.readUInt32BE(20),
            png_color_type: payload[25],
            ownership: material.extras ?? {},
          });
        }
        targets.add(`${b.node}:UV${b.tex_coord}`);
      }
      ticks += frame.duration_ticks;
    }
    assert.equal(ticks, phase.duration_ticks);
    rows.push({
      family: family.id,
      phase: phaseName,
      model: phase.binding.model,
      model_sha256: sha(bytes),
      frame_count: phase.material_frames.length,
      duration_ticks: ticks,
      targets: [...targets],
      textures: [...textures.values()],
    });
  }
}
assert.ok(rows.length, "No clip phases");
await writeFile(
  reportPath,
  JSON.stringify(
    {
      status: "PASS",
      production_constraints: ["Exactly one retained clip per selected scene", "Private net exports use one primitive per named mesh and material slot zero"],
      scope: "CPU structure/hash/ownership only; browser appearance review remains required",
      contract_sha256: sha(await readFile(contractPath)),
      phases: rows,
    },
    null,
    2,
  ) + "\n",
);
console.log(`Validated ${rows.length} phases; ${reportPath}`);

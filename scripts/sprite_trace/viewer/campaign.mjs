import profiles from "./fitted.json" with { type: "json" };

// Decode straight to bytes instead of allocating one JS value per character
// in the base64 payload of a large GLB.
export function decodeBytes(data) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(data);
  const raw = atob(data);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < bytes.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

export function spriteProfile(name) {
  return Object.hasOwn(profiles, name) ? profiles[name] : null;
}

// GLTFLoader lowercases custom attribute names. Use this only when uploading
// the sprite mesh. The normal scene keeps its original material and texture.
export function spriteTint(attributes, slot) {
  const { position } = attributes;
  const custom = slot != null;
  if (custom && (!Number.isSafeInteger(slot) || slot < 0))
    throw Error("Invalid spriteTintSlot on GLB material.");
  const key = custom ? "_sprite_tint_" + slot : "_sprite_tint";
  const tint = attributes[key];
  if (custom && !tint) throw Error("Material requests missing " + key);
  if (!tint) return () => 1;
  if (
    tint.itemSize !== 4 ||
    !(tint.array instanceof Uint8Array) ||
    tint.normalized ||
    tint.count !== position.count
  )
    throw Error(
      "Expected one unnormalized _SPRITE_TINT byte vector per vertex.",
    );
  for (let i = 0; i < tint.count; i++)
    if (tint.getComponent(i, 3) !== 255)
      throw Error("_SPRITE_TINT cannot change coverage.");
  return (i, k) => tint.getComponent(i, k) / 128;
}

// The unpacked images use exact RGB keys for transparency and the ground cast.
export function decodeSprite(pixels) {
  for (let i = 0; i < pixels.length; i += 4) {
    if (pixels[i] || !pixels[i + 3]) continue;
    if (pixels[i + 1] === 251 && !pixels[i + 2]) pixels[i + 3] = 0;
    else if (!pixels[i + 1] && pixels[i + 2] === 255) {
      pixels[i + 2] = 0;
      pixels[i + 3] = 95;
    }
  }
  return pixels;
}

export function spriteHeight(extras, measured) {
  if (!extras || !Object.hasOwn(extras, "spriteReferenceHeight"))
    return measured;
  const value = extras.spriteReferenceHeight;
  if (!Number.isFinite(value) || value <= 0)
    throw Error("Invalid sprite reference height.");
  return value;
}

// Register each joint before reducing its translation to float32. A change
// in world position must not change the shading of a repeated sprite pose.
export function writeSpriteMatrix(out, offset, elements, origin) {
  out.set(elements, offset);
  out[offset + 12] = elements[12] - origin.x;
  out[offset + 13] = elements[13] - origin.y;
  out[offset + 14] = elements[14] - origin.z;
}

// At an exact key a constant rotation track can retain its float32 length,
// while a moving track normalizes the same quaternion during interpolation.
// Make a shared pose project identically at the end and start of two clips.
export function setPose(mixer, action, time) {
  action.time = time;
  mixer.update(0);
  mixer.getRoot().traverse((node) => node.quaternion.normalize());
}

// The model can have extra samples for smooth playback. The reference sheets
// and the sprite renderer use the native 25 Hz clock, including frame holds.
export function spriteTimes(frames, samples) {
  const keys = [];
  let tick = 0;
  let next = 0;
  const tolerance = 0.0001;
  for (let k = 0; k <= frames.length; ++k) {
    const t = tick / 25;
    while (samples[next] < t - tolerance) next++;
    if (
      !Number.isFinite(samples[next]) ||
      Math.abs(samples[next] - t) > tolerance ||
      samples[next + 1] <= t + tolerance ||
      (!k && next !== 0) ||
      (k === frames.length && next !== samples.length - 1)
    )
      throw Error("Campaign animation has an inconsistent sprite clock.");
    keys.push(samples[next++]);
    if (k === frames.length) break;
    const wait = frames[k][0];
    if (!Number.isInteger(wait) || wait < 0)
      throw Error("Invalid campaign frame duration.");
    tick += wait + 1;
  }
  if (!frames.length) throw Error("Empty campaign animation.");
  return keys;
}

const extension = "KHR_materials_variants";

// GLTFLoader associates each rendered mesh with a primitive. A mapping may
// cover several colors, and an unmapped primitive keeps its default material.
export function materials(model) {
  const { parser, scene } = model;
  const doc = parser.json;
  const variants = doc.extensions?.[extension]?.variants;
  if (!variants?.length) return null;
  const entries = [];
  const names = variants.map((item, i) => item.name || "Variant " + (i + 1));
  scene.traverse((mesh) => {
    if (!mesh.isMesh) return;
    const ref = parser.associations.get(mesh);
    const prim = doc.meshes[ref?.meshes]?.primitives[ref?.primitives];
    const mappings = prim?.extensions?.[extension]?.mappings;
    if (!mappings?.length) return;
    const indices = new Map();
    for (const { material, variants } of mappings) {
      if (!Number.isInteger(material) || !doc.materials?.[material])
        throw Error("Missing material for a GLB variant.");
      for (const index of variants) {
        if (!Number.isInteger(index) || !names[index] || indices.has(index))
          throw Error("Invalid or duplicate GLB variant mapping.");
        indices.set(index, material);
      }
    }
    entries.push({
      mesh,
      base: mesh.material,
      original: prim.material,
      indices,
    });
  });
  if (!entries.length) return null;
  const initial = names.findIndex((_, i) =>
    entries.every(
      ({ indices, original }) => !indices.has(i) || indices.get(i) === original,
    ),
  );
  const used = new Set(entries.map(({ base }) => base));
  async function prepare(index) {
    const next = await Promise.all(
      entries.map(({ indices, original, base }) => {
        const id = indices.get(index);
        return id === undefined || id === original
          ? base
          : parser.getDependency("material", id);
      }),
    );
    // No mutation until the caller confirms that this file and selection
    // are still active. Loading a texture can finish after a later selection.
    return () => {
      entries.forEach(({ mesh, base }, i) => {
        mesh.material = next[i];
        if (mesh.material !== base) parser.assignFinalMaterial(mesh);
        used.add(mesh.material);
      });
    };
  }
  return { names, initial, prepare, used };
}

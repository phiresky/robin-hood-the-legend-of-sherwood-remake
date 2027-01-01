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

export function spriteProfile(name, extras) {
  const profile = Object.hasOwn(profiles, name) ? profiles[name] : null;
  const view = extras?.spriteView;
  if (!profile || view === undefined) return profile;
  const { camera, light } = view ?? {};
  if (
    !Array.isArray(camera) ||
    camera.length !== 6 ||
    !Array.isArray(light) ||
    light.length !== 4 ||
    Object.keys(view).length !== 2 ||
    ![...camera, ...light].every(Number.isFinite)
  )
    throw Error("Invalid spriteView.");
  const [pitch, x, y, rotated, bias, coverage] = camera;
  const [azimuth, elevation, fill, edge] = light;
  if (
    pitch < 25 ||
    pitch > 42 ||
    Math.abs(x) > 1 ||
    Math.abs(y) > 1 ||
    ![0, 1].includes(rotated) ||
    ![-1, 0, 1].includes(bias) ||
    ![1, 2, 3].includes(coverage) ||
    Math.abs(azimuth) > 180 ||
    elevation < 0 ||
    elevation > 90 ||
    fill < -0.25 ||
    fill > 0.5 ||
    Math.abs(edge) > 1
  )
    throw Error("Out-of-range spriteView.");
  return { ...profile, camera, light };
}

// Offset only the vertices uploaded to the sprite rasterizer.
export function spriteOutset(material) {
  const d = material.spriteOutset;
  if (d === undefined) return 0;
  if (!Number.isFinite(d) || d < 0 || d > 0.01)
    throw Error("Invalid spriteOutset on GLB material.");
  return d;
}

// Each skinned primitive has its own block of matrices. Collect all
// copies of the bow joints, including the ones used by the stave.
export function bowProjector(parser, bindings) {
  const doc = parser.json,
    data = doc.asset.extras?.spriteBow;
  if (data === undefined) return null;
  if (
    !data ||
    !Number.isFinite(data.bend) ||
    data.bend < 0 ||
    data.bend > 1 ||
    !Array.isArray(data.strings) ||
    data.strings.length !== 2
  )
    throw Error("Invalid spriteBow definition.");
  function slots(index, skinned) {
    if (!Number.isInteger(index) || !doc.nodes[index])
      throw Error("Invalid spriteBow node.");
    const result = [];
    bindings.forEach(({ mesh, joint }, i) => {
      if (!!joint !== skinned) return;
      if (parser.associations.get(joint || mesh)?.nodes === index)
        result.push(i * 16);
    });
    if (!result.length) throw Error("Missing spriteBow binding.");
    return result;
  }
  const grip = slots(data.grip, true)[0];
  const children = doc.nodes[data.grip].children || [];
  if (
    !children.length ||
    new Set([...children, data.grip]).size !== children.length + 1
  )
    throw Error("Invalid spriteBow limbs.");
  const limbs = children.flatMap((id) => slots(id, true));
  const strings = data.strings.map((cord) => {
    if (
      !cord ||
      !Array.isArray(cord.pin) ||
      cord.pin.length !== 3 ||
      !cord.pin.every(Number.isFinite) ||
      !Number.isFinite(cord.length) ||
      cord.length <= 0
    )
      throw Error("Invalid spriteBow string attachment.");
    return { ...cord, offsets: slots(cord.node, false) };
  });
  if (strings[0].node === strings[1].node)
    throw Error("Duplicate spriteBow cord.");
  return function project(out) {
    for (const index of limbs) {
      for (let k = 0; k < 16; k++) {
        const base = out[grip + k];
        out[index + k] = base + (out[index + k] - base) * data.bend;
      }
    }
    for (const { offsets, pin, length } of strings) {
      for (const index of offsets) {
        for (let k = 0; k < 3; k++) {
          const v = grip + k;
          const fixed =
            out[v + 12] +
            out[v] * pin[0] +
            out[v + 4] * pin[1] +
            out[v + 8] * pin[2];
          const delta = (fixed - out[index + 12 + k]) * (1 - data.bend);
          // A string runs along local Y. Preserve the end on the arrow.
          out[index + 12 + k] += delta;
          out[index + 4 + k] -= delta / length;
        }
      }
    }
  };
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

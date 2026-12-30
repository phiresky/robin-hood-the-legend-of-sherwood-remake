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

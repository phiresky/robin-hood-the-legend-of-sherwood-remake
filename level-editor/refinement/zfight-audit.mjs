// Z-fighting audit: coplanar or near-coplanar overlapping faces that are visible from outside and textured differently.
//
//   node zfight-audit.mjs --map york --out <dir> [--replace <asset>=<glb>[,...]] [--replace-dir <dir>] [--assets a,b] [--res 1]
//                         [--tol 0.5] [--yaws 0,45,...] [--els 20,35,60] [--model lossy] [--library <dir>]
//
// The assembled map (every placed library model, meshopt decoded, instancing expanded, alpha cutouts respected) is rasterised in double precision
// from a ring of orthographic cameras. Pass 1 keeps the nearest face per sample; pass 2 finds every other face that is drawn from that side, is
// parallel to it (within 2 degrees) and lies within --tol units of it, measured perpendicular to the surface. Because both faces are rasterised
// against the whole scene, a hit is by construction visible from outside, and because the test uses exact plane distances it does not depend on a
// depth buffer or driver. A sample counts as "different" when the two textures differ by more than 16/255 there.
//
// Classes, by perpendicular separation (24-bit depth over a whole map resolves about 0.0004 units; float32 vertices at map coordinates 0.0002-0.0005):
//   fights  sep <= 0.02   likely depth ties, confirm by moving the camera
//   near    sep <= tol    stable in the orthographic view, but can fight in the perspective view close up (near plane 0.1)
// Pairs are ranked by the visible, differently textured fighting area (square units): the largest single view, corrected for foreshortening.
// Output: <out>/zfight-<map>.json and .md. Exit status is 0 also with hits; use --max-area N to fail above N square units of fighting overlap.
import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const { decodeGlb } = await import(
  pathToFileURL(path.join(ROOT, "pipeline/src/meshopt-glb.ts")).href
);
const sharp = createRequire(path.join(ROOT, "pipeline/package.json"))("sharp");
const arg = {};
for (let i = 2; i < process.argv.length; i += 2) {
  if (process.argv[i + 1] === undefined || !process.argv[i].startsWith("--"))
    throw Error("argument " + process.argv[i]);
  arg[process.argv[i].slice(2)] = process.argv[i + 1];
}
const LIB = path.resolve(arg.library ?? path.join(ROOT, "library"));
const MAP = arg.map,
  OUT = arg.out,
  RES = Number(arg.res ?? 1),
  TOL = Number(arg.tol ?? 0.5),
  FIGHT = 0.02,
  DIFF = 16,
  PARALLEL = Math.cos((2 * Math.PI) / 180);
if (!MAP || !OUT) throw Error("--map and --out are required");
if (
  arg["max-area"] !== undefined &&
  !(Number.isFinite(Number(arg["max-area"])) && Number(arg["max-area"]) >= 0)
)
  throw Error("Invalid --max-area");
const nums = (s) => s.split(",").map(Number),
  YAWS = nums(arg.yaws ?? "0,45,90,135,180,225,270,315"),
  ELS = nums(arg.els ?? "20,35,60");
const VIEWS = ELS.flatMap((e) => YAWS.map((y) => [y, e]));
if (!arg.els) VIEWS.push([0, 89]);
if (
  !(RES > 0 && Number.isFinite(RES)) ||
  !(TOL >= FIGHT && Number.isFinite(TOL)) ||
  !VIEWS.flat().every(Number.isFinite)
)
  throw Error("Invalid resolution, tolerance or viewpoint");
const ONLY = arg.assets?.split(","),
  replace = new Map(
    (arg.replace ?? "")
      .split(",")
      .filter(Boolean)
      .map((s) => s.split("=")),
  );
if (arg["replace-dir"])
  for (const f of await fs.readdir(arg["replace-dir"]))
    if (f.endsWith(".glb")) replace.set(f.slice(0, -4), path.join(arg["replace-dir"], f));

// ---------------------------------------------------------------- glTF
const TYPES = {
    5120: Int8Array,
    5121: Uint8Array,
    5122: Int16Array,
    5123: Uint16Array,
    5125: Uint32Array,
    5126: Float32Array,
  },
  SIZE = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
const NORM = { 5120: 127, 5121: 255, 5122: 32767, 5123: 65535 };
async function readGlb(file, base) {
  const bytes = Buffer.from(await decodeGlb(new Uint8Array(await fs.readFile(file)))),
    n = bytes.readUInt32LE(12),
    doc = JSON.parse(bytes.toString("utf8", 20, 20 + n));
  const bin = 20 + n < bytes.length ? bytes.subarray(28 + n) : Buffer.alloc(0);
  const buffers = await Promise.all(
    (doc.buffers ?? []).map((b) =>
      b.uri ? fs.readFile(path.resolve(base, decodeURIComponent(b.uri))) : bin,
    ),
  );
  const accessor = (i) => {
    const a = doc.accessors[i],
      T = TYPES[a.componentType],
      c = SIZE[a.type],
      out = new Float64Array(a.count * c);
    if (a.sparse) throw Error("sparse accessor in " + file);
    if (a.bufferView === undefined) return out;
    const v = doc.bufferViews[a.bufferView],
      b = buffers[v.buffer],
      w = T.BYTES_PER_ELEMENT,
      stride = v.byteStride ?? w * c,
      start = (v.byteOffset ?? 0) + (a.byteOffset ?? 0),
      get = {
        5120: "readInt8",
        5121: "readUInt8",
        5122: "readInt16LE",
        5123: "readUInt16LE",
        5125: "readUInt32LE",
        5126: "readFloatLE",
      }[a.componentType];
    const s = a.normalized ? 1 / NORM[a.componentType] : 1;
    for (let k = 0; k < a.count; k++)
      for (let j = 0; j < c; j++) out[k * c + j] = b[get](start + k * stride + j * w) * s;
    return out;
  };
  const image = async (i) => {
    const im = doc.images[i],
      v = im.bufferView === undefined ? null : doc.bufferViews[im.bufferView],
      raw = v
        ? buffers[v.buffer].subarray(v.byteOffset ?? 0, (v.byteOffset ?? 0) + v.byteLength)
        : await fs.readFile(path.resolve(base, decodeURIComponent(im.uri)));
    const { data, info } = await sharp(raw, { limitInputPixels: false })
      .ensureAlpha()
      .raw()
      .toBuffer({ resolveWithObject: true });
    return { data, w: info.width, h: info.height };
  };
  return { doc, accessor, image };
}
const mul = (a, b) => {
  const o = new Float64Array(16);
  for (let r = 0; r < 4; r++)
    for (let c = 0; c < 4; c++)
      for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return o;
};
const compose = (t, [x, y, z, w], s) =>
  Float64Array.from([
    (1 - 2 * (y * y + z * z)) * s[0],
    2 * (x * y + z * w) * s[0],
    2 * (x * z - y * w) * s[0],
    0,
    2 * (x * y - z * w) * s[1],
    (1 - 2 * (x * x + z * z)) * s[1],
    2 * (y * z + x * w) * s[1],
    0,
    2 * (x * z + y * w) * s[2],
    2 * (y * z - x * w) * s[2],
    (1 - 2 * (x * x + y * y)) * s[2],
    0,
    t[0],
    t[1],
    t[2],
    1,
  ]);
const local = (n) =>
  n.matrix
    ? Float64Array.from(n.matrix)
    : compose(n.translation ?? [0, 0, 0], n.rotation ?? [0, 0, 0, 1], n.scale ?? [1, 1, 1]);

// ---------------------------------------------------------------- scene -> triangle soup
const scene = JSON.parse(
    await fs.readFile(path.join(LIB, "scenes", MAP + ".rhlos-map.json"), "utf8"),
  ),
  sources = new Map([...scene.assetSources, ...scene.sceneAssets].map((a) => [a.id, a]));
for (const id of [...(ONLY || []), ...replace.keys()])
  if (!sources.has(id)) throw Error("Unknown asset " + id);
const E = (scene.camera.elevation_deg * Math.PI) / 180,
  surfaces = [],
  textures = [],
  P = [],
  UV = [],
  SURF = [];
const HIDDEN = [/\/ revealed/, /--applied-/, /--initial-applied/]; // state variants the editor hides in its default state
async function add(id, offset, ground) {
  const src = sources.get(id);
  if (!src?.model) throw Error("Missing scene model for " + id);
  const live = path.join(LIB, src.model),
    dir = path.dirname(live),
    file = replace.get(id) ?? (arg.model ? path.join(dir, arg.model + ".glb") : live);
  let g;
  try {
    g = await readGlb(file, dir);
  } catch (e) {
    if (!replace.has(id) && arg.model && e.code === "ENOENT" && e.path === file)
      g = await readGlb(live, dir);
    else throw e;
  }
  const { doc, accessor, image } = g,
    want =
      src.model_scene ??
      JSON.parse(await fs.readFile(path.join(LIB, src.descriptor), "utf8")).model_scene;
  if (want !== undefined && doc.scenes.filter((s) => s.name === want).length !== 1)
    throw Error(id + ": expected exactly one scene named " + want);
  const roots =
    want === undefined ? doc.scenes[doc.scene ?? 0] : doc.scenes.find((s) => s.name === want);
  if (!roots) throw Error(`${id}: no scene ${want}`);
  const tex = new Map(),
    texture = async (ref) => {
      if (!ref) return -1;
      const t = doc.textures[ref.index],
        x = t.extensions ?? {},
        i = x.EXT_texture_avif?.source ?? x.EXT_texture_webp?.source ?? t.source;
      if (!tex.has(i)) {
        textures.push(await image(i));
        tex.set(i, textures.length - 1);
      }
      return tex.get(i);
    };
  const visit = async (i, parent, trail) => {
    const node = doc.nodes[i],
      M = mul(parent, local(node)),
      name = trail + (trail ? " > " : "") + (node.name ?? i);
    if (HIDDEN.some((h) => h.test(name))) return;
    if (node.mesh !== undefined) {
      const inst = node.extensions?.EXT_mesh_gpu_instancing?.attributes;
      let mats = [M];
      if (inst) {
        const t = inst.TRANSLATION !== undefined && accessor(inst.TRANSLATION),
          r = inst.ROTATION !== undefined && accessor(inst.ROTATION),
          s = inst.SCALE !== undefined && accessor(inst.SCALE),
          c = (t || r || s).length / (t ? 3 : r ? 4 : 3);
        mats = Array.from({ length: c }, (_, k) =>
          mul(
            M,
            compose(
              t ? t.subarray(k * 3, k * 3 + 3) : [0, 0, 0],
              r ? r.subarray(k * 4, k * 4 + 4) : [0, 0, 0, 1],
              s ? s.subarray(k * 3, k * 3 + 3) : [1, 1, 1],
            ),
          ),
        );
      }
      let pi = 0;
      for (const p of doc.meshes[node.mesh].primitives) {
        pi++;
        if ((p.mode ?? 4) !== 4) continue;
        const mat = doc.materials?.[p.material] ?? {},
          pbr = mat.pbrMetallicRoughness ?? {},
          ref =
            !mat.extensions?.KHR_materials_unlit && mat.emissiveTexture
              ? mat.emissiveTexture
              : pbr.baseColorTexture,
          ti = await texture(ref);
        const pos = accessor(p.attributes.POSITION),
          uv = ref ? accessor(p.attributes["TEXCOORD_" + (ref.texCoord ?? 0)]) : null,
          idx = p.indices === undefined ? null : accessor(p.indices),
          n = idx ? idx.length : pos.length / 3,
          mode = mat.alphaMode ?? "OPAQUE";
        const si = surfaces.length;
        surfaces.push({
          asset: id,
          node: node.name ?? String(i),
          prim: pi - 1,
          material: mat.name ?? "",
          double: !!mat.doubleSided,
          tex: ti,
          cutoff: mode === "MASK" ? (mat.alphaCutoff ?? 0.5) * 255 : mode === "BLEND" ? 1 : 0,
          factor: pbr.baseColorFactor ?? [1, 1, 1, 1],
          instanced: !!inst,
          ground: ground || /(^|-)terrain/.test(id),
        });
        for (const m of mats) {
          const flip =
            m[0] * (m[5] * m[10] - m[6] * m[9]) -
              m[4] * (m[1] * m[10] - m[2] * m[9]) +
              m[8] * (m[1] * m[6] - m[2] * m[5]) <
            0;
          for (let k = 0; k + 2 < n; k += 3) {
            for (const c of flip ? [0, 2, 1] : [0, 1, 2]) {
              const v = idx ? idx[k + c] : k + c,
                x = pos[v * 3],
                y = pos[v * 3 + 1],
                z = pos[v * 3 + 2];
              let wx = m[0] * x + m[4] * y + m[8] * z + m[12],
                wy = m[1] * x + m[5] * y + m[9] * z + m[13],
                wz = m[2] * x + m[6] * y + m[10] * z + m[14];
              if (ground) [wy, wz] = [wz, -wy]; // the ground model is stored Z-up
              P.push(wx + offset[0], wy + offset[1], wz + offset[2]);
              UV.push(uv ? uv[v * 2] : 0, uv ? uv[v * 2 + 1] : 0);
            }
            SURF.push(si);
          }
        }
      }
    }
    for (const c of node.children ?? []) await visit(c, M, name);
  };
  for (const r of roots.nodes) await visit(r, compose([0, 0, 0], [0, 0, 0, 1], [1, 1, 1]), "");
}
for (const a of scene.sceneAssets) await add(a.id, [0, 0, 0], a.role === "ground");
for (const pl of scene.placements) {
  const t = pl.transform;
  if (t.rot_deg) throw Error("rotated placement " + pl.id);
  for (const a of pl.assets)
    if (!ONLY || ONLY.includes(a))
      await add(a, [t.dx, t.dz / Math.cos(E), t.dy / Math.sin(E)], false);
}
if (!SURF.length) throw Error("No triangles loaded");
const N = SURF.length,
  pos = Float64Array.from(P),
  uvs = Float64Array.from(UV),
  surf = Int32Array.from(SURF);
P.length = UV.length = SURF.length = 0;
const nx = new Float64Array(N),
  ny = new Float64Array(N),
  nz = new Float64Array(N);
for (let i = 0; i < N; i++) {
  const o = i * 9,
    ax = pos[o + 3] - pos[o],
    ay = pos[o + 4] - pos[o + 1],
    az = pos[o + 5] - pos[o + 2],
    bx = pos[o + 6] - pos[o],
    by = pos[o + 7] - pos[o + 1],
    bz = pos[o + 8] - pos[o + 2],
    x = ay * bz - az * by,
    y = az * bx - ax * bz,
    z = ax * by - ay * bx,
    l = Math.hypot(x, y, z) || 1;
  nx[i] = x / l;
  ny[i] = y / l;
  nz[i] = z / l;
}
const sample = (s, t, a, b, c, out) => {
  if (s.tex < 0) {
    for (let j = 0; j < 4; j++) out[j] = s.factor[j] * 255;
    return;
  }
  const im = textures[s.tex],
    o = t * 6;
  let u = a * uvs[o] + b * uvs[o + 2] + c * uvs[o + 4],
    v = a * uvs[o + 1] + b * uvs[o + 3] + c * uvs[o + 5];
  u -= Math.floor(u) * (u < 0 || u > 1);
  v -= Math.floor(v) * (v < 0 || v > 1);
  const k =
    (Math.min(im.h - 1, Math.floor(v * im.h)) * im.w + Math.min(im.w - 1, Math.floor(u * im.w))) *
    4;
  for (let j = 0; j < 4; j++) out[j] = im.data[k + j] * s.factor[j];
};
console.error(MAP, N, "triangles", surfaces.length, "surfaces");

// ---------------------------------------------------------------- views
const BINS = [0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.2, 0.5],
  binOf = (v) => {
    let i = 0;
    while (i < BINS.length && v > BINS[i]) i++;
    return i;
  };
const pairs = new Map(),
  c1 = [0, 0, 0, 0],
  c2 = [0, 0, 0, 0];
for (const [yaw, el] of VIEWS) {
  const a = (yaw * Math.PI) / 180,
    e = (el * Math.PI) / 180,
    B = [Math.cos(e) * Math.sin(a), Math.sin(e), Math.cos(e) * Math.cos(a)],
    RT = [Math.cos(a), 0, -Math.sin(a)],
    U = [B[1] * RT[2] - B[2] * RT[1], B[2] * RT[0] - B[0] * RT[2], B[0] * RT[1] - B[1] * RT[0]];
  const X = new Float64Array(N * 3),
    Y = new Float64Array(N * 3),
    Z = new Float64Array(N * 3);
  let x0 = 1e9,
    x1 = -1e9,
    y0 = 1e9,
    y1 = -1e9;
  for (let i = 0; i < N * 3; i++) {
    const x = pos[i * 3],
      y = pos[i * 3 + 1],
      z = pos[i * 3 + 2];
    X[i] = (x * RT[0] + y * RT[1] + z * RT[2]) * RES;
    Y[i] = -(x * U[0] + y * U[1] + z * U[2]) * RES;
    Z[i] = x * B[0] + y * B[1] + z * B[2];
    if (X[i] < x0) x0 = X[i];
    if (X[i] > x1) x1 = X[i];
    if (Y[i] < y0) y0 = Y[i];
    if (Y[i] > y1) y1 = Y[i];
  }
  x0 = Math.floor(x0);
  y0 = Math.floor(y0);
  const W = Math.ceil(x1) - x0,
    H = Math.ceil(y1) - y0,
    zb = new Float64Array(W * H).fill(-Infinity),
    tb = new Int32Array(W * H).fill(-1),
    bary = new Float32Array(W * H * 2);
  const scan = (visit, inset) => {
    for (let t = 0; t < N; t++) {
      const f = nx[t] * B[0] + ny[t] * B[1] + nz[t] * B[2],
        s = surfaces[surf[t]];
      if (Math.abs(f) < 0.02 || (f < 0 && !s.double)) continue;
      const i = t * 3,
        ax = X[i] - x0,
        ay = Y[i] - y0,
        bx = X[i + 1] - x0,
        by = Y[i + 1] - y0,
        cx = X[i + 2] - x0,
        cy = Y[i + 2] - y0,
        d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
      if (Math.abs(d) < 1e-12) continue;
      const lx = Math.max(0, Math.ceil(Math.min(ax, bx, cx) - 0.5)),
        hx = Math.min(W - 1, Math.floor(Math.max(ax, bx, cx) - 0.5)),
        ly = Math.max(0, Math.ceil(Math.min(ay, by, cy) - 0.5)),
        hy = Math.min(H - 1, Math.floor(Math.max(ay, by, cy) - 0.5));
      for (let y = ly; y <= hy; y++)
        for (let x = lx; x <= hx; x++) {
          const w0 = ((by - cy) * (x + 0.5 - cx) + (cx - bx) * (y + 0.5 - cy)) / d,
            w1 = ((cy - ay) * (x + 0.5 - cx) + (ax - cx) * (y + 0.5 - cy)) / d,
            w2 = 1 - w0 - w1;
          if (w0 < inset || w1 < inset || w2 < inset) continue;
          visit(
            t,
            s,
            y * W + x,
            w0,
            w1,
            w2,
            w0 * Z[i] + w1 * Z[i + 1] + w2 * Z[i + 2],
            Math.abs(f),
          );
        }
    }
  };
  scan((t, s, k, w0, w1, w2, z) => {
    if (z <= zb[k]) return;
    if (s.cutoff) {
      sample(s, t, w0, w1, w2, c1);
      if (c1[3] < s.cutoff) return;
    }
    zb[k] = z;
    tb[k] = t;
    bary[k * 2] = w0;
    bary[k * 2 + 1] = w1;
  }, 0);
  const seen = new Map();
  scan((t, s, k, w0, w1, w2, z, f) => {
    const o = tb[k];
    if (o < 0 || o === t) return;
    const sep = (zb[k] - z) * f;
    if (sep > TOL) return;
    const dot = nx[t] * nx[o] + ny[t] * ny[o] + nz[t] * nz[o];
    if (Math.abs(dot) < PARALLEL) return;
    sample(s, t, w0, w1, w2, c2);
    if (s.cutoff && c2[3] < s.cutoff) return;
    const so = surfaces[surf[o]];
    sample(so, o, bary[k * 2], bary[k * 2 + 1], 1 - bary[k * 2] - bary[k * 2 + 1], c1);
    const diff = Math.max(
      Math.abs(c1[0] - c2[0]),
      Math.abs(c1[1] - c2[1]),
      Math.abs(c1[2] - c2[2]),
    );
    const key =
      surf[t] < surf[o] ? surf[t] * surfaces.length + surf[o] : surf[o] * surfaces.length + surf[t];
    let r = seen.get(key);
    if (!r)
      seen.set(
        key,
        (r = {
          fight: 0,
          fightDiff: 0,
          near: 0,
          nearDiff: 0,
          sum: 0,
          minSep: 1e9,
          x: 0,
          y: 0,
          z: 0,
          n: 0,
          bins: new Float64Array(BINS.length + 1),
        }),
      );
    const area = 1 / (f * RES * RES);
    if (sep <= FIGHT) {
      r.fight += area;
      if (diff > DIFF) r.fightDiff += area;
    } else {
      r.near += area;
      if (diff > DIFF) r.nearDiff += area;
    }
    if (diff > DIFF) r.bins[binOf(sep)] += area;
    r.sum += diff;
    r.n++;
    if (sep < r.minSep) r.minSep = sep;
    const i = t * 9;
    r.x += w0 * pos[i] + w1 * pos[i + 3] + w2 * pos[i + 6];
    r.y += w0 * pos[i + 1] + w1 * pos[i + 4] + w2 * pos[i + 7];
    r.z += w0 * pos[i + 2] + w1 * pos[i + 5] + w2 * pos[i + 8];
  }, 1e-6);
  for (const [key, r] of seen) {
    let p = pairs.get(key);
    if (!p)
      pairs.set(
        key,
        (p = {
          a: Math.floor(key / surfaces.length),
          b: key % surfaces.length,
          fights: 0,
          fightsAll: 0,
          near: 0,
          minSep: 1e9,
          diff: 0,
          n: 0,
          views: 0,
          best: -1,
          bins: new Float64Array(BINS.length + 1),
        }),
      );
    p.fightsAll = Math.max(p.fightsAll, r.fight);
    p.near = Math.max(p.near, r.nearDiff);
    p.minSep = Math.min(p.minSep, r.minSep);
    r.bins.forEach((v, i) => {
      if (v > p.bins[i]) p.bins[i] = v;
    });
    p.diff += r.sum;
    p.n += r.n;
    if (r.fightDiff > 0) p.views++;
    const score = r.fightDiff * 1e6 + r.nearDiff;
    if (score > p.best) {
      p.best = score;
      p.view = [yaw, el];
      p.at = [r.x / r.n, r.y / r.n, r.z / r.n];
    }
    p.fights = Math.max(p.fights, r.fightDiff);
  }
  console.error(MAP, "view", yaw, el, W + "x" + H, seen.size, "pairs");
}
const label = (i) => {
    const s = surfaces[i];
    return {
      asset: s.asset,
      node: s.node,
      prim: s.prim,
      material: s.material,
      instanced: s.instanced,
      ground: s.ground,
    };
  },
  r2 = (v) => Math.round(v * 100) / 100;
const rows = [...pairs.values()]
  .map((p) => ({
    a: label(p.a),
    b: label(p.b),
    same_asset: surfaces[p.a].asset === surfaces[p.b].asset,
    fights_area: r2(p.fights),
    fights_area_any_colour: r2(p.fightsAll),
    near_area: r2(p.near),
    separation_bins: [...p.bins].map((v) => Math.round(v * 10) / 10),
    min_separation: Number(p.minSep.toExponential(2)),
    mean_difference: r2(p.diff / p.n),
    views: p.views,
    worst_view: p.view,
    at: p.at.map(r2),
  }))
  .sort((a, b) => b.fights_area - a.fights_area || b.near_area - a.near_area);
await fs.mkdir(OUT, { recursive: true });
const total = r2(rows.reduce((s, r) => s + r.fights_area, 0));
const perAsset = new Map();
for (const r of rows)
  for (const id of new Set([r.a.asset, r.b.asset])) {
    const v = perAsset.get(id) ?? { fights: 0, near: 0 };
    v.fights += r.fights_area;
    v.near += r.near_area;
    perAsset.set(id, v);
  }
await fs.writeFile(
  path.join(OUT, `zfight-${MAP}.json`),
  JSON.stringify(
    {
      map: MAP,
      replaced: [...replace.keys()],
      views: VIEWS,
      tolerance: TOL,
      fight_separation: FIGHT,
      separation_bin_limits: BINS,
      total_fights_area: total,
      assets: [...perAsset]
        .map(([id, v]) => ({ id, fights_area: r2(v.fights), near_area: r2(v.near) }))
        .sort((a, b) => b.fights_area - a.fights_area || b.near_area - a.near_area),
      pairs: rows,
    },
    null,
    1,
  ) + "\n",
);
const short = (s) => `${s.asset.replace(MAP + "-", "")} / ${s.node} #${s.prim}`;
await fs.writeFile(
  path.join(OUT, `zfight-${MAP}.md`),
  `# ${MAP}: ${rows.filter((r) => r.fights_area >= 1).length} fighting pairs, ${total} square units\n\n| fights | near | min sep | diff | worst view | A | B |\n|---|---|---|---|---|---|---|\n` +
    rows
      .filter((r) => r.fights_area >= 1 || r.near_area >= 25)
      .map(
        (r) =>
          `| ${r.fights_area} | ${r.near_area} | ${r.min_separation} | ${r.mean_difference} | ${r.worst_view} | ${short(r.a)} | ${short(r.b)} |`,
      )
      .join("\n") +
    "\n",
);
console.log(MAP, "fighting pairs", rows.filter((r) => r.fights_area >= 1).length, "area", total);
if (arg["max-area"] !== undefined && total > Number(arg["max-area"])) process.exitCode = 1;

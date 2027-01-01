import * as T from "three";
import {
  bowProjector,
  decodeBytes,
  spriteHeight,
  spriteOutset,
  spriteProfile,
  spriteTint,
  writeSpriteMatrix,
} from "./campaign.mjs";

// Embed the module so dropping the HTML into a browser works under file://.
const spriteModule = new WebAssembly.Module(decodeBytes(SPRITE_WASM));
const side = 256;
const point = new T.Vector3(),
  uv = new T.Vector2();
const transform = new T.Matrix4(),
  bone = new T.Matrix4();

function uploadTexture(wasm, map) {
  const img = map.image;
  const canvas = document.createElement("canvas");
  const w = (canvas.width = img.width),
    h = (canvas.height = img.height);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0);
  const bytes = ctx.getImageData(0, 0, w, h).data;
  const ptr = wasm.texture(w, h);
  new Uint8Array(wasm.memory.buffer, ptr, bytes.length).set(bytes);
}

function uploadProfile(wasm, profile) {
  wasm.camera(...profile.camera);
  wasm.lighting(
    ...profile.light,
    +!!profile.gain,
    ...(profile.gain ?? [1, 1, 1]),
  );
  wasm.shadow(...profile.shadow);
  if (profile.table) {
    const table = decodeBytes(profile.table);
    if (table.length !== 768) throw Error("Invalid sprite lighting table.");
    const ptr = wasm.color_table();
    new Uint8Array(wasm.memory.buffer, ptr, table.length).set(table);
  }
  if (profile.rim) {
    const weights = profile.rim.flat();
    if (weights.length !== 18) throw Error("Invalid sprite edge correction.");
    const ptr = wasm.contour();
    new Float32Array(wasm.memory.buffer, ptr, weights.length).set(weights);
  }
}

// Each vertex carries position, normal, UV, tint, texture index, four
// joint indices and four weights. Rigid props have a single unit weight.
export function makeSprite(model, campaign, bounds, name) {
  // Paired motions need two sets of geometry, textures and lighting state.
  const { exports: wasm } = new WebAssembly.Instance(spriteModule);
  const root = model.scene;
  const fit = campaign
    ? spriteProfile(name, model.parser.json.asset.extras)
    : null;
  root.updateMatrixWorld(true);
  const meshes = [],
    maps = new Map(),
    bindings = [],
    markers = new Map();
  let count = 0,
    indices = 0;
  root.traverseVisible((mesh) => {
    if (campaign) {
      for (const key of ["spriteOrigin", "spriteFloor", "spriteLedge"]) {
        if (mesh.userData[key] !== true) continue;
        if (markers.has(key) || mesh.isMesh)
          throw Error("Expected a single empty " + key + " marker.");
        markers.set(key, mesh);
      }
    }
    if (!mesh.isMesh) return;
    const geo = mesh.geometry;
    if (!geo.attributes.normal) geo.computeVertexNormals();
    const map = mesh.material.map;
    if (map && !maps.has(map)) maps.set(map, maps.size + 1);
    meshes.push({ mesh, base: bindings.length });
    if (mesh.isSkinnedMesh) {
      mesh.skeleton.bones.forEach((joint, i) =>
        bindings.push({ mesh, joint, i }),
      );
    } else bindings.push({ mesh });
    count += geo.attributes.position.count;
    indices += geo.index?.count ?? geo.attributes.position.count;
  });
  if (!count || indices % 3)
    throw Error("Expected a triangle mesh in this GLB.");
  const projectBow = bowProjector(model.parser, bindings);
  wasm.init(count, indices / 3, bindings.length);
  if (fit) uploadProfile(wasm, fit);
  for (const map of maps.keys()) uploadTexture(wasm, map);
  wasm.mipmaps();
  const vertices = new Float32Array(
    wasm.memory.buffer,
    wasm.vertices(),
    count * 20,
  );
  const faces = new Uint32Array(wasm.memory.buffer, wasm.triangles(), indices);
  // Changing a uniform while crouched must keep the original standing scale.
  const measure = bounds.isEmpty();
  const body =
    meshes.find(({ mesh }) => mesh.isSkinnedMesh)?.mesh ?? meshes[0].mesh;
  let start = 0,
    offset = 0;
  for (const { mesh, base } of meshes) {
    const { attributes: a, index } = mesh.geometry;
    const { map, color } = mesh.material;
    const tintColor = color.toArray();
    const gain = spriteTint(a, mesh.material.userData.spriteTintSlot);
    const outset = spriteOutset(mesh.material.userData);
    const coords = a[map?.channel ? "uv" + map.channel : "uv"];
    map?.updateMatrix();
    for (let i = 0; i < a.position.count; i++) {
      const n = (start + i) * 20;
      point.fromBufferAttribute(a.position, i).toArray(vertices, n);
      point.fromBufferAttribute(a.normal, i).toArray(vertices, n + 3);
      if (outset) {
        vertices[n] += point.x * outset;
        vertices[n + 1] += point.y * outset;
        vertices[n + 2] += point.z * outset;
      }
      if (map && coords) {
        uv.fromBufferAttribute(coords, i)
          .applyMatrix3(map.matrix)
          .toArray(vertices, n + 6);
        vertices[n + 11] = maps.get(map);
      }
      for (let k = 0; k < 3; k++) {
        const tint = (a.color?.getComponent(i, k) ?? 1) * tintColor[k];
        vertices[n + 8 + k] = Math.max(0, tint) ** (1 / 2.2) * gain(i, k);
      }
      if (mesh.isSkinnedMesh) {
        for (let k = 0; k < 4; k++) {
          vertices[n + 12 + k] = base + a.skinIndex.getComponent(i, k);
          vertices[n + 16 + k] = a.skinWeight.getComponent(i, k);
        }
      } else {
        vertices[n + 12] = base;
        vertices[n + 16] = 1;
      }
    }
    const size = index?.count ?? a.position.count;
    for (let i = 0; i < size; i++)
      faces[offset++] = start + (index ? index.getX(i) : i);
    start += a.position.count;
    if (measure && (!campaign || mesh === body)) {
      if (mesh.isSkinnedMesh) mesh.computeBoundingBox();
      else mesh.geometry.computeBoundingBox();
      bounds.union(
        (mesh.isSkinnedMesh ? mesh.boundingBox : mesh.geometry.boundingBox)
          .clone()
          .applyMatrix4(mesh.matrixWorld),
      );
    }
  }
  const measured = bounds.max.y - bounds.min.y;
  const height = campaign
    ? spriteHeight(model.parser.json.asset.extras, measured)
    : measured;
  if (!(height > 0)) throw Error("Mesh has no vertical extent.");
  const center = campaign ? new T.Vector3() : bounds.getCenter(new T.Vector3());
  const origin = markers.get("spriteOrigin"),
    floor = markers.get("spriteFloor"),
    ledge = markers.get("spriteLedge"),
    edge = new T.Vector3();
  if (!campaign) center.y = bounds.min.y;
  return function render(ctx, d, pixels) {
    root.updateMatrixWorld(true);
    if (origin) center.setFromMatrixPosition(origin.matrixWorld);
    const matrices = new Float32Array(
      wasm.memory.buffer,
      wasm.matrices(),
      bindings.length * 16,
    );
    bindings.forEach(({ mesh, joint, i }, k) => {
      if (joint) {
        bone.multiplyMatrices(joint.matrixWorld, mesh.skeleton.boneInverses[i]);
        transform
          .multiplyMatrices(mesh.matrixWorld, mesh.bindMatrixInverse)
          .multiply(bone)
          .multiply(mesh.bindMatrix);
      } else transform.copy(mesh.matrixWorld);
      writeSpriteMatrix(matrices, k * 16, transform.elements, center);
    });
    if (projectBow) projectBow(matrices);
    // The marker scales switch discretely on the native animation clock.
    // Ordinary GLBs always get the continuous ground plane.
    let surface = floor && floor.scale.lengthSq() === 0 ? 1 : 0;
    if (ledge && ledge.scale.lengthSq() > 0) {
      if (surface === 1) throw Error("A ledge needs a visible floor.");
      edge.setFromMatrixPosition(ledge.matrixWorld).sub(center);
      surface = 2;
    }
    // The pair inspector reads both outputs before rendering the next pose.
    // A single actor can draw directly without storing a second surface.
    const depth = ctx ? null : wasm.depth();
    const ptr = wasm.render(d, pixels / height, surface, edge.y, edge.z);
    const color = new Uint8ClampedArray(
      wasm.memory.buffer,
      ptr,
      side * side * 4,
    );
    if (ctx) {
      ctx.putImageData(new ImageData(color, side, side), 0, 0);
    } else {
      return {
        color,
        depth: new Float32Array(wasm.memory.buffer, depth, side * side),
      };
    }
  };
}

import { makeSprite } from "./live.js";
import {
  decodeBytes,
  materials,
  spriteProfile,
  spriteTimes,
} from "./campaign.mjs";
import * as T from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
const $ = (id) => document.getElementById(id),
  who = $("who"),
  variant = $("variant"),
  clip = $("clip"),
  view = $("view"),
  pos = $("pos"),
  src = $("src"),
  info = $("info"),
  save = $("save");
const local = !who.options.length;
let review = local ? null : new URLSearchParams(location.search);
if (!Array.from(who.options).some((o) => o.value === review?.get("bank")))
  review = null;
const output = $("output"),
  px = $("px"),
  ctx = output.getContext("2d", { willReadFrequently: true });
src.getContext("2d", { willReadFrequently: true });
const center = new T.Vector3();
let sprite,
  variants,
  spriteBounds,
  variantRequest = 0,
  activeVariant = -1,
  nameNow = "",
  generation = 0,
  campaign = false;
function clear(canvas) {
  canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
}
function report(error) {
  console.error(error);
  $("status").textContent = error.message;
}
document.body.classList.toggle("local", local);
document.body.classList.toggle("empty", local);
for (const el of [who, save, $("original")]) el.hidden = local;
for (const el of [$("open"), $("filename"), $("drop")]) el.hidden = !local;
if (local) {
  const picker = $("file");
  $("pick").onclick = $("open").onclick = () => picker.click();
  picker.onchange = () => {
    openFile(picker.files[0]);
    picker.value = "";
  };
  window.ondragover = (e) => e.preventDefault();
  window.ondrop = (e) => {
    e.preventDefault();
    openFile(e.dataTransfer.files[0]);
  };
}
async function openFile(file) {
  if (!file) return;
  $("status").textContent = "Loading…";
  const request = ++generation;
  try {
    const data = await file.arrayBuffer();
    if (new DataView(data).getUint32(0, true) !== 0x46546c67)
      throw Error("Choose a binary .glb file with embedded resources.");
    const manager = new T.LoadingManager();
    manager.setURLModifier((url) => {
      if (!/^(blob:|data:)/.test(url))
        throw Error(
          "This GLB needs an external resource. Embed its textures and buffers.",
        );
      return url;
    });
    const model = await new GLTFLoader(manager).parseAsync(data, "");
    if (request !== generation) return;
    const name = file.name.replace(/\.glb$/i, "");
    reset();
    display(name, model, {});
    $("filename").textContent = file.name;
    $("drop").hidden = true;
    document.body.classList.remove("empty");
  } catch (e) {
    if (request === generation) report(e);
  }
}
const scene = new T.Scene(),
  camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 80),
  renderer = new T.WebGLRenderer({
    canvas: view,
    alpha: true,
    antialias: true,
  });
renderer.setPixelRatio(Math.min(2, devicePixelRatio));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFShadowMap;
const key = new T.DirectionalLight(0xffebce, 2.4),
  fill = new T.HemisphereLight(0xf1f6ff, 0xd4b191, 1.7),
  rim = new T.DirectionalLight(0xffedd7, 2.1);
key.position.set(-3, 6, 4);
rim.position.set(1, 2, -3);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
Object.assign(key.shadow.camera, { left: -2, right: 2, top: 2, bottom: -2 });
key.shadow.normalBias = 0.008;
const floor = new T.Mesh(
  new T.PlaneGeometry(40, 40),
  new T.ShadowMaterial({ opacity: 0.34 }),
);
floor.rotation.x = -Math.PI / 2;
floor.receiveShadow = true;
scene.add(floor, key, rim, fill);
let yaw = 22.5,
  pitch = 11,
  zoom = 1,
  H = 1.8,
  standing = H,
  g,
  mixer,
  action,
  times,
  needsFrame = true,
  playing = true,
  t = 0,
  images,
  frame = 0,
  last = "",
  id;
function resize() {
  needsFrame = true;
  let { clientWidth: w, clientHeight: h } = view.parentNode;
  if (!w || !h) return;
  renderer.setSize(w, h);
  let a = (yaw * Math.PI) / 180,
    b = (pitch * Math.PI) / 180;
  let s =
      ((H * 0.72) / zoom) *
      Math.max(
        1,
        h /
          (w *
            (local ||
            document.body.classList.contains("solo") ||
            matchMedia("(max-aspect-ratio: 1/1)").matches
              ? 1
              : 0.48)),
      ),
    x = (s * w) / h;
  camera.position.set(
    -Math.sin(a) * Math.cos(b) * 7,
    Math.sin(b) * 7,
    Math.cos(a) * Math.cos(b) * 7,
  );
  camera.position.multiplyScalar(H / 1.8).add(center);
  camera.position.y += H * 0.5;
  camera.far = Math.max(80, H * 30);
  camera.near = H * 0.005;
  camera.lookAt(center.x, center.y + H * 0.5, center.z);
  Object.assign(camera, { top: s, bottom: -s, left: -x, right: x });
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(view.parentNode);
for (const surface of [view, output, src]) {
  surface.onpointerdown = (e) => surface.setPointerCapture(e.pointerId);
  surface.onpointermove = (e) => {
    if (surface.hasPointerCapture(e.pointerId)) {
      yaw += e.movementX * 0.6;
      if (surface === view)
        pitch = Math.max(-20, Math.min(83, pitch + e.movementY * 0.35));
      resize();
    }
  };
}
$("facing").onchange = () => {
  yaw = (8 - Number($("facing").value)) * 22.5;
  resize();
};
view.onwheel = (e) => {
  e.preventDefault();
  zoom = Math.min(4, Math.max(0.35, zoom * Math.exp(-e.deltaY * 0.001)));
  resize();
};
$("match").onclick = () => {
  yaw = Math.round(yaw / 22.5) * 22.5;
  const name = variants?.names[activeVariant] ?? nameNow;
  pitch = (campaign && spriteProfile(name)?.camera[0]) || 33;
  zoom = 1;
  resize();
};
$("ref").onclick = () => {
  const hidden = document.body.classList.toggle("solo");
  $("png").hidden = hidden;
  $("ref").textContent = hidden ? "Sprites" : "Sprites ✓";
  $("ref").setAttribute("aria-pressed", String(!hidden));
  last = "";
  resize();
};
px.oninput = () => {
  last = "";
};
px.onchange = () => {
  px.value = Math.max(12, Math.min(112, Number(px.value) || 60));
  last = "";
};
$("png").onclick = () => {
  const data = ctx.getImageData(0, 0, 256, 256).data;
  let l = 256,
    r = 0,
    top = 256,
    bottom = 0;
  for (let y = 0; y < 256; y++)
    for (let x = 0; x < 256; x++)
      if (data[(y * 256 + x) * 4 + 3]) {
        l = Math.min(l, x);
        r = Math.max(r, x);
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
      }
  if (l > r) return;
  const png = document.createElement("canvas");
  png.width = r - l + 1;
  png.height = bottom - top + 1;
  png.getContext("2d").drawImage(output, -l, -top);
  const a = document.createElement("a");
  a.download =
    (variants?.names[activeVariant] ?? nameNow) +
    "-" +
    clip.selectedOptions[0].textContent +
    "-" +
    last.replace(":", "-") +
    ".png";
  a.href = png.toDataURL();
  a.click();
};
function load(file) {
  let s = document.createElement("script");
  s.src = "assets/" + who.selectedOptions[0].dataset.path + "/" + file + ".js";
  s.onload = () => s.remove();
  s.onerror = () => (info.textContent = "Missing " + file);
  document.body.append(s);
}
function frameAction(c) {
  if (!campaign) return;
  H = standing;
  center.set(0, 0, 0);
  floor.visible = true;
  // Find one fixed framing for a ledge transition or a boosted character.
  // Preserve the usual size on level ground and keep camera motion out of playback.
  const hips = g.scene.getObjectByName("Hips");
  const track = c?.tracks.find((tr) => tr.name === "Hips.position");
  if (hips && track) {
    hips.parent.updateWorldMatrix(true, false);
    const point = new T.Vector3();
    let low = 0,
      high = standing;
    for (let j = 0; j < track.values.length; j += 3) {
      point.fromArray(track.values, j).applyMatrix4(hips.parent.matrixWorld);
      if (point.y < standing * 0.1)
        low = Math.min(low, point.y - standing * 0.54);
      if (point.y > standing * 0.78)
        high = Math.max(high, point.y + standing * 0.54);
    }
    center.y = low;
    H = high - low;
    floor.visible = low === 0;
  }
  resize();
}
function change() {
  mixer.stopAllAction();
  let i = +clip.value,
    c = g.animations[i];
  action = c ? mixer.clipAction(c).reset().play() : null;
  const extras = g.parser.json.animations?.[i]?.extras;
  id = extras?.actionId;
  if (c && campaign) times = spriteTimes(extras.frames, c.tracks[0].times);
  else if (c && c.duration > 0) {
    const count = Math.ceil(c.duration * 25);
    times = Array.from(
      { length: count + 1 },
      (_, j) => (j * c.duration) / count,
    );
  } else times = [0, 1];
  frameAction(c);
  pos.max = times.length - 2;
  for (const el of [pos, $("back"), $("next"), $("play"), $("rate")])
    el.disabled = times.length <= 2;
  t = 0;
  frame = 0;
  last = "";
  images = null;
  clear(src);
  clear(output);
  if (!local) load(id);
}
clip.onchange = () => {
  try {
    change();
  } catch (error) {
    report(error);
  }
};
async function selectVariant() {
  const request = ++variantRequest,
    index = +variant.value;
  try {
    const apply = await variants.prepare(index);
    if (request !== variantRequest) return;
    apply();
    activeVariant = index;
    sprite = makeSprite(
      g,
      campaign,
      spriteBounds,
      variants.names[index] ?? nameNow,
    );
    last = "";
    $("status").textContent = "";
  } catch (error) {
    if (request !== variantRequest) return;
    variant.value = activeVariant;
    report(error);
  }
}
variant.onchange = selectVariant;
window.sprites = (name, key, data) => {
  if (name === who.value && key === id) {
    images = data;
    last = "";
  }
};
window.receive = async (name, data, faces) => {
  if (name !== who.value || g) return;
  const bytes = decodeBytes(data),
    model = await new GLTFLoader().parseAsync(bytes.buffer, "");
  if (name !== who.value || g) return;
  display(name, model, faces, bytes);
};
function display(name, model, faces, bytes) {
  nameNow = name;
  campaign =
    !!model.parser.json.animations?.length &&
    model.parser.json.animations.every((a) => Array.isArray(a.extras?.frames));
  variants = materials(model);
  activeVariant = variants?.initial ?? -1;
  const initial = variants?.names.indexOf(name) ?? -1;
  const heightName =
    variants?.names[initial] ?? variants?.names[activeVariant] ?? name;
  const template = heightName.replace(/\d\d$/, "03");
  px.value = HEIGHTS[heightName] ?? HEIGHTS[template] ?? 60;
  spriteBounds = new T.Box3();
  sprite = makeSprite(
    model,
    campaign,
    spriteBounds,
    variants?.names[activeVariant] ?? name,
  );
  g = model;
  if (variants) {
    if (activeVariant < 0) variant.append(new Option("Default", "-1"));
    variants.names.forEach((v, i) => variant.append(new Option(v, i)));
    variant.hidden = !local;
    variant.value = initial >= 0 ? initial : activeVariant;
    if (+variant.value !== activeVariant) selectVariant();
  }
  $("status").textContent = "";
  for (const [label, files] of Object.entries(faces)) {
    if (!files.length) continue;
    const picture = new Image();
    let index = 0;
    function update() {
      picture.src = "data:image/png;base64," + files[index];
      picture.alt = label + " " + (index + 1) + " / " + files.length;
    }
    const button = document.createElement("button");
    button.title = "Next " + label + " portrait";
    button.append(picture);
    button.onclick = () => {
      index = (index + 1) % files.length;
      update();
    };
    update();
    $("faces").append(button);
  }
  if (bytes) {
    save.download = name + ".glb";
    save.href = URL.createObjectURL(
      new Blob([bytes], { type: "model/gltf-binary" }),
    );
  }
  g.scene.traverse((o) => {
    if (o.isMesh) {
      o.castShadow = true;
      o.frustumCulled = false;
    }
  });
  scene.add(g.scene);
  const box = new T.Box3().setFromObject(g.scene, true);
  standing = H = box.max.y - box.min.y;
  floor.visible = true;
  center.set(0, 0, 0);
  if (!campaign) {
    box.getCenter(center);
    center.y = box.min.y;
  }
  floor.position.y = center.y;
  resize();
  mixer = new T.AnimationMixer(g.scene);
  let desired =
    review?.get("clip") ||
    clip.selectedOptions[0]?.textContent ||
    "WalkingUpright";
  clip.replaceChildren();
  for (let tr of [false, true]) {
    let group = document.createElement("optgroup");
    group.label = tr ? "Transitions" : "Actions";
    g.animations.forEach((c, i) => {
      if (c.name.startsWith("Transition") === tr)
        group.append(new Option(c.name || "Animation " + (i + 1), i));
    });
    clip.append(group);
  }
  if (!g.animations.length) clip.append(new Option("Rest pose", 0));
  let i = g.animations.findIndex((c) => c.name === desired);
  clip.value =
    i < 0
      ? Math.max(
          0,
          g.animations.findIndex((c) => c.name === "WalkingUpright"),
        )
      : i;
  change();
  if (review && i >= 0) {
    const d = Number(review.get("direction"));
    const k = Number(review.get("frame"));
    if (Number.isInteger(d) && d >= 0 && d < 16) {
      $("facing").value = d;
      $("facing").onchange();
    }
    if (Number.isInteger(k) && k >= 0 && k < times.length - 1) seek(k);
  }
  review = null;
  clip.disabled = !g.animations.length;
}
function reset() {
  ++variantRequest;
  variant.hidden = true;
  variant.replaceChildren();
  if (g) {
    scene.remove(g.scene);
    const used = variants?.used ?? new Set();
    g.scene.traverse((o) => {
      if (o.isMesh) {
        o.skeleton?.dispose();
        o.geometry.dispose();
        used.add(o.material);
      }
    });
    for (const material of used) {
      material.map?.dispose();
      material.dispose();
    }
    URL.revokeObjectURL(save.href);
    save.removeAttribute("href");
  }
  $("faces").replaceChildren();
  g = mixer = action = images = variants = null;
  clip.disabled = true;
  clear(src);
  clear(output);
  sprite = null;
  $("png").disabled = true;
  info.textContent = "Loading…";
}
who.onchange = () => {
  reset();
  load("model");
};
function play(v) {
  playing = v;
  $("play").textContent = v ? "Pause" : "Play";
}
$("play").onclick = () => play(!playing);
function seek(i) {
  if (action) {
    play(false);
    t = times[(i + times.length - 1) % (times.length - 1)];
    needsFrame = true;
  }
}
pos.oninput = () => seek(+pos.value);
$("back").onclick = () => seek(frame - 1);
$("next").onclick = () => seek(frame + 1);
let prev = 0;
function draw(now) {
  requestAnimationFrame(draw);
  let dt = Math.min(0.1, (now - prev) / 1000);
  prev = now;
  if (!g) return;
  const moving = playing && action && times.length > 2;
  if (moving) t = (t + dt * Number($("rate").value)) % times.at(-1);

  frame = times.findIndex((v) => v > t) - 1;
  let d = (((8 - Math.round(yaw / 22.5)) % 16) + 16) % 16,
    token = d + ":" + frame;
  const changed = last !== token;
  if (!changed && !needsFrame && !moving) return;
  needsFrame = false;
  if (changed) $("facing").value = d;
  if (changed && sprite && !document.body.classList.contains("solo")) {
    if (action) {
      action.time = times[frame];
      mixer.update(0);
    }
    const hidden = campaign && action?.getClip().name === "WaitingHidden";
    $("label").textContent = hidden ? "OUTPUT · LEAF COVER" : "LIVE SPRITE";
    $("png").disabled = hidden;
    if (hidden && !local) {
      clear(output);
    } else {
      if (hidden) $("label").textContent = "LIVE SPRITE · NO LEAF ASSET";
      $("png").disabled = false;
      try {
        sprite(ctx, d, Math.min(112, Math.max(12, Number(px.value) || 60)));
      } catch (e) {
        sprite = null;
        clear(output);
        $("png").disabled = true;
        report(e);
      }
    }
  }
  if (action) {
    action.time = t;
    mixer.update(0);
  }
  renderer.render(scene, camera);
  if (!changed) return;
  last = token;
  pos.value = frame;
  $("num").textContent = frame + 1 + " / " + (times.length - 1);
  info.textContent = g.animations.length
    ? g.animations.length + " CLIPS"
    : "STATIC MODEL";
  if (images && !document.body.classList.contains("solo")) {
    let [x, y, data] = images[d][frame],
      im = new Image(),
      origin = images;
    im.onload = () => {
      if (token !== last || origin !== images) return;
      let ctx = src.getContext("2d", { willReadFrequently: true });
      clear(src);
      ctx.drawImage(im, 128 + x, 128 + y);
      let a = ctx.getImageData(0, 0, 256, 256),
        p = a.data;
      for (let i = 0; i < p.length; i += 4)
        if (!p[i] && p[i + 1] === 251) p[i + 3] = 0;
        else if (!p[i] && !p[i + 1] && p[i + 2] === 255) {
          p[i + 2] = 0;
          p[i + 3] = 95;
        }
      ctx.putImageData(a, 0, 0);
      if (action?.getClip().name === "WaitingHidden") {
        output.getContext("2d").putImageData(a, 0, 0);
        $("png").disabled = false;
      }
    };
    im.src = "data:image/png;base64," + data;
  }
}
for (let d = 0; d < 16; d++)
  $("facing").append(new Option("D" + String(d).padStart(2, "0"), d));
if (review) who.value = review.get("bank");
if (!local) who.onchange();
requestAnimationFrame(draw);

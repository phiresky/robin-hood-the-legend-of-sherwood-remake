import * as T from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import {
  decodeBytes,
  decodeSprite,
  setPose,
  spriteHeight,
  spriteTimes,
} from "./campaign.mjs";
import { makeSprite } from "./live.js";
import {
  combine,
  compare,
  directions,
  layered,
  sample,
  timeline,
} from "./paired.mjs";

const $ = (id) => document.getElementById(id);
const turn = SHOULDERS ? 8 : 4;
const center = SHOULDERS ? 61 : 34;
const initialYaw = SHOULDERS ? 67.5 : 22.5;
const guide = $("note").textContent;
if (SHOULDERS) {
  document.title = "Shoulder climb · Robin and Little John";
  document.querySelector("h1").textContent = "Robin on John’s shoulders";
  document.querySelector("header p").textContent =
    "John’s 28-tick walk and Robin’s 50-tick balance repeat together after 700 ticks.";
  $("who").replaceChildren(new Option("Little John", "LittleJohn"));
  $("who").closest("label").style.display = "none";
  $("speed").value = "1";
  $("zoom").value = "1";
  $("depth").checked = false;
}
const view = $("view");
const scene = new T.Scene();
const camera = new T.OrthographicCamera(-60, 60, 60, -60, 1, 800);
const renderer = new T.WebGLRenderer({
  canvas: view,
  antialias: true,
  alpha: true,
});
renderer.setPixelRatio(Math.min(1.75, devicePixelRatio));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFShadowMap;

const sun = new T.DirectionalLight(0xffeddb, 2.4);
sun.position.set(-96, 198, 130);
sun.castShadow = true;
sun.shadow.mapSize.set(1024, 1024);
Object.assign(sun.shadow.camera, {
  left: -105,
  right: 105,
  top: SHOULDERS ? 154 : 118,
  bottom: -78,
  near: 1,
  far: 430,
});
sun.shadow.normalBias = 0.27;
const rim = new T.DirectionalLight(0xfde5c5, 2);
rim.position.set(1, 2, -3);
const ground = new T.Mesh(
  new T.PlaneGeometry(1000, 1000),
  new T.ShadowMaterial({ opacity: 0.4 }),
);
ground.rotation.x = -Math.PI / 2;
ground.receiveShadow = true;
scene.add(ground, sun, rim, new T.HemisphereLight(0xf3f7ff, 0xd3b69a, 1.8));

const actors = new Map(),
  images = new Map(),
  banks = new Map();
const scratch = document.createElement("canvas");
scratch.width = scratch.height = 256;
const ctx = scratch.getContext("2d", { willReadFrequently: true });
window.sprites = (name, id, data) => images.set(name + ":" + id, data);
window.receive = (name, bytes) => banks.set(name, bytes);

async function script(name, file) {
  const path = Array.from(new TextEncoder().encode(name), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
  const tag = document.createElement("script");
  tag.src = "assets/" + path + "/" + file + ".js";
  try {
    await new Promise((ok, fail) => {
      tag.onload = ok;
      tag.onerror = () => fail(Error("Cannot load " + name + " " + file));
      document.head.append(tag);
    });
  } finally {
    tag.remove();
  }
}
async function load(name, actions) {
  await script(name, "model");
  const encoded = banks.get(name);
  if (!encoded) throw Error("Missing " + name + " model.");
  banks.delete(name);
  const model = await new GLTFLoader().parseAsync(
    decodeBytes(encoded).buffer,
    "",
  );
  const clips = {};
  await Promise.all(
    [...new Set(actions)].map(async (key) => {
      const clip = model.animations.find((c) => c.name === key);
      const { extras } = model.parser.json.animations.find(
        (c) => c.name === key,
      );
      const times = spriteTimes(extras.frames, clip.tracks[0].times);
      const id = extras.actionId;
      await script(name, id);
      const sprites = images.get(name + ":" + id);
      if (
        sprites?.length !== 16 ||
        sprites.some((f) => f.length !== times.length - 1)
      )
        throw Error("Missing directions or frames for " + name + " " + key);
      clips[key] = { clip, times, sprites };
    }),
  );
  model.scene.traverse((obj) => {
    if (obj.isMesh) {
      obj.castShadow = true;
      obj.frustumCulled = false;
    }
  });
  const bounds = new T.Box3();
  const sprite = makeSprite(model, true, bounds, name);
  const scale =
    HEIGHTS[name] /
    spriteHeight(model.parser.json.asset.extras, bounds.max.y - bounds.min.y);
  if (!Number.isFinite(scale)) throw Error("Missing sprite scale for " + name);
  const root = new T.Group();
  scene.add(root);
  root.add(model.scene);
  const mixer = new T.AnimationMixer(model.scene);
  let current;
  function pose(key, t) {
    const action = mixer.clipAction(clips[key].clip);
    if (current !== action) {
      current?.stop();
      current = action;
      current.setLoop(T.LoopOnce, 1);
      current.clampWhenFinished = true;
      current.reset().play();
    }
    setPose(mixer, current, t);
  }
  function pixels(key, index, direction) {
    root.position.set(0, 0, 0);
    root.scale.setScalar(1);
    root.rotation.y = 0;
    pose(key, clips[key].times[index]);
    root.updateMatrixWorld(true);
    return sprite(null, direction, HEIGHTS[name]);
  }
  function world(key, t, angle) {
    root.position.set(0, 0, 0);
    root.rotation.y = angle;
    root.scale.setScalar(scale);
    pose(key, t);
  }
  function release(launch, airborne) {
    function marker(key, last) {
      const track = clips[key].clip.tracks.find(
        (x) => x.name === "SpriteOrigin.position",
      );
      if (!track) throw Error("Missing takeoff marker in " + key + ".");
      return new T.Vector3().fromArray(
        track.values,
        last ? track.values.length - 3 : 0,
      );
    }
    return marker(launch, true)
      .sub(marker(airborne, false))
      .multiplyScalar(scale);
  }
  return { clips, root, pixels, world, release };
}
function actor(name, actions) {
  if (!actors.has(name)) actors.set(name, load(name, actions));
  return actors.get(name);
}
async function frame([x, y, data]) {
  const img = new Image();
  img.src = "data:image/png;base64," + data;
  await img.decode();
  ctx.clearRect(0, 0, 256, 256);
  ctx.drawImage(img, 128 + x, 128 + y);
  return decodeSprite(ctx.getImageData(0, 0, 256, 256).data);
}
function display(id, pixels) {
  // Keep the inspected pixels intact. Fractional canvas blits can pick a
  // different nearest pixel after the browser switches its rendering backend.
  const canvas = $(id);
  const z = +$("zoom").value;
  const w = 2 * Math.round((SHOULDERS ? 84 : 72) / z);
  const h = 2 * Math.round((SHOULDERS ? 77 : 66) / z);
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  const dest = canvas.getContext("2d", { willReadFrequently: true });
  const base = h / 2 + (SHOULDERS && currentPixels.lower ? 44 : 28);
  dest.putImageData(new ImageData(pixels, 256, 256), w / 2 - 128, base - 128);
}
let currentPixels;
function refresh() {
  if (!currentPixels) return;
  const { before, lower, upper } = currentPixels;
  const after = lower
    ? layered(lower, upper, $("depth").checked ? 0 : Infinity)
    : upper.color;
  const stats = compare(before, after, $("errors").checked);
  display("source", before);
  display("render", stats.output);
  $("iou").textContent =
    stats.overlap === null ? "–" : (100 * stats.overlap).toFixed(1) + "%";
  $("rgb").textContent = stats.error === null ? "–" : stats.error.toFixed(1);
  $("miss").textContent = stats.missing;
  $("extra").textContent = stats.extra;
}
let carrier,
  passenger,
  stages,
  sequence,
  lastKey,
  request = 0;
let yaw = initialYaw,
  pitch = 13,
  zoom = 1,
  playing = false,
  time = 0,
  previous = 0,
  pending = false;
function renderPair() {
  const s = sample(sequence, time);
  const { key, index } = s;
  const { a, b, label, flight, airborne } = key.stage;
  $("depth").disabled = Boolean(airborne);
  const [d, p] = directions(yaw, turn);
  const marker =
    [$("who").value, a, key.carrier, d].join(":") +
    (flight
      ? ":" + b + ":" + key.passenger
      : key.stage.independent
        ? ":" + key.passenger
        : "");
  $("frame").textContent = index + 1 + " / " + sequence.keys.length;
  const frameCount = (i, times) => i + 1 + " / " + (times.length - 1);
  const lead = frameCount(key.carrier, key.stage.carrier);
  $("phase").textContent = airborne
    ? label +
      " · Robin in flight " +
      frameCount(key.passenger, key.stage.passenger)
    : key.stage.independent || flight
      ? label +
        " · John " +
        lead +
        " · Robin " +
        frameCount(key.passenger, key.stage.passenger)
      : label + " · " + lead;
  $("facing").value = d;
  $("time").value = time / sequence.duration;
  if (marker !== lastKey) {
    lastKey = marker;
    currentPixels = null;
    delete $("render").dataset.pose;
    const generation = ++request;
    const left = carrier.clips[a].sprites[d][key.carrier];
    const right = passenger.clips[b].sprites[p][key.passenger];
    const lower = airborne ? null : carrier.pixels(a, key.carrier, d);
    const upper = passenger.pixels(b, key.passenger, p);
    Promise.all([airborne ? null : frame(left), frame(right)])
      .then(([u, v]) => {
        if (generation !== request) return;
        currentPixels = { before: airborne ? v : combine(u, v), lower, upper };
        refresh();
        $("render").dataset.pose = marker;
      })
      .catch(report);
  }
  const snap = $("native").checked;
  carrier.world(a, snap ? key.stage.carrier[key.carrier] : s.carrierTime, 0);
  const seconds = snap ? key.stage.passenger[key.passenger] : s.passengerTime;
  passenger.world(b, seconds, (turn * Math.PI) / 8);
  if (airborne) {
    // The map supplies the actual jump line. This inspection path starts
    // at the exact takeoff pose and advances along a straight segment.
    const root = passenger.root;
    root.position.copy(flight.start);
    if (flight.b === "JumpingUp") root.position.y += seconds * 25 * 15;
    else root.position.z += seconds * 25 * 8;
    root.position.applyQuaternion(root.quaternion);
  }
  const w = view.clientWidth,
    h = view.clientHeight;
  const aimY = flight ? (flight.b === "JumpingUp" ? 87 : 69) : center;
  const aimZ = flight?.b === "JumpingLong" ? -43 : 0;
  const sY = ((flight ? 103 : SHOULDERS ? 74 : 54) * Math.max(1, h / w)) / zoom,
    sX = (sY * w) / h;
  Object.assign(camera, { top: sY, bottom: -sY, left: -sX, right: sX });
  const u = (yaw * Math.PI) / 180,
    v = (pitch * Math.PI) / 180;
  camera.position.set(
    -Math.sin(u) * Math.cos(v) * 300,
    aimY + Math.sin(v) * 300,
    aimZ + Math.cos(u) * Math.cos(v) * 300,
  );
  camera.lookAt(0, aimY, aimZ);
  camera.updateProjectionMatrix();
  renderer.render(scene, camera);
}
function schedule() {
  if (pending || !sequence) return;
  pending = true;
  requestAnimationFrame((now) => {
    pending = false;
    if (!sequence) return;
    if (playing && previous)
      time =
        (time +
          Math.min(100, now - previous) * 0.001 * Number($("speed").value)) %
        sequence.duration;
    previous = now;
    try {
      renderPair();
    } catch (e) {
      report(e);
      return;
    }
    if (playing && sequence.keys.length > 1) schedule();
  });
}
function play(flag) {
  playing = flag;
  previous = 0;
  $("play").textContent = flag ? "Pause" : "Play";
  schedule();
}
function report(err) {
  playing = false;
  $("status").textContent = err.message;
  console.error(err);
}
function select(i) {
  if (!stages) return;
  ++request;
  lastKey = null;
  sequence = timeline(
    i === 0 ? stages.filter((s) => !s.flight) : [stages[i - 1]],
  );
  $("note").textContent = sequence.keys[0].stage.flight
    ? "At release the sprite panes and scores switch to Robin alone. The 3D view keeps John in place and shows an example jump path. Use ← → to step and ↑ ↓ to turn."
    : guide;
  time = 0;
  for (const [j, btn] of Array.from($("chapters").children).entries())
    btn.setAttribute("aria-pressed", j === i);
  $("play").disabled = sequence.keys.length === 1;
  play(playing && sequence.keys.length > 1);
}
function step(n) {
  if (!sequence) return;
  play(false);
  const keys = sequence.keys,
    i = sample(sequence, time).index;
  time = keys[(i + n + keys.length) % keys.length].start;
}

async function change() {
  const name = $("who").value;
  $("who").disabled = true;
  $("status").textContent = "Loading the pair…";
  ++request;
  sequence = stages = null;
  try {
    if (carrier) carrier.root.visible = false;
    const steps = PAIRS[name];
    const passengerClips = Object.values(PAIRS)
      .flat()
      .flatMap((x) => (x[4] ? [x[2], x[4]] : [x[2]]));
    passenger = await actor("RobinHood", passengerClips);
    carrier = await actor(
      name,
      steps.map((x) => x[1]),
    );
    carrier.root.visible = true;
    stages = steps.map(([label, a, b, independent = false, after]) => ({
      label,
      a,
      b,
      independent,
      carrier: carrier.clips[a].times,
      passenger: passenger.clips[b].times,
      flight: after
        ? {
            b: after,
            passenger: passenger.clips[after].times,
            start: passenger.release(b, after),
          }
        : null,
    }));
    $("chapters").replaceChildren(
      ...[
        SHOULDERS ? "Full climb" : "Full sequence",
        ...steps.map((x) => x[0]),
      ].map((label, i) => {
        const btn = document.createElement("button");
        btn.textContent = label;
        btn.onclick = () => select(i);
        return btn;
      }),
    );
    const phase = query.get("phase");
    const chapter =
      stages.findIndex(
        (s) => s.label.toLowerCase().replaceAll(" ", "-") === phase,
      ) + 1;
    select(chapter);
    const pose = Number(query.get("pose"));
    if (Number.isInteger(pose) && pose >= 1 && pose <= sequence.keys.length)
      time = sequence.keys[pose - 1].start;
    else if (!SHOULDERS && !chapter)
      time = sequence.keys[stages[0].carrier.length - 2].start;
    $("status").textContent = "";
  } catch (e) {
    report(e);
  } finally {
    $("who").disabled = false;
  }
}

$("who").onchange = change;
$("play").onclick = () => play(!playing);
$("prev").onclick = () => step(-1);
$("next").onclick = () => step(1);
$("errors").onchange = refresh;
$("depth").onchange = refresh;
$("zoom").oninput = refresh;
$("native").onchange = schedule;
$("time").oninput = () => {
  if (!sequence) return;
  play(false);
  time = Math.min(
    sequence.duration - 1e-7,
    Number($("time").value) * sequence.duration,
  );
};
$("home").onclick = () => {
  yaw = initialYaw;
  pitch = 13;
  zoom = 1;
  schedule();
};
$("game").onclick = () => {
  yaw = Math.round(yaw / 22.5) * 22.5;
  pitch = 33;
  zoom = 1;
  schedule();
};
for (let i = 0; i < 16; ++i)
  $("facing").append(new Option(String(i).padStart(2, "0"), i));
$("facing").onchange = () => {
  yaw = (8 - Number($("facing").value)) * 22.5;
  schedule();
};
for (const area of [view, $("source"), $("render")]) {
  let x, y;
  area.onpointerdown = (e) => {
    area.setPointerCapture(e.pointerId);
    x = e.clientX;
    y = e.clientY;
  };
  area.onpointermove = (e) => {
    if (!area.hasPointerCapture(e.pointerId)) return;
    yaw += ((e.clientX - x) * 250) / area.clientWidth;
    if (area === view)
      pitch = T.MathUtils.clamp(pitch + (e.clientY - y) * 0.3, -4, 80);
    x = e.clientX;
    y = e.clientY;
    schedule();
  };
}
view.onwheel = (e) => {
  e.preventDefault();
  zoom = T.MathUtils.clamp(zoom * Math.exp(-e.deltaY * 0.0012), 0.55, 3.8);
  schedule();
};
addEventListener("keydown", (e) => {
  if (e.target.matches("input,select") || e.altKey || e.ctrlKey || e.metaKey)
    return;
  if (e.key === "ArrowLeft") step(-1);
  else if (e.key === "ArrowRight") step(1);
  else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    yaw = (Math.round(yaw / 22.5) + (e.key === "ArrowUp" ? 1 : -1)) * 22.5;
    schedule();
  } else if (e.key === " " && !$("play").disabled) play(!playing);
  else return;
  e.preventDefault();
});
new ResizeObserver(() => {
  renderer.setSize(view.clientWidth, view.clientHeight, false);
  schedule();
}).observe($("stage"));
const query = new URLSearchParams(location.search);
const initialCarrier = query.get("carrier");
const initialFacing = query.get("facing");
if (Object.hasOwn(PAIRS, initialCarrier)) $("who").value = initialCarrier;
if (/^(?:[0-9]|1[0-5])$/.test(initialFacing))
  yaw = (8 - Number(initialFacing)) * 22.5;
change();

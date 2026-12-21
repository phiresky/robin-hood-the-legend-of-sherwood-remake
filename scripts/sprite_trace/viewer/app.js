import * as T from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
const $ = (id) => document.getElementById(id),
  who = $("who"),
  clip = $("clip"),
  view = $("view"),
  pos = $("pos"),
  src = $("src"),
  info = $("info"),
  save = $("save");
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
  g,
  mixer,
  action,
  times,
  playing = true,
  t = 0,
  images,
  frame = 0,
  last = "",
  id;
function resize() {
  let { clientWidth: w, clientHeight: h } = view.parentNode;
  renderer.setSize(w, h);
  let a = (yaw * Math.PI) / 180,
    b = (pitch * Math.PI) / 180;
  let s = ((H * 0.72) / zoom) * Math.max(1, h / w),
    x = (s * w) / h;
  camera.position.set(
    -Math.sin(a) * Math.cos(b) * 7,
    0.5 * H + Math.sin(b) * 7,
    Math.cos(a) * Math.cos(b) * 7,
  );
  camera.lookAt(0, H * 0.5, 0);
  Object.assign(camera, { top: s, bottom: -s, left: -x, right: x });
  camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(view.parentNode);
view.onpointerdown = (e) => view.setPointerCapture(e.pointerId);
view.onpointermove = (e) => {
  if (view.hasPointerCapture(e.pointerId)) {
    yaw += e.movementX * 0.6;
    pitch = Math.max(-20, Math.min(83, pitch + e.movementY * 0.35));
    resize();
  }
};
view.onwheel = (e) => {
  e.preventDefault();
  zoom = Math.min(4, Math.max(0.35, zoom * Math.exp(-e.deltaY * 0.001)));
  resize();
};
$("match").onclick = () => {
  yaw = Math.round(yaw / 22.5) * 22.5;
  pitch = 33;
  zoom = 1;
  resize();
};
$("ref").onclick = () => {
  src.style.display = src.style.display ? "" : "none";
  $("ref").textContent = src.style.display ? "Sprite" : "Sprite ✓";
};
function load(file) {
  let s = document.createElement("script");
  s.src = "assets/" + who.selectedOptions[0].dataset.path + "/" + file + ".js";
  s.onload = () => s.remove();
  s.onerror = () => (info.textContent = "Missing " + file);
  document.body.append(s);
}
function change() {
  mixer.stopAllAction();
  let i = +clip.value,
    c = g.animations[i];
  action = mixer.clipAction(c);
  action.play();
  id = g.parser.json.animations[i].extras.actionId;
  times = c.tracks[0].times;
  pos.max = times.length - 2;
  t = 0;
  last = "";
  images = null;
  src.width = 104;
  load(id);
}
clip.onchange = change;
window.sprites = (name, key, data) => {
  if (name === who.value && key === id) {
    images = data;
    last = "";
  }
};
window.receive = async (name, data, faces) => {
  if (name !== who.value || g) return;
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0)),
    model = await new GLTFLoader().parseAsync(bytes.buffer, "");
  if (name !== who.value || g) return;
  g = model;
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
  save.download = name + ".glb";
  save.href = URL.createObjectURL(
    new Blob([bytes], { type: "model/gltf-binary" }),
  );
  g.scene.traverse((o) => {
    if (o.isMesh) {
      o.castShadow = true;
      o.frustumCulled = false;
    }
  });
  scene.add(g.scene);
  H = new T.Box3().setFromObject(g.scene, true).getSize(new T.Vector3()).y;
  resize();
  mixer = new T.AnimationMixer(g.scene);
  let desired = clip.selectedOptions[0]?.textContent || "WalkingUpright";
  clip.replaceChildren();
  for (let tr of [false, true]) {
    let group = document.createElement("optgroup");
    group.label = tr ? "Transitions" : "Actions";
    g.animations.forEach((c, i) => {
      if (c.name.startsWith("Transition") === tr)
        group.append(new Option(c.name, i));
    });
    clip.append(group);
  }
  let i = g.animations.findIndex((c) => c.name === desired);
  clip.value =
    i < 0
      ? Math.max(
          0,
          g.animations.findIndex((c) => c.name === "WalkingUpright"),
        )
      : i;
  change();
  clip.disabled = false;
};
who.onchange = () => {
  if (g) {
    scene.remove(g.scene);
    g.scene.traverse((o) => {
      if (o.isMesh) {
        o.skeleton?.dispose();
        o.geometry.dispose();
        o.material.map?.dispose();
        o.material.dispose();
      }
    });
    URL.revokeObjectURL(save.href);
    save.removeAttribute("href");
  }
  $("faces").replaceChildren();
  g = mixer = action = images = null;
  clip.disabled = true;
  src.width = 104;
  info.textContent = "Loading…";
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
  if (!action) return;
  if (playing) t = (t + dt * Number($("rate").value)) % times.at(-1);
  action.time = t;
  mixer.update(0);
  renderer.render(scene, camera);
  frame = times.findIndex((v) => v > t) - 1;
  let d = (((8 - Math.round(yaw / 22.5)) % 16) + 16) % 16,
    token = d + ":" + frame;
  if (last === token) return;
  last = token;
  pos.value = frame;
  $("num").textContent = frame + 1 + " / " + (times.length - 1);
  info.textContent =
    g.animations.length + " CLIPS  ·  D" + String(d).padStart(2, "0");
  if (images) {
    let [x, y, data] = images[d][frame],
      im = new Image(),
      origin = images;
    im.onload = () => {
      if (token !== last || origin !== images) return;
      let ctx = src.getContext("2d", { willReadFrequently: true });
      ctx.clearRect(0, 0, 104, 128);
      ctx.drawImage(im, 52 + x, 94 + y);
      let a = ctx.getImageData(0, 0, 104, 128),
        p = a.data;
      for (let i = 0; i < p.length; i += 4)
        if (!p[i] && p[i + 1] === 251) p[i + 3] = 0;
        else if (!p[i] && !p[i + 1] && p[i + 2] === 255) {
          p[i + 2] = 0;
          p[i + 3] = 95;
        }
      ctx.putImageData(a, 0, 0);
    };
    im.src = "data:image/png;base64," + data;
  }
}
who.onchange();
requestAnimationFrame(draw);

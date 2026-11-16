import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import {
  createTerrainGrid,
  gameToScene,
  parseLevel3D,
  type GameTransform,
  type Level3D,
} from "@rle/shared";
import type { Selection } from "./document-commands.ts";
import { EditorViewport } from "./editor-viewport.ts";

function fixture(showElevation = () => false) {
  let document: Level3D | null = null;
  let selection: Selection = null;
  const viewport = new EditorViewport({
    document: () => document,
    selection: () => selection,
    level: () => null,
    showObstacles: () => false,
    showElevation,
    onSelection: (next) => {
      selection = next;
      viewport.syncSelection(next);
    },
    commitTransform: () => {
      throw new Error("Unexpected gesture");
    },
  });
  return {
    viewport,
    selection: () => selection,
    publish: (next: Level3D, rebuildFraming = true, deferredBinding = false) => {
      if (!deferredBinding) document = next;
      viewport.syncViews(next, rebuildFraming);
      document = next;
    },
  };
}

test("map replacement owns retirement and releases detached ground exactly once", () => {
  const { viewport } = fixture();
  const asset = new THREE.Group();
  const ground = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  asset.add(ground);
  let disposals = 0;
  ground.geometry.addEventListener("dispose", () => disposals++);
  viewport.replaceMap(asset, ground, new Map());
  assert.notEqual(ground.parent, asset);
  assert.ok(ground.parent);
  viewport.replaceMap(new THREE.Group(), null, new Map());
  assert.equal(ground.parent, null);
  assert.equal(viewport.groundNode, null);
  assert.equal(disposals, 1);
  viewport.dispose();
  viewport.dispose();
  assert.equal(disposals, 1);
  assert.throws(() => viewport.replaceMap(new THREE.Group(), null, new Map()), /Disposed/);
});

function documentFixture() {
  return parseLevel3D({
    version: 1,
    map: "York",
    sceneAssets: [],
    size: [100, 200],
    camera: { kind: "oblique-orthographic", elevation_deg: 35 },
    groups: [{ id: "house", transform: { dx: 10, dy: 20, dz: 0, rot_deg: 15 } }],
    objects: [
      {
        id: "part",
        group: "house",
        node: "building-000",
        kind: "building",
        source: { map: "York", obstacle: 0 },
        transform: { dx: 1, dy: 2, dz: 0, rot_deg: 0 },
        obstacle: {
          points: [
            { x: 1, y: 2, z_bottom: 0, z_top: 4 },
            { x: 8, y: 2, z_bottom: 0, z_top: 4 },
            { x: 3, y: 9, z_bottom: 0, z_top: 4 },
          ],
          opaque: true,
          solid: true,
          mouse: false,
          show_shadow_polygon: false,
          default_material: 0,
          material_indices: [],
          projection_area: {},
        },
      },
    ],
  });
}

test("repeated normal clicks retain group selection; only Alt-click selects a part", () => {
  const { viewport, publish, selection } = fixture();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(10, 10, 10), new THREE.MeshBasicMaterial());
  const source = new THREE.Group();
  source.add(mesh);
  viewport.replaceMap(source, null, new Map([["building-000", mesh]]));
  publish(documentFixture());
  const root = (viewport as unknown as { objectsRoot: THREE.Group }).objectsRoot;
  root.updateWorldMatrix(true, true);
  const center = new THREE.Box3().setFromObject(root).getCenter(new THREE.Vector3());
  const camera = new THREE.OrthographicCamera(-100, 100, 100, -100, -10000, 10000);
  camera.position.copy(center).add(new THREE.Vector3(0, 100, 100));
  camera.lookAt(center);
  Object.assign(viewport, {
    camera,
    orbit: { target: center },
    renderer: {
      domElement: { getBoundingClientRect: () => ({ left: 0, top: 0, width: 200, height: 200 }) },
    },
  });
  const pick = (alt: boolean) =>
    (viewport as unknown as { pick: (event: unknown, alt: boolean) => void }).pick(
      { clientX: 100, clientY: 100 },
      alt,
    );
  try {
    pick(false);
    assert.deepEqual(selection(), { kind: "group", id: "house" });
    pick(false);
    assert.deepEqual(selection(), { kind: "group", id: "house" });
    pick(true);
    assert.deepEqual(selection(), { kind: "part", id: "part" });
    pick(false);
    assert.deepEqual(selection(), { kind: "group", id: "house" });
  } finally {
    Object.assign(viewport, { renderer: null });
    viewport.dispose();
  }
});

test("scene revisions retire selection without disposing shared reconstruction resources", () => {
  const { viewport, publish, selection } = fixture();
  const document = documentFixture();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  const asset = new THREE.Group();
  asset.add(mesh);
  let geometryDisposals = 0;
  let sourceMaterialDisposals = 0;
  let tintDisposals = 0;
  mesh.geometry.addEventListener("dispose", () => geometryDisposals++);
  mesh.material.addEventListener("dispose", () => sourceMaterialDisposals++);
  const cloneMaterial = mesh.material.clone.bind(mesh.material);
  mesh.material.clone = () => {
    const material = cloneMaterial();
    material.addEventListener("dispose", () => tintDisposals++);
    return material;
  };
  viewport.replaceMap(asset, null, new Map([["building-000", mesh]]));
  publish(document);
  viewport.select({ kind: "part", id: "part" });
  assert.equal(tintDisposals, 0);
  publish({ ...document, objects: [], groups: [] });
  assert.equal(selection(), null);
  assert.equal(tintDisposals, 1);
  assert.equal(geometryDisposals, 0);
  assert.equal(sourceMaterialDisposals, 0);
  publish(document); // Undo reconstructs a view from the still-owned source.
  viewport.select({ kind: "group", id: "house" });
  viewport.replaceMap(new THREE.Group(), null, new Map());
  assert.equal(selection(), null);
  assert.equal(tintDisposals, 2);
  assert.equal(geometryDisposals, 1);
  assert.equal(sourceMaterialDisposals, 1);
  viewport.dispose();
  assert.equal(geometryDisposals, 1);
});

test("missing reconstruction nodes fail at the scene projection boundary", () => {
  const { viewport, publish } = fixture();
  viewport.replaceMap(new THREE.Group(), null, new Map());
  assert.throws(() => publish(documentFixture()), /Missing source node building-000/);
  viewport.dispose();
});

test("gizmo binding commits through the document owner and picking resolves the live revision", () => {
  let document = documentFixture();
  let selection: Selection = null;
  const commits: GameTransform[] = [];
  const viewport = new EditorViewport({
    document: () => document,
    selection: () => selection,
    level: () => null,
    showObstacles: () => false,
    showElevation: () => false,
    onSelection: (next) => {
      selection = next;
      viewport.syncSelection(next);
    },
    commitTransform: (transform) => {
      commits.push(transform);
      document = {
        ...document,
        objects: document.objects.map((o) => ({ ...o, transform })),
      };
      viewport.syncViews(document);
    },
  });
  // The production control invokes these exact owner callbacks. A fake control
  // observes binding without requiring a WebGL context in this geometry test.
  let attached: THREE.Object3D | null = null;
  Object.assign(viewport, {
    gizmo: {
      attach: (object: THREE.Object3D) => {
        attached = object;
      },
      detach: () => {
        attached = null;
      },
    },
  });
  const callbacks = viewport as unknown as {
    commitGizmo(): void;
    partViews: Map<string, { wrapper: THREE.Object3D }>;
    partOfHit(hit: { object: THREE.Object3D }): Level3D["objects"][number] | null;
  };
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  const asset = new THREE.Group();
  asset.add(mesh);
  viewport.replaceMap(asset, null, new Map([["building-000", mesh]]));
  viewport.syncViews(document);
  viewport.select({ kind: "part", id: "part" });
  assert.ok(attached);
  const wrapper = callbacks.partViews.get("part")!.wrapper;
  assert.notEqual(attached, wrapper, "Gizmo uses an independent rotated frame");
  const picked = wrapper.children[0].children[0];
  assert.equal(callbacks.partOfHit({ object: picked }), document.objects[0]);
  const delta = gameToScene(document.camera, 7, -3, 2);
  wrapper.position.add(new THREE.Vector3(...delta));
  callbacks.commitGizmo();
  assert.deepEqual(commits, [{ dx: 8, dy: -1, dz: 2, rot_deg: 0 }]);
  assert.equal(callbacks.partOfHit({ object: picked }), document.objects[0]);
  callbacks.commitGizmo();
  assert.equal(commits.length, 1, "unchanged gizmo must not append another history revision");
  viewport.dispose();
  assert.equal(attached, null);
});

test("perspective preserves target-plane framing, scales by distance, and returns to orthographic", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-200, 200, 100, -100, -100000, 100000);
  camera.position.set(0, 0, 1000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  Object.assign(viewport, {
    camera,
    frustum: 100,
    container: { clientWidth: 800, clientHeight: 400 },
    orbit: { target: new THREE.Vector3() },
  });
  const access = viewport as unknown as { activeCamera(): THREE.Camera };
  const before = new THREE.Vector3(40, 20, 0).project(camera);
  viewport.setPerspective(45);
  const perspective = access.activeCamera();
  const after = new THREE.Vector3(40, 20, 0).project(perspective);
  assert.ok(Math.abs(before.x - after.x) < 1e-8);
  assert.ok(Math.abs(before.y - after.y) < 1e-8);
  const near = new THREE.Vector3(40, 0, 50).project(perspective);
  const far = new THREE.Vector3(40, 0, -50).project(perspective);
  assert.ok(near.x > far.x);
  const ray = new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2(after.x, after.y), perspective);
  const hit = ray.ray.intersectPlane(
    new THREE.Plane(new THREE.Vector3(0, 0, 1), 0),
    new THREE.Vector3(),
  );
  assert.ok(hit!.distanceTo(new THREE.Vector3(40, 20, 0)) < 1e-6);
  viewport.setPerspective(0);
  assert.equal(access.activeCamera(), camera);
  assert.equal(camera.zoom, 1);
  viewport.dispose();
});

test("perspective keeps a deep map's apparent size across lens angles and zoom levels", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000);
  camera.position.set(0, 0, 10000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const bounds = new THREE.Box3(
    new THREE.Vector3(-800, -900, -1500),
    new THREE.Vector3(800, 900, 1500),
  );
  Object.assign(viewport, {
    camera,
    frustum: 1000,
    container: { clientWidth: 800, clientHeight: 400 },
    orbit: { target: new THREE.Vector3() },
    framingBounds: bounds,
  });
  const access = viewport as unknown as { activeCamera(): THREE.PerspectiveCamera };
  for (const zoom of [0.5, 1, 4]) {
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
    const size = (lens: THREE.Camera) =>
      Math.sqrt(
        [-1500, 1500].reduce((sum, z) => {
          const p = new THREE.Vector3(800, 900, z).project(lens);
          return sum + p.x ** 2 + p.y ** 2;
        }, 0) / 2,
      );
    const expected = size(camera);
    for (const fov of [1, 15, 30, 45, 65]) {
      viewport.setPerspective(fov);
      const actual = size(access.activeCamera());
      assert.ok(Math.abs(actual - expected) < 1e-8, `framing at ${fov} degrees, zoom ${zoom}`);
    }
  }
  viewport.dispose();
});

test("perspective pan translates camera and target along the floor without refitting the lens", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000);
  camera.position.set(1800, 3000, 6000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const orbit = new OrbitControls(camera);
  Object.assign(orbit, { domElement: { clientWidth: 800, clientHeight: 400 } });
  Object.assign(viewport, {
    camera,
    orbit,
    frustum: 1000,
    container: { clientWidth: 800, clientHeight: 400 },
    framingBounds: new THREE.Box3(
      new THREE.Vector3(-800, -900, -1500),
      new THREE.Vector3(800, 900, 1500),
    ),
  });
  const access = viewport as unknown as { activeCamera(): THREE.Camera };
  for (const fov of [1, 15, 45, 65]) {
    viewport.setPerspective(fov);
    const lens = access.activeCamera();
    const initial = lens.position.clone();
    const target = orbit.target.clone();
    const controlHeight = camera.position.y;
    for (const [dx, dy] of [
      [50, 80],
      [-120, 40],
      [20, -170],
    ]) {
      orbit.pan(dx, dy);
      const translated = access.activeCamera().position.clone();
      assert.ok(Math.abs(translated.y - initial.y) < 1e-8);
      assert.ok(Math.abs(camera.position.y - controlHeight) < 1e-8);
      assert.ok(Math.abs(orbit.target.y - target.y) < 1e-8);
      assert.ok(translated.sub(initial).distanceTo(orbit.target.clone().sub(target)) < 1e-8);
    }
    assert.ok(orbit.target.distanceTo(target) > 1);
  }
  viewport.setPerspective(0);
  assert.equal(orbit.screenSpacePanning, true);
  Object.assign(orbit, { domElement: null });
  viewport.dispose();
});

test("free and 16-angle orbit preserve the cursor pivot and camera distance", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000);
  camera.position.set(1800, 3000, 6000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const orbit = new OrbitControls(camera);
  Object.assign(viewport, {
    camera,
    orbit,
    frustum: 1000,
    container: { clientWidth: 800, clientHeight: 400 },
    framingBounds: new THREE.Box3(
      new THREE.Vector3(-1800, -200, -500),
      new THREE.Vector3(1800, 900, 500),
    ),
  });
  const access = viewport as unknown as {
    activeCamera(): THREE.Camera;
    setupCursorOrbit(el: HTMLCanvasElement): void;
    objectsRoot: THREE.Group;
  };
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(20000, 20000),
    new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }),
  );
  access.objectsRoot.add(floor);
  floor.updateWorldMatrix(true, false);
  const element = Object.assign(new EventTarget(), {
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 400 }),
    setPointerCapture() {},
    releasePointerCapture() {},
    hasPointerCapture: () => false,
  });
  access.setupCursorOrbit(element as unknown as HTMLCanvasElement);
  const pointer = (type: string, x: number, y: number) =>
    element.dispatchEvent(
      Object.assign(new Event(type), { button: 2, pointerId: 1, clientX: x, clientY: y }),
    );
  for (const snap of [true, false])
    for (const fov of [0, 1, 15, 45, 65]) {
      viewport.setPerspective(fov);
      viewport.setRotationSnap(snap);
      const initialRotation = access.activeCamera().quaternion.clone();
      if (snap) {
        const back = new THREE.Vector3(0, 0, 1).applyQuaternion(initialRotation);
        const sector = Math.atan2(back.x, back.z) / (Math.PI / 8);
        assert.ok(Math.abs(sector - Math.round(sector)) < 1e-8, "enabling snaps immediately");
      }
      const ray = new THREE.Raycaster();
      ray.setFromCamera(new THREE.Vector2(0.25, -0.1), access.activeCamera());
      const pivot = ray.ray.intersectPlane(
        new THREE.Plane(new THREE.Vector3(0, 1, 0), 0),
        new THREE.Vector3(),
      )!;
      assert.ok(pivot);
      const initialDistance = access.activeCamera().position.distanceTo(pivot);
      pointer("pointerdown", 500, 220);
      for (const [x, y] of [
        [510, 220],
        [520, 220],
        [526, 220],
        [600, 220],
        [680, 160],
        [440, 260],
        [500, 220],
      ]) {
        pointer("pointermove", x, y);
        const lens = access.activeCamera();
        if (snap) {
          const back = new THREE.Vector3(0, 0, 1).applyQuaternion(lens.quaternion);
          const sector = Math.atan2(back.x, back.z) / (Math.PI / 8);
          assert.ok(Math.abs(sector - Math.round(sector)) < 1e-8);
          if (x === 510 || x === 520)
            assert.ok(
              lens.quaternion.angleTo(initialRotation) < 1e-7,
              "hold angle until crossing sector boundary",
            );
          if (x === 526)
            assert.ok(
              Math.abs(lens.quaternion.angleTo(initialRotation) - Math.PI / 8) < 1e-7,
              "jump exactly one sprite angle",
            );
        } else if (x === 510) {
          assert.ok(
            lens.quaternion.angleTo(initialRotation) > 0.01,
            "disabling restores continuous rotation",
          );
        }
        assert.ok(
          Math.abs(lens.position.distanceTo(pivot) - initialDistance) < 1e-7,
          `orbit distance at ${fov} degrees`,
        );
        const projected = pivot.clone().project(lens);
        assert.ok(Math.abs(projected.x - 0.25) < 1e-8);
        assert.ok(Math.abs(projected.y + 0.1) < 1e-8);
      }
      pointer("pointerup", 500, 220);
      assert.ok(
        Math.abs(access.activeCamera().position.distanceTo(pivot) - initialDistance) < 1e-7,
      );
    }
  viewport.dispose();
  floor.geometry.dispose();
  floor.material.dispose();
});

test("repeated perspective wheel zoom keeps approaching the ground and enlarging objects", () => {
  for (const fov of [1, 15, 45, 65]) {
    const { viewport } = fixture();
    const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000);
    camera.position.set(0, 3000, 6000);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld();
    const orbit = new OrbitControls(camera);
    Object.assign(viewport, {
      camera,
      orbit,
      frustum: 1000,
      container: { clientWidth: 800, clientHeight: 400 },
      framingBounds: new THREE.Box3(
        new THREE.Vector3(-1800, 0, -1500),
        new THREE.Vector3(1800, 900, 1500),
      ),
    });
    const access = viewport as unknown as { activeCamera(): THREE.Camera };
    viewport.setPerspective(fov);
    const initialHeight = access.activeCamera().position.y;
    const initialSize = new THREE.Vector3(1, 0, 0).project(access.activeCamera()).x;
    for (let step = 1; step <= 8; step++) {
      orbit.dollyIn(0.5);
      const lens = access.activeCamera();
      assert.ok(Math.abs(lens.position.y - initialHeight / 2 ** step) < 1e-7);
      const size = new THREE.Vector3(1, 0, 0).project(lens).x;
      assert.ok(
        Math.abs(size / initialSize - 2 ** step) < 1e-6,
        `continued magnification at ${fov} degrees, step ${step}`,
      );
    }
    for (let step = 0; step < 8; step++) {
      orbit.dollyOut(0.5);
      access.activeCamera();
    }
    assert.ok(Math.abs(access.activeCamera().position.y - initialHeight) < 1e-7);
    viewport.dispose();
  }
});

test("narrow perspective uses tight scene bounds instead of losing depth precision", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000);
  camera.position.set(0, 0, 10000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  Object.assign(viewport, {
    camera,
    frustum: 1000,
    container: { clientWidth: 800, clientHeight: 400 },
    orbit: { target: new THREE.Vector3() },
    projectionBounds: new THREE.Sphere(new THREE.Vector3(), 3000),
  });
  const access = viewport as unknown as { activeCamera(): THREE.PerspectiveCamera };
  for (const fov of [1, 2, 5, 10, 20, 30]) {
    viewport.setPerspective(fov);
    const lens = access.activeCamera();
    for (const z of [-3000, 3000])
      assert.ok(Math.abs(new THREE.Vector3(0, 0, z).project(lens).z) < 1);
    const a = new THREE.Vector3(0, 0, 0).project(lens).z;
    const b = new THREE.Vector3(0, 0, 0.1).project(lens).z;
    assert.ok(
      (Math.abs(a - b) * 2 ** 24) / 2 > 10,
      `0.1-unit surfaces need distinct depth values at ${fov} degrees`,
    );
  }
  viewport.dispose();
});

test("slider preserves average scale smoothly through the old silhouette switch near 15 degrees", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000);
  camera.position.set(0, 0, 10000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const points = [
    new THREE.Vector3(-600, -900, 350),
    new THREE.Vector3(800, 1000, -410),
    new THREE.Vector3(600, -600, 100),
  ];
  Object.assign(viewport, {
    camera,
    frustum: 1000,
    container: { clientWidth: 800, clientHeight: 400 },
    orbit: { target: new THREE.Vector3() },
    framingBounds: new THREE.Box3().setFromPoints(points),
    framingCorners: points,
  });
  const extent = (lens: THREE.Camera) =>
    Math.sqrt(
      points.reduce((sum, p) => {
        const projected = p.clone().project(lens);
        return sum + projected.x ** 2 + projected.y ** 2;
      }, 0) / points.length,
    );
  const expected = extent(camera);
  const access = viewport as unknown as { activeCamera(): THREE.Camera };
  for (const fov of [0, 0.01, ...Array.from({ length: 65 }, (_, i) => i + 1), 15, 0]) {
    viewport.setPerspective(fov);
    assert.ok(
      Math.abs(extent(access.activeCamera()) - expected) < 1e-8,
      `apparent extent at ${fov} degrees`,
    );
  }
  const transition = (2 * Math.atan(1000 / 7600) * 180) / Math.PI;
  const scale = (fov: number) => {
    viewport.setPerspective(fov);
    return new THREE.Vector3(0, 100, 0).project(access.activeCamera()).y;
  };
  const epsilon = 0.001;
  const middle = scale(transition);
  const before = (middle - scale(transition - epsilon)) / epsilon;
  const after = (scale(transition + epsilon) - middle) / epsilon;
  assert.ok(
    Math.abs(before - after) < 1e-6,
    "no sudden change in zoom response when silhouette vertices exchange dominance",
  );
  viewport.dispose();
});

test("both cameras retain separation of nearby surfaces while zooming out", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-2000, 2000, 1000, -1000, -100000, 100000);
  camera.position.set(0, 0, 10000);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  Object.assign(viewport, {
    camera,
    frustum: 1000,
    container: { clientWidth: 800, clientHeight: 400 },
    orbit: { target: new THREE.Vector3() },
    framingBounds: new THREE.Box3(
      new THREE.Vector3(-800, -900, -1500),
      new THREE.Vector3(800, 900, 1500),
    ),
  });
  const access = viewport as unknown as {
    activeCamera(): THREE.PerspectiveCamera | THREE.OrthographicCamera;
  };
  for (const zoom of [0.1, 0.25, 0.5, 1, 4]) {
    camera.zoom = zoom;
    for (const fov of [0, 1, 15, 30, 65]) {
      viewport.setPerspective(fov);
      const lens = access.activeCamera();
      assert.ok(lens.far - lens.near <= 3256.001);
      const a = new THREE.Vector3(0, 0, 1500).project(lens).z;
      const b = new THREE.Vector3(0, 0, 1500.01).project(lens).z;
      assert.ok(
        (Math.abs(a - b) * 2 ** 24) / 2 > 10,
        `0.01-unit separation at zoom ${zoom}, lens ${fov}`,
      );
    }
  }
  viewport.dispose();
});

test("standalone resources survive undo-style instance removal and retire exactly once", () => {
  const { viewport, publish } = fixture();
  viewport.replaceMap(new THREE.Group(), null, new Map());
  const model = new THREE.Group();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  model.add(mesh);
  let disposed = 0;
  mesh.geometry.addEventListener("dispose", () => disposed++);
  const reference = {
    id: "house",
    descriptor: "3d-assets/house/asset.json",
    model: "3d-assets/house/model.glb",
    descriptor_sha256: "a".repeat(64),
    model_sha256: "b".repeat(64),
  };
  const sources = new Map([["asset:house:building-000", mesh]]);
  assert.equal(viewport.adoptAsset(reference, model, sources), true);
  assert.equal(viewport.adoptAsset(reference, new THREE.Group(), sources), false);
  assert.throws(
    () =>
      viewport.adoptAsset(
        { ...reference, model_sha256: "c".repeat(64) },
        new THREE.Group(),
        sources,
      ),
    /changed during/,
  );
  const document = documentFixture();
  document.assetSources = [reference];
  document.objects[0].node = "asset:house:building-000";
  publish(document);
  publish({ ...document, objects: [], groups: [] });
  assert.equal(disposed, 0);
  publish(document);
  viewport.replaceMap(new THREE.Group(), null, new Map());
  assert.equal(disposed, 1);
  viewport.dispose();
  assert.equal(disposed, 1);
});

test("asset drops convert the cursor's world ground hit to game coordinates", () => {
  const { viewport, publish } = fixture();
  const document = documentFixture();
  publish({ ...document, objects: [], groups: [] });
  const target = new THREE.Vector3(30, 0, 40);
  const camera = new THREE.OrthographicCamera(-100, 100, 100, -100, 0.1, 10000);
  camera.position.copy(target).add(new THREE.Vector3(100, 200, 300));
  camera.lookAt(target);
  camera.updateMatrixWorld();
  Object.assign(viewport, {
    camera,
    frustum: 100,
    container: { clientWidth: 400, clientHeight: 400 },
    orbit: { target, update() {} },
    renderer: {
      domElement: { getBoundingClientRect: () => ({ left: 20, top: 40, width: 400, height: 400 }) },
    },
  });
  for (const angle of [0, 45]) {
    viewport.setPerspective(angle);
    const position = viewport.assetDropPosition(220, 240)!;
    assert.ok(Math.abs(position[0] - 30) < 1e-6);
    assert.ok(
      Math.abs(position[1] - 40 * Math.sin((document.camera.elevation_deg * Math.PI) / 180)) < 1e-6,
    );
    assert.ok(Math.abs(position[2]) < 1e-6);
  }
  Object.assign(viewport, { renderer: null, orbit: null });
  viewport.dispose();
});

test("endpoint family registration reuses existing models and validates every pin before adoption", () => {
  const { viewport } = fixture();
  viewport.replaceMap(new THREE.Group(), null, new Map());
  const primary = {
    id: "house",
    descriptor: "3d-assets/house/asset.json",
    model: "3d-assets/house/model.glb",
    descriptor_sha256: "a".repeat(64),
    model_sha256: "b".repeat(64),
  };
  const applied = { ...primary, id: "house--state-applied", state_variant: "applied" as const };
  const first = new THREE.Group(),
    second = new THREE.Group();
  const initialNode = new THREE.Group(),
    appliedNode = new THREE.Group();
  first.add(initialNode);
  second.add(appliedNode);
  const initialKey = "asset:house:building-000",
    appliedKey = "asset:house--state-applied:building-001";
  assert.equal(viewport.adoptAsset(primary, first, new Map([[initialKey, initialNode]])), true);
  const sources = new Map([
    [initialKey, new THREE.Group()],
    [appliedKey, appliedNode],
  ]);
  assert.throws(
    () =>
      viewport.adoptAsset({ ...primary, model_sha256: "c".repeat(64) }, second, sources, [applied]),
    /changed during/,
  );
  assert.equal(second.parent, null);
  assert.throws(
    () => viewport.adoptAsset(primary, second, new Map([[initialKey, initialNode]]), [applied]),
    /no new model nodes/,
  );
  assert.equal(second.parent, null);
  assert.equal(viewport.adoptAsset(primary, second, sources, [applied]), true);
  assert.equal(viewport.adoptAsset(primary, new THREE.Group(), sources, [applied]), false);
  viewport.dispose();
});

test("orthographic ground picking includes visible points behind the ray origin", () => {
  const { viewport, publish } = fixture();
  const document = documentFixture();
  publish({ ...document, objects: [], groups: [] });
  const camera = new THREE.OrthographicCamera(-100, 100, 100, -100, -10000, 10000);
  camera.position.set(0, 10, 10);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  Object.assign(viewport, {
    camera,
    orbit: { target: new THREE.Vector3() },
    renderer: {
      domElement: {
        getBoundingClientRect: () => ({ left: 0, top: 0, width: 200, height: 200 }),
      },
    },
  });
  const position = viewport.assetDropPosition(100, 190);
  assert.ok(
    position && position.every(Number.isFinite),
    "lower-screen visible ground must be pickable",
  );
  Object.assign(viewport, { renderer: null, orbit: null });
  viewport.dispose();
});

test("source node names cannot redirect a hit to another asset's wrapper", () => {
  const { viewport, publish } = fixture();
  const document = documentFixture();
  document.objects.push({
    ...structuredClone(document.objects[0]),
    id: "other",
    node: "other-source",
  });
  const source = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  source.name = "other";
  const other = source.clone();
  const asset = new THREE.Group();
  asset.add(source, other);
  viewport.replaceMap(
    asset,
    null,
    new Map([
      ["building-000", source],
      ["other-source", other],
    ]),
  );
  publish(document);
  const internals = viewport as unknown as {
    partViews: Map<string, { wrapper: THREE.Group; meshes: THREE.Mesh[] }>;
    partOfHit(hit: { object: THREE.Object3D }): Level3D["objects"][number] | null;
  };
  const clicked = internals.partViews.get("part")!.meshes[0];
  assert.equal(clicked.name, "other");
  assert.equal(internals.partOfHit({ object: clicked })?.id, "part");
  viewport.dispose();
});

test("invalid wall previews report errors without breaking editing and recover after trimming", () => {
  const errors: string[] = [];
  const viewport = new EditorViewport({
    document: () => null,
    selection: () => null,
    level: () => null,
    showObstacles: () => false,
    showElevation: () => false,
    onSelection: () => {},
    commitTransform: () => {},
    onError: (message) => errors.push(message),
  });
  const source = new THREE.Group();
  for (const x of [0, 200]) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(100, 12, 40), new THREE.MeshBasicMaterial());
    mesh.position.x = x;
    source.add(mesh);
  }
  viewport.replaceMap(source, null, new Map([["asset:wall:building-000", source]]));
  const internals = viewport as unknown as { splines: import("./spline-layer.ts").SplineLayer };
  internals.splines.sync(
    [],
    { kind: "oblique-orthographic", elevation_deg: 35 },
    new Map([["asset:wall:building-000", source]]),
  );
  const mode: import("./spline-layer.ts").SplineEditMode = {
    path: {
      id: "wall",
      name: "Wall",
      kind: "wall",
      asset: "wall",
      axis: "x",
      points: [
        [0, 0, 0],
        [300, 0, 0],
      ],
      width: 12,
      repeatLength: 100,
      closed: false,
    },
    drawing: true,
    point: 0,
    append: () => {},
    move: () => {},
    selectPoint: () => {},
  };
  assert.doesNotThrow(() => viewport.setSplineEdit(mode));
  assert.match(errors[0]!, /Wall source has a gap/);
  assert.ok(internals.splines.controls.children.length > 0, "Draft handles must remain editable");
  viewport.setSplineEdit(mode);
  assert.equal(errors.length, 1, "Repeated preview attempts must not spam error dialogs");
  viewport.setSplineEdit({ ...mode, path: { ...mode.path, sourceEnd: 0.3 } });
  assert.ok(
    internals.splines.root.children.length > 1,
    "Trimming to the continuous first segment restores preview",
  );
  assert.doesNotThrow(() => viewport.setSplineEdit(null));
  viewport.dispose();
});

test("incremental edits rebuild changed wall assets and undo restores their geometry", () => {
  const { viewport } = fixture();
  const source = new THREE.Group();
  const short = new THREE.Mesh(new THREE.BoxGeometry(100, 12, 40), new THREE.MeshBasicMaterial());
  const tall = new THREE.Mesh(new THREE.BoxGeometry(100, 12, 80), new THREE.MeshBasicMaterial());
  source.add(short, tall);
  viewport.replaceMap(
    source,
    null,
    new Map([
      ["asset:short:building-000", short],
      ["asset:tall:building-000", tall],
    ]),
  );
  const document = documentFixture();
  document.objects = [];
  document.groups = [];
  document.splines = [
    {
      id: "wall",
      name: "Wall",
      kind: "wall",
      asset: "short",
      axis: "x",
      points: [
        [0, 0, 0],
        [300, 0, 0],
      ],
      width: 12,
      repeatLength: 100,
      closed: false,
    },
  ];
  const layer = (viewport as unknown as { splines: import("./spline-layer.ts").SplineLayer })
    .splines;
  const height = () => {
    layer.root.updateWorldMatrix(true, true);
    return new THREE.Box3().setFromObject(layer.root).getSize(new THREE.Vector3()).y;
  };
  viewport.syncViews(document, false);
  const originalHeight = height();
  const originalMesh = layer.root.children[1];
  viewport.syncViews(document, false);
  assert.equal(layer.root.children[1], originalMesh, "Unchanged splines retain their meshes");
  viewport.syncViews({ ...document, splines: [{ ...document.splines[0]!, asset: "tall" }] }, false);
  assert.ok(
    height() > originalHeight * 1.9,
    "Changing source updates the rendered wall immediately",
  );
  viewport.syncViews(document, false);
  assert.ok(Math.abs(height() - originalHeight) < 1e-5, "Undo restores the prior wall");
  viewport.dispose();
});

test("asset placement samples the edited connected terrain mesh", () => {
  const { viewport, publish } = fixture();
  const document = {
    ...documentFixture(),
    objects: [],
    groups: [],
    size: null,
    terrain: createTerrainGrid([0, 0, 400, 400], 100, 20),
  };
  publish(document);
  const local = gameToScene(document.camera, 200, 200, 20);
  const target = new THREE.Vector3(local[0], local[2], -local[1]);
  const camera = new THREE.OrthographicCamera(-100, 100, 100, -100, 0.1, 10000);
  camera.position.copy(target).add(new THREE.Vector3(0, 500, 0));
  camera.up.set(0, 0, -1);
  camera.lookAt(target);
  camera.updateMatrixWorld();
  Object.assign(viewport, {
    camera,
    frustum: 100,
    container: { clientWidth: 400, clientHeight: 400 },
    orbit: { target, update() {} },
    renderer: {
      domElement: { getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 400 }) },
    },
  });
  const position = viewport.assetDropPosition(200, 200)!;
  assert.ok(Math.abs(position[2] - 20) < 1e-4, `expected terrain height, got ${position}`);
  assert.ok(Math.abs(position[0] - 200) < 1e-4);
  const bounds = viewport.fitExportBounds();
  assert.ok(bounds[2] >= 401);
  Object.assign(viewport, { renderer: null, orbit: null });
  viewport.dispose();
});

test("grid editing uses its own handles and leaves the asset gizmo detached", () => {
  const { viewport, publish } = fixture();
  const grid = createTerrainGrid([100, 100, 200, 200], 100, 40);
  const document = { ...documentFixture(), objects: [], groups: [], terrain: grid };
  publish(document);
  let attached: THREE.Object3D | null = null;
  const gizmo = {
    dragging: false,
    showY: false,
    attach: (node: THREE.Object3D) => {
      attached = node;
    },
    detach: () => {
      attached = null;
    },
  };
  Object.assign(viewport, { gizmo });
  viewport.setTerrainEdit({ grid, camera: document.camera, commit: () => {} });
  assert.equal(attached, null);
  assert.equal(gizmo.showY, false);
  const edited = {
    ...grid,
    vertices: grid.vertices.map((vertex) => ({
      ...vertex,
      position: [vertex.position[0], vertex.position[1], 90] as [number, number, number],
    })),
  };
  viewport.previewTerrain(edited);
  const terrain = (viewport as unknown as { terrain: { root: THREE.Group } }).terrain.root;
  const box = new THREE.Box3().setFromObject(terrain);
  assert.ok(Math.abs(box.min.y - 90 / Math.cos((35 * Math.PI) / 180)) < 0.001);
  viewport.previewTerrain(null);
  viewport.setTerrainEdit(null);
  Object.assign(viewport, { gizmo: null });
  viewport.dispose();
});

test("cardinal and top camera controls preserve target, zoom and lens through quarter turns", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-100, 100, 100, -100, 0.1, 10000);
  const target = new THREE.Vector3(400, 50, -200);
  camera.position.copy(target).add(new THREE.Vector3(100, 200, 300));
  camera.lookAt(target);
  camera.zoom = 2.5;
  const orbit = new OrbitControls(camera);
  orbit.target.copy(target);
  orbit.update();
  Object.assign(viewport, { camera, orbit, frustum: 125, perspective: 30 });
  const beforeTop = camera.quaternion.clone();
  const flight = viewport as unknown as {
    flight: { start: number; ms: number } | null;
    stepFlight(): void;
  };
  viewport.topView();
  assert.ok(camera.quaternion.angleTo(beforeTop) < 1e-7, "top click does not snap the camera");
  assert.equal(flight.flight?.ms, 700);
  flight.flight!.start = performance.now() - 350;
  flight.stepFlight();
  assert.ok(camera.quaternion.angleTo(beforeTop) > 0.1, "top view interpolates halfway through");
  assert.ok(flight.flight);
  flight.flight!.start = performance.now() - 701;
  flight.stepFlight();
  assert.ok(camera.getWorldDirection(new THREE.Vector3()).y < -0.999999);
  const initialRotation = camera.quaternion.clone();
  viewport.setCardinalView("E");
  assert.ok(
    camera.quaternion.angleTo(initialRotation) < 1e-7,
    "cardinal click does not snap the camera",
  );
  assert.equal(orbit.enabled, false);
  assert.equal(flight.flight?.ms, 700, "uses the game-camera transition duration");
  flight.flight!.start = performance.now() - 350;
  flight.stepFlight();
  assert.ok(
    camera.quaternion.angleTo(initialRotation) > 0.1,
    "rotation advances during the transition",
  );
  assert.ok(flight.flight, "transition remains active halfway through");
  flight.flight!.start = performance.now() - 701;
  flight.stepFlight();
  assert.equal(flight.flight, null);
  assert.equal(orbit.enabled, true);
  const up = new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion);
  assert.ok(up.x > 0.999999, "east appears at the top in top view");
  assert.ok(camera.getWorldDirection(new THREE.Vector3()).y < -0.999999);
  for (const turn of [1, -1]) {
    const before = camera.quaternion.clone();
    viewport.rotateViewQuarterTurn(turn);
    assert.ok(camera.quaternion.angleTo(before) < 1e-7, "quarter-turn click does not snap");
    assert.equal(flight.flight?.ms, 700);
    flight.flight!.start = performance.now() - 701;
    flight.stepFlight();
    assert.ok(Math.abs(camera.quaternion.angleTo(before) - Math.PI / 2) < 1e-6);
  }
  assert.ok(new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion).distanceTo(up) < 1e-6);
  assert.deepEqual(orbit.target.toArray(), target.toArray());
  assert.equal(camera.zoom, 2.5);
  assert.equal((viewport as unknown as { perspective: number }).perspective, 30);
  assert.equal((viewport as unknown as { frustum: number }).frustum, 125);
  Object.assign(viewport, { camera: null, orbit: null });
  viewport.dispose();
});

test("asset drag previews follow the slope without mutating the saved height", () => {
  const { viewport, publish } = fixture();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  const source = new THREE.Group();
  source.add(mesh);
  viewport.replaceMap(source, null, new Map([["building-000", mesh]]));
  const terrain = createTerrainGrid([0, 0, 400, 400], 100, 0);
  terrain.vertices.forEach((vertex) => {
    vertex.position[2] = vertex.position[0] / 2;
  });
  const document = { ...documentFixture(), terrain };
  publish(document);
  viewport.select({ kind: "group", id: "house" });
  const internals = viewport as unknown as {
    groupViews: Map<string, { wrapper: THREE.Object3D }>;
    previewTerrainFollowing(view: unknown): void;
  };
  const view = internals.groupViews.get("house")!;
  for (let repeat = 0; repeat < 2; repeat++) {
    viewport.syncViews(document, false);
    view.wrapper.position.x += 100;
    internals.previewTerrainFollowing(view);
    assert.ok(Math.abs(view.wrapper.position.z - 50 / Math.cos((35 * Math.PI) / 180)) < 1e-8);
  }
  assert.equal(document.groups[0]!.transform.dz, 0);
  viewport.dispose();
});

test("channel previews move attached assets and cancellation restores the committed surface", () => {
  const { viewport, publish } = fixture();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  const source = new THREE.Group();
  source.add(mesh);
  viewport.replaceMap(source, null, new Map([["building-000", mesh]]));
  const document = { ...documentFixture(), terrain: createTerrainGrid([0, 0, 400, 400], 100, 0) };
  publish(document);
  const river: import("@rle/shared").LevelSpline = {
    id: "river",
    name: "River",
    kind: "river",
    points: [
      [0, 20 + 13 / 3, 0],
      [100, 20 + 13 / 3, 0],
    ],
    width: 60,
    closed: false,
    repeatLength: 32,
    channel: { enabled: true, bedDepth: 20, bankSlope: 1 },
  };
  const view = (
    viewport as unknown as { groupViews: Map<string, { wrapper: THREE.Object3D }> }
  ).groupViews.get("house")!;
  viewport.previewSpline(river);
  assert.ok(Math.abs(view.wrapper.position.z + 20 / Math.cos((35 * Math.PI) / 180)) < 1e-6);
  assert.equal(document.groups[0]!.transform.dz, 0);
  viewport.setSplineEdit(null);
  assert.equal(view.wrapper.position.z, 0);
  viewport.dispose();
});

test("camera turns orbit their focus without cutting inward and interrupt without jumping", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera(-100, 100, 100, -100, 0.1, 10000);
  const target = new THREE.Vector3(50, 70, -200);
  camera.position.copy(target).add(new THREE.Vector3(0, 200, 300));
  const orbit = new OrbitControls(camera);
  orbit.target.copy(target);
  orbit.update();
  Object.assign(viewport, { camera, orbit, frustum: 125, perspective: 30 });
  const radius = camera.position.distanceTo(target);
  const flight = viewport as unknown as { flight: { start: number } | null; stepFlight(): void };
  viewport.setCardinalView("S");
  for (const elapsed of [100, 250, 350, 500, 650]) {
    flight.flight!.start = performance.now() - elapsed;
    flight.stepFlight();
    assert.ok(Math.abs(camera.position.distanceTo(target) - radius) < 1e-6);
    assert.ok(
      camera
        .getWorldDirection(new THREE.Vector3())
        .dot(target.clone().sub(camera.position).normalize()) >
        1 - 1e-8,
      "focus stays centered",
    );
  }
  const position = camera.position.clone(),
    rotation = camera.quaternion.clone();
  viewport.topView();
  assert.ok(camera.position.distanceTo(position) < 1e-8);
  assert.ok(camera.quaternion.angleTo(rotation) < 1e-7);
  flight.flight!.start = performance.now() - 701;
  flight.stepFlight();
  const completed = camera.position.clone();
  orbit.update();
  assert.ok(
    camera.position.distanceTo(completed) < 1e-6,
    "returning control to orbit does not jump",
  );
  assert.ok(Math.abs(camera.position.distanceTo(target) - radius) < 1e-6);
  Object.assign(viewport, { camera: null, orbit: null });
  viewport.dispose();
});

test("lit terrain casts and receives shadows after replacement and retirement", () => {
  const { viewport, publish } = fixture();
  const document = {
    ...documentFixture(),
    objects: [],
    groups: [],
    terrain: createTerrainGrid([0, 0, 100, 100], 100, 0),
    lighting: { enabled: true, sunAzimuth: 90, sunElevation: 45, shadowOpacity: 0.5 },
  };
  const internal = viewport as unknown as {
    terrain: { root: THREE.Group };
    sunlight: { root: THREE.Group };
  };
  const receivers = () => {
    const meshes: THREE.Mesh[] = [];
    internal.sunlight.root.traverse((node) => {
      if (node instanceof THREE.Mesh) meshes.push(node);
    });
    return meshes;
  };
  publish(document);
  assert.equal(receivers().length, 0, "Lit terrain does not need a shadow overlay");
  const original = internal.terrain.root.children[0] as THREE.Mesh;
  assert.ok(original.material instanceof THREE.MeshLambertMaterial);
  assert.equal(original.receiveShadow, true);
  assert.equal(original.castShadow, true);
  const raised = {
    ...document,
    terrain: {
      ...document.terrain,
      vertices: document.terrain.vertices.map((v) => ({
        ...v,
        position: [v.position[0], v.position[1], 40] as [number, number, number],
      })),
    },
  };
  publish(raised);
  const replacement = internal.terrain.root.children[0] as THREE.Mesh;
  assert.notEqual(replacement.geometry, original.geometry);
  assert.equal(
    replacement.material,
    original.material,
    "Height edits retain terrain materials and textures",
  );
  assert.equal(replacement.receiveShadow, true);
  assert.equal(replacement.castShadow, true);
  assert.equal(receivers().length, 0);
  publish({ ...document, terrain: undefined });
  assert.equal(receivers().length, 0);
  viewport.dispose();
});

test("incremental revisions refresh sun settings and invalidate cached shadows", () => {
  const { viewport, publish } = fixture();
  const document = {
    ...documentFixture(),
    objects: [],
    groups: [],
    terrain: createTerrainGrid([0, 0, 400, 400], 100, 0),
  };
  const internal = viewport as unknown as {
    sunlight: { sun: THREE.DirectionalLight };
    renderer: { shadowMap: { enabled: boolean; needsUpdate: boolean } } | null;
  };
  const shadowMap = { enabled: false, needsUpdate: false };
  publish(document);
  internal.renderer = { shadowMap };
  try {
    const lighting = { enabled: true, sunAzimuth: 90, sunElevation: 35, shadowOpacity: 0.7 };
    publish({ ...document, lighting }, false, true);
    assert.equal(internal.sunlight.sun.visible, true);
    assert.equal(shadowMap.enabled, true);
    assert.equal(shadowMap.needsUpdate, true);
    const position = internal.sunlight.sun.position.clone();
    shadowMap.needsUpdate = false;
    publish(
      { ...document, lighting: { ...lighting, sunAzimuth: 270, shadowOpacity: 0.3 } },
      false,
      true,
    );
    assert.ok(internal.sunlight.sun.position.distanceTo(position) > 100);
    assert.equal(internal.sunlight.sun.shadow.intensity, 0.3);
    assert.equal(shadowMap.needsUpdate, true);
    shadowMap.needsUpdate = false;
    publish({ ...document, lighting: { ...lighting, enabled: false } }, false, true);
    assert.equal(internal.sunlight.sun.visible, false);
    assert.equal(shadowMap.enabled, false);
    assert.equal(shadowMap.needsUpdate, true);
  } finally {
    internal.renderer = null;
    viewport.dispose();
  }
});

test("elevation overlay follows modeled terrain revisions without reference-map data", () => {
  let enabled = true;
  const { viewport, publish } = fixture(() => enabled);
  const terrain = createTerrainGrid([0, 0, 128, 128], 128);
  for (const vertex of terrain.vertices) vertex.position[2] = vertex.position[0];
  const document = { ...documentFixture(), objects: [], groups: [], terrain };
  const overlay = (viewport as unknown as { overlayRoot: THREE.Group }).overlayRoot;
  const positions = () =>
    (overlay.children[0] as THREE.LineSegments).geometry.getAttribute("instanceStart");
  publish(document);
  assert.ok(positions().count > 0);
  const initial = positions();
  let disposed = false;
  (overlay.children[0] as THREE.LineSegments).geometry.addEventListener(
    "dispose",
    () => (disposed = true),
  );
  const flattened = { ...document, terrain: createTerrainGrid([0, 0, 128, 128], 128, 0) };
  publish(flattened, false, true);
  assert.equal(overlay.children.length, 0);
  assert.ok(disposed);
  publish(document, false, true);
  assert.deepEqual(Array.from(positions().array), Array.from(initial.array));
  enabled = false;
  viewport.buildOverlays();
  assert.equal(overlay.children.length, 0);
  viewport.dispose();
});

test("terrain drag previews coalesce and cancellation discards queued work", () => {
  const { viewport } = fixture();
  const internal = viewport as unknown as {
    terrainControls: { preview(grid: Level3D["terrain"] | null): void };
    flushTerrainPreview(): void;
  };
  const seen: (Level3D["terrain"] | null)[] = [];
  viewport.previewTerrain = (grid) => {
    seen.push(grid);
  };
  const a = createTerrainGrid([0, 0, 100, 100], 100, 10);
  const b = createTerrainGrid([0, 0, 100, 100], 100, 20);
  internal.terrainControls.preview(a);
  internal.terrainControls.preview(b);
  assert.equal(seen.length, 0);
  internal.flushTerrainPreview();
  internal.flushTerrainPreview();
  assert.deepEqual(seen, [b]);
  internal.terrainControls.preview(a);
  internal.terrainControls.preview(null);
  internal.flushTerrainPreview();
  assert.deepEqual(seen, [b, null]);
  internal.terrainControls.preview(a);
  viewport.setTerrainEdit(null);
  internal.flushTerrainPreview();
  assert.deepEqual(seen, [b, null]);
  viewport.dispose();
});

test("path previews flush once per frame and discard work when editing ends", () => {
  const { viewport } = fixture();
  const internal = viewport as unknown as {
    pendingSplinePreview: NonNullable<Level3D["splines"]>[number] | null;
    flushSplinePreview(): void;
  };
  const path: NonNullable<Level3D["splines"]>[number] = {
    id: "wall",
    name: "Wall",
    kind: "road",
    closed: false,
    width: 20,
    repeatLength: 100,
    points: [
      [0, 0, 0],
      [100, 0, 0],
    ],
  };
  const seen: unknown[] = [];
  const preview = viewport.previewSpline.bind(viewport);
  viewport.previewSpline = (value) => {
    seen.push(value);
    preview(value);
  };
  internal.pendingSplinePreview = path;
  const next = { ...path, width: 30 };
  internal.pendingSplinePreview = next;
  internal.flushSplinePreview();
  internal.flushSplinePreview();
  assert.deepEqual(seen, [next]);
  internal.pendingSplinePreview = path;
  viewport.previewSpline(null);
  internal.flushSplinePreview();
  assert.deepEqual(seen, [next, null]);
  internal.pendingSplinePreview = path;
  viewport.setSplineEdit(null);
  internal.flushSplinePreview();
  assert.deepEqual(seen, [next, null]);
  viewport.dispose();
});

test("shallow views automatically expose game Z while preserving the manual override", () => {
  const { viewport } = fixture();
  const camera = new THREE.OrthographicCamera();
  const gizmo = { dragging: false, showY: false };
  Object.assign(viewport, { camera, gizmo });
  const axes = viewport as unknown as { syncGizmoAxes(): void };
  const angle = (degrees: number) => {
    camera.position.set(
      0,
      Math.sin((degrees * Math.PI) / 180) * 100,
      Math.cos((degrees * Math.PI) / 180) * 100,
    );
    camera.lookAt(0, 0, 0);
    axes.syncGizmoAxes();
  };
  angle(35);
  assert.equal(gizmo.showY, false);
  angle(10);
  assert.equal(gizmo.showY, true);
  gizmo.dragging = true;
  angle(35);
  assert.equal(gizmo.showY, true);
  gizmo.dragging = false;
  axes.syncGizmoAxes();
  assert.equal(gizmo.showY, false);
  viewport.setGizmoVertical(true);
  angle(90);
  assert.equal(gizmo.showY, true);
  viewport.setGizmoVertical(false);
  assert.equal(gizmo.showY, false);
  angle(0);
  assert.equal(gizmo.showY, true);
  Object.assign(viewport, { camera: null, gizmo: null });
  viewport.dispose();
});

test("refined mission target visibility is scoped and mission replacement retires playback", async () => {
  const { MissionEntities } = await import("./mission.ts");
  const { viewport } = fixture();
  const entities = new MissionEntities();
  Object.assign(entities, { sourceMission: "S03" });
  const target = new THREE.Group(),
    other = new THREE.Group();
  target.userData.nativeTargetIndex = 7;
  other.userData.nativeTargetIndex = 8;
  entities.root.add(target, other);
  viewport.replaceEntities(entities);
  entities.setRefinedTargets("S03", new Set([7]));
  assert.equal(target.visible, false);
  assert.equal(other.visible, true);
  entities.setRefinedTargets("different mission", new Set([7]));
  assert.equal(target.visible, true);
  viewport.setEntitiesVisible(false);
  assert.equal(entities.root.visible, false);
  viewport.clearMissionStates();
  viewport.setMissionStatesPlaying(true);
  viewport.replaceEntities(null);
  assert.equal(entities.root.children.length, 0);
  viewport.dispose();
});

test("native artwork mode requires a loaded mounted preview and retires on mission changes", () => {
  const { viewport } = fixture();
  assert.equal(viewport.statePresentationMode, "physical");
  assert.throws(() => viewport.setStatePresentationMode("native-art"), /not ready/);
  let retired = 0;
  const internal = viewport as unknown as {
    nativeSurface: { dispose(): void; setActorPreview(): void } | undefined;
    nativeControlState: { orbit: boolean; gizmo: boolean } | undefined;
    orbit: { enabled: boolean };
  };
  internal.nativeSurface = { dispose: () => retired++, setActorPreview() {} };
  internal.nativeControlState = { orbit: true, gizmo: false };
  internal.orbit = { enabled: false };
  assert.equal(viewport.statePresentationMode, "native-art");
  viewport.replaceEntities(null);
  assert.equal(retired, 1);
  assert.equal(internal.orbit.enabled, true);
  assert.equal(viewport.statePresentationMode, "physical");
  viewport.clearNativeArtPresentation();
  assert.equal(retired, 1);
  // This minimal control stub is not a mounted OrbitControls instance.
  internal.orbit = undefined as unknown as { enabled: boolean };
  viewport.dispose();
  assert.throws(() => viewport.setStatePresentationMode("native-art"), /not ready/);
});

async function deliveredFixture(load?: () => Promise<THREE.Object3D>) {
  const { StateDelivery } = await import("./state-delivery.ts");
  const { MissionEntities } = await import("./mission.ts");
  const { missionStateDataHash } = await import("./mission-state-layer.ts");
  const { encode } = await import("fast-png");
  const { viewport, publish } = fixture();
  const entities = new MissionEntities();
  Object.assign(entities, { sourceMission: "test" });
  const legacy = new THREE.Group();
  legacy.userData.nativeTargetIndex = 0;
  entities.root.add(legacy);
  viewport.replaceEntities(entities);
  const bytes = encode({
    width: 1,
    height: 1,
    channels: 4,
    data: new Uint8Array([90, 40, 10, 255]),
  });
  const hash = Array.from(
    new Uint8Array(await crypto.subtle.digest("SHA-256", new Uint8Array(bytes))),
    (n) => n.toString(16).padStart(2, "0"),
  ).join("");
  const row = {
    position_x: 0,
    position_y: 0,
    action_position_x: 0,
    action_position_y: 0,
    polyline: [],
  };
  const source = {
    name: "test",
    data: { targets: [row] },
    level: { animations: [], patches: [] },
    camera: { kind: "oblique-orthographic", elevation_deg: 35 },
  } as unknown as import("./mission-state-layer.ts").MissionStateSource;
  const frame = {
    path: "frame.png",
    sha256: hash,
    width: 1,
    height: 1,
    offset: [0, 0] as [number, number],
    delay: 2,
  };
  const asset = (id: string) => ({
    id,
    role: "objects" as const,
    model: id + ".glb",
    model_sha256: "a".repeat(64),
    resources: [],
  });
  const contract: import("../../shared/src/state-delivery.ts").StateDeliveryContract = {
    version: 1,
    scope: "controlled-state-preview",
    native: {
      version: 1,
      mission: "test",
      mission_data_sha256: await missionStateDataHash(source.data),
      level_data_sha256: await missionStateDataHash(source.level),
      camera_elevation_deg: 35,
      scope: "map-art-and-listed-effects",
      background: frame,
      origin: [0, 0],
      elements: [
        {
          id: "target",
          source: { kind: "mission-target", index: 0, sha256: await missionStateDataHash(row) },
          active: false,
          frames: [frame, frame],
          initial_frame: frame,
          loop: false,
          display_position: [0, 0],
          sort_position: [0, 0],
          display_order: 0,
          creation_order: 0,
          polyline: [],
        },
      ],
    },
    families: [
      {
        id: "trap",
        element_ids: ["target"],
        background_ids: [],
        body_terminal_tick: 3,
        physical: { initial: [asset("initial")], applied: [asset("applied")] },
      },
    ],
  };
  const library = {
    getFileHandle: async () => ({
      getFile: async () => new File([new Uint8Array(bytes)], "frame.png"),
    }),
  } as unknown as FileSystemDirectoryHandle;
  let disposed = 0;
  const template = new THREE.Group();
  template.add(new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial()));
  const delivery = new StateDelivery(() => ({
    load: load ?? (async () => template),
    dispose() {
      disposed++;
    },
  }));
  Object.assign(viewport, { stateDelivery: delivery });
  return {
    viewport,
    publish,
    delivery,
    legacy,
    source,
    contract,
    library,
    disposals: () => disposed,
  };
}

test("delivered endpoints suppress legacy targets only after load and only in physical endpoint mode", async () => {
  const f = await deliveredFixture();
  assert.equal(await f.viewport.setStateDelivery(f.contract, f.library, f.source), true);
  assert.equal(f.legacy.visible, true);
  f.viewport.setDeliveredStateMode("physical-endpoint");
  assert.equal(f.legacy.visible, false);
  assert.equal(f.delivery.physical.visible, true);
  f.viewport.setEntitiesVisible(false);
  assert.equal(f.delivery.physical.visible, false);
  f.viewport.setEntitiesVisible(true);
  assert.equal(f.delivery.physical.visible, true);
  f.viewport.selectDeliveredEndpoint("trap", "applied");
  assert.equal(f.delivery.physical.children[1]!.visible, true);
  assert.throws(() => f.viewport.setNativeArtPlaying(true), /no transition playback/);
  f.viewport.setStatePresentationMode("physical");
  assert.equal(f.legacy.visible, true);
  assert.equal(f.delivery.physical.visible, false);
  f.viewport.activateDeliveredState("trap");
  f.viewport.seekDeliveredState("trap", 4);
  assert.equal(f.delivery.familyTick("trap"), 4);
  f.viewport.resetDeliveredState("trap");
  assert.equal(f.delivery.familyTick("trap"), undefined);
  f.viewport.clearStateDelivery();
  assert.equal(f.delivery.ready, false);
  assert.equal(f.disposals(), 1);
  f.viewport.dispose();
  assert.equal(f.disposals(), 1);
});

test("delivered status retires the previous family when a different contract loads", async () => {
  const f = await deliveredFixture();
  const absent = { ready: false, tick: undefined, playing: false };
  assert.deepEqual(f.viewport.deliveredStateStatus("trap"), absent);
  await f.viewport.setStateDelivery(f.contract, f.library, f.source);
  assert.equal(f.viewport.deliveredStateStatus("trap").ready, true);
  const replacement = structuredClone(f.contract);
  replacement.families[0]!.id = "replacement";
  await f.viewport.setStateDelivery(replacement, f.library, f.source);
  assert.deepEqual(f.viewport.deliveredStateStatus("trap"), absent);
  assert.equal(f.viewport.deliveredStateStatus("replacement").ready, true);
  assert.throws(() => f.delivery.familyTick("trap"), /missing family/);
  f.viewport.clearStateDelivery();
  assert.deepEqual(f.viewport.deliveredStateStatus("replacement"), absent);
  f.viewport.dispose();
});

test("mission replacement retires an in-flight delivered state and its late error", async () => {
  let reject!: (error: Error) => void, started!: () => void;
  const began = new Promise<void>((resolve) => (started = resolve));
  const f = await deliveredFixture(async () => {
    started();
    return new Promise((_resolve, fail) => (reject = fail));
  });
  const loading = f.viewport.setStateDelivery(f.contract, f.library, f.source);
  await began;
  assert.equal(f.legacy.visible, true);
  f.viewport.replaceEntities(null);
  reject(new Error("late resource failure"));
  assert.equal(await loading, false);
  assert.equal(f.delivery.ready, false);
  assert.equal(f.delivery.physical.children.length, 0);
  assert.equal(f.disposals(), 1);
  f.viewport.dispose();
});

async function staticDeliveredFixture(load?: () => Promise<THREE.Object3D>) {
  const f = await deliveredFixture(load);
  const asset = new THREE.Group();
  const part = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  part.userData.reveal_hide_when_applied = ["independent-patch"];
  asset.add(part);
  f.viewport.replaceMap(asset, null, new Map([["asset:timber:part", part]]));
  const document = documentFixture();
  document.groups = [];
  document.assetSources = [
    {
      id: "timber",
      model: "timber.glb",
      model_sha256: "b".repeat(64),
      descriptor: "timber.json",
      descriptor_sha256: "c".repeat(64),
    },
  ];
  document.objects = [
    {
      ...document.objects[0]!,
      id: "fence",
      node: "asset:timber:part",
      group: undefined,
      transform: { dx: 0, dy: 0, dz: 0, rot_deg: 0 },
    },
    {
      ...document.objects[0]!,
      id: "already-hidden",
      node: "asset:timber:part",
      group: undefined,
      hidden: true,
      transform: { dx: 40, dy: 0, dz: 0, rot_deg: 0 },
    },
  ];
  f.publish(document);
  f.contract.families[0]!.static_replacements = {
    initial: [],
    applied: [
      {
        object_id: "fence",
        node: "asset:timber:part",
        asset_id: "timber",
        model_sha256: "b".repeat(64),
        transform: { ...document.objects[0]!.transform },
      },
    ],
  };
  const parts = (
    f.viewport as unknown as { partViews: Map<string, { wrapper: THREE.Group; rot: THREE.Group }> }
  ).partViews;
  return { ...f, document, parts };
}

test("static replacement switches only the pinned endpoint and restores hidden/patch baselines", async () => {
  const f = await staticDeliveredFixture();
  const { document, parts } = f;
  await f.viewport.setStateDelivery(f.contract, f.library, f.source);
  f.viewport.setDeliveredStateMode("physical-endpoint");
  assert.equal(parts.get("fence")!.wrapper.visible, true);
  f.viewport.selectDeliveredEndpoint("trap", "applied");
  assert.equal(parts.get("fence")!.wrapper.visible, false);
  assert.equal(parts.get("already-hidden")!.wrapper.visible, false);
  f.viewport.setPatchRevealed("independent-patch", true);
  f.viewport.selectDeliveredEndpoint("trap", "initial");
  assert.equal(parts.get("fence")!.wrapper.visible, true);
  assert.equal(
    parts.get("fence")!.rot.children[0]!.visible,
    false,
    "independent patch visibility survives endpoint switching",
  );
  f.viewport.selectDeliveredEndpoint("trap", "applied");
  f.viewport.clearStateDelivery();
  assert.equal(parts.get("fence")!.wrapper.visible, true);
  assert.equal(parts.get("already-hidden")!.wrapper.visible, false);
  document.objects[0]!.transform.dx = 10;
  f.publish(document);
  await assert.rejects(
    f.viewport.setStateDelivery(f.contract, f.library, f.source),
    /displayed placement/,
  );
  assert.equal(parts.get("fence")!.wrapper.visible, true);
  f.viewport.dispose();
});

test("a placement edited during loading prevents atomic replacement and leaves its original visible", async () => {
  let resolve!: (asset: THREE.Object3D) => void, started!: () => void;
  const began = new Promise<void>((done) => {
    started = done;
  });
  let calls = 0;
  const f = await staticDeliveredFixture(async () => {
    if (calls++ === 0) {
      started();
      return new Promise<THREE.Object3D>((done) => {
        resolve = done;
      });
    }
    return new THREE.Group();
  });
  const loading = f.viewport.setStateDelivery(f.contract, f.library, f.source);
  await began;
  assert.equal(f.parts.get("fence")!.wrapper.visible, true);
  f.document.objects[0]!.transform.dx += 1;
  f.publish(f.document);
  resolve(new THREE.Group());
  await assert.rejects(loading, /displayed placement/);
  assert.equal(f.delivery.ready, false);
  assert.equal(f.delivery.physical.children.length, 0);
  assert.equal(f.parts.get("fence")!.wrapper.visible, true);
  assert.equal(f.parts.get("already-hidden")!.wrapper.visible, false);
  assert.equal(f.disposals(), 1);
  f.viewport.dispose();
});

test("native patch seeking uses one clock, rejects before mutation, and retires its focus", () => {
  const { viewport } = fixture();
  const calls: unknown[] = [];
  const internal = viewport as unknown as {
    nativePatchFocus?: string;
    nativeArt: {
      ready: boolean;
      seek(t: number): void;
      setPatchState(id: string, phase: string, tick: number): void;
    };
  };
  const art = internal.nativeArt;
  Object.defineProperty(art, "ready", { configurable: true, get: () => true });
  art.seek = (t) => calls.push(["seek", t]);
  art.setPatchState = (id, phase, tick) => calls.push([id, phase, tick]);
  internal.nativePatchFocus = "cover";
  viewport.seekNativePatch("cover", "forward", 5);
  viewport.seekNativePatch("cover", "initial", 0);
  assert.deepEqual(calls, [
    ["seek", 5],
    ["cover", "forward", 5],
    ["seek", 0],
    ["cover", "initial", 0],
  ]);
  assert.throws(() => viewport.seekNativePatch("wrong", "forward", 0), /not ready/);
  assert.throws(() => viewport.seekNativePatch("cover", "forward", -1), /Invalid/);
  assert.equal(calls.length, 4);
  viewport.clearNativeArtPresentation();
  assert.throws(() => viewport.seekNativePatch("cover", "initial"), /not ready/);
  viewport.dispose();
});

async function apertureDeliveredFixture() {
  const f = await deliveredFixture();
  const { missionStateDataHash } = await import("./mission-state-layer.ts");
  f.source.data.targets.push(structuredClone(f.source.data.targets[0]!));
  f.contract.native.mission_data_sha256 = await missionStateDataHash(f.source.data);
  f.contract.native.elements.push({
    ...structuredClone(f.contract.native.elements[0]!),
    id: "target-two",
    creation_order: 1,
    source: { ...f.contract.native.elements[0]!.source, index: 1 },
  });
  f.contract.families.push({
    ...structuredClone(f.contract.families[0]!),
    id: "trap-two",
    element_ids: ["target-two"],
  });
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(), new THREE.MeshBasicMaterial());
  f.viewport.replaceMap(new THREE.Group(), ground, new Map());
  await f.viewport.setStateDelivery(f.contract, f.library, f.source);
  const root = new THREE.Group();
  const parts = ["trap", "trap-two"].map((family) => {
    const cap = new THREE.Mesh(ground.geometry, ground.material);
    const parent = new THREE.Group(),
      initial = new THREE.Group(),
      applied = new THREE.Group();
    cap.userData.reveal_hide_when_applied = [family];
    initial.userData.reveal_hide_when_applied = [family];
    applied.userData.reveal_show_when_applied = [family];
    parent.add(initial, applied);
    root.add(cap, parent);
    return { family, cap, parent, initial, applied };
  });
  f.viewport.setStateAperturePreview({
    root,
    originalReceivers: [ground],
    bindings: parts.map((p) => ({
      family: p.family,
      mission: "test",
      patches: [p.family],
      endpointParent: p.parent,
    })),
  });
  return { ...f, root, ground, parts };
}

test("delivered aperture callbacks keep simultaneous endpoints and restore the selected cap on reset", async () => {
  const f = await apertureDeliveredFixture();
  f.viewport.setDeliveredStateMode("physical-endpoint");
  f.viewport.selectDeliveredEndpoint("trap", "applied");
  f.viewport.selectDeliveredEndpoint("trap-two", "applied");
  assert.equal(f.ground.visible, false);
  assert.equal(
    f.delivery.physical.visible,
    false,
    "exclusive endpoint copy must not duplicate apertures",
  );
  assert.ok(f.parts.every((p) => !p.cap.visible && p.applied.visible));
  f.viewport.resetDeliveredState("trap");
  assert.equal(f.parts[0]!.cap.visible, true);
  assert.equal(f.parts[1]!.cap.visible, false);
  assert.equal(f.parts[1]!.applied.visible, true);
  f.viewport.setEntitiesVisible(false);
  assert.equal(f.ground.visible, true);
  assert.equal(f.root.visible, false);
  f.viewport.setEntitiesVisible(true);
  assert.equal(f.ground.visible, false);
  assert.equal(f.parts[1]!.cap.visible, false);
  f.viewport.setStatePresentationMode("physical");
  assert.equal(f.ground.visible, true);
  f.viewport.dispose();
});

test("mission retirement restores aperture receivers and shared resources dispose once with the map", async () => {
  const f = await apertureDeliveredFixture();
  let disposed = 0;
  f.ground.geometry.addEventListener("dispose", () => disposed++);
  f.viewport.setDeliveredStateMode("physical-endpoint");
  f.viewport.selectDeliveredEndpoint("trap", "applied");
  f.viewport.replaceEntities(null);
  assert.equal(f.ground.visible, true);
  assert.equal(f.root.parent, null);
  assert.equal(disposed, 0, "clearing a preview must not dispose shared map textures/geometry");
  f.viewport.replaceMap(new THREE.Group(), null, new Map());
  assert.equal(disposed, 1);
  f.viewport.dispose();
  assert.equal(disposed, 1);
});

test("delivered projected textures receive sampling policy on load and display changes", async () => {
  const root = new THREE.Group();
  const material = new THREE.MeshStandardMaterial({
    map: new THREE.Texture(),
    emissiveMap: new THREE.Texture(),
    alphaTest: 0.5,
  });
  material.userData.export_complementary_binary_ownership = true;
  material.userData.export_rgb_sampling = "nearest-required";
  root.add(new THREE.Mesh(new THREE.PlaneGeometry(), material));
  const f = await deliveredFixture(async () => root);
  await f.viewport.setStateDelivery(f.contract, f.library, f.source);
  assert.equal(material.map!.magFilter, THREE.NearestFilter);
  assert.equal(material.emissiveMap!.magFilter, THREE.NearestFilter);
  f.viewport.setTextureDisplay(false, true);
  f.viewport.setTextureDisplay(true, true);
  assert.equal(material.map!.generateMipmaps, false);
  assert.equal(material.emissiveMap!.minFilter, THREE.NearestFilter);
  f.viewport.dispose();
});

test("aperture invalidation uses the incoming revision before reactive bindings publish it", async () => {
  const f = await apertureDeliveredFixture();
  const transform = { dx: 0, dy: 0, dz: 0, rot_deg: 0 };
  const source = {
    id: "bank",
    role: "ground" as const,
    model: "bank.glb",
    model_scene: "bank",
    model_sha256: "a".repeat(64),
    descriptor_sha256: "b".repeat(64),
    resources: [],
  };
  const document = {
    version: 1,
    map: "test",
    size: null,
    camera: { kind: "oblique-orthographic", elevation_deg: 35 },
    sceneAssets: [source],
    groups: [{ id: "bank", transform }],
    objects: [],
  } as Level3D;
  f.publish(document);
  const manifest: import("./state-aperture-loader.ts").StateApertureManifest = {
    version: 1,
    map: "test",
    receivers: [
      {
        asset: "bank",
        group: "bank",
        model_sha256: source.model_sha256,
        descriptor_sha256: source.descriptor_sha256,
        placement: transform,
        parts: [],
        replacement: source,
      },
    ],
    endpoints: { initial: source, applied: source },
    sites: [{ id: "site", patches: ["patch"], endpoint_position: [0, 0, 0] }],
    controls: [{ id: "patch", mission: "test", family: "trap", patches: ["patch"], site: "site" }],
  };
  const errors: string[] = [];
  Object.assign(f.viewport, { apertureManifest: manifest });
  const bindings = (f.viewport as unknown as { bindings: { onError?: (error: string) => void } })
    .bindings;
  bindings.onError = (error) => errors.push(error);
  f.viewport.setDeliveredStateMode("physical-endpoint");
  assert.equal(f.ground.visible, false);
  const changed = structuredClone(document);
  changed.groups[0]!.transform.dx = 1;
  f.publish(changed, false, true);
  assert.equal(
    f.delivery.ready,
    false,
    "incoming receiver edit must retire delivery even while bindings still expose the old document",
  );
  assert.equal(f.ground.visible, true);
  assert.equal(f.root.parent, null);
  assert.match(errors[0] ?? "", /Aperture receiver placement changed/);
  f.viewport.dispose();
});

test("physical loop static parts restore on native view and retire on incoming placement edits", async () => {
  const f = await staticDeliveredFixture();
  const internals = f.viewport as unknown as {
    loopClocks: { ready: boolean };
    loopStaticReplacements: unknown;
    loopPhysicalVisible: boolean;
  };
  Object.defineProperty(internals.loopClocks, "ready", { configurable: true, get: () => true });
  internals.loopStaticReplacements = structuredClone(
    f.contract.families[0]!.static_replacements!.applied,
  );
  internals.loopPhysicalVisible = true;
  f.publish(f.document);
  assert.equal(f.parts.get("fence")!.wrapper.visible, false);
  internals.loopPhysicalVisible = false;
  f.publish(f.document);
  assert.equal(f.parts.get("fence")!.wrapper.visible, true);
  assert.equal(f.parts.get("already-hidden")!.wrapper.visible, false);
  internals.loopPhysicalVisible = true;
  f.publish(f.document);
  assert.equal(f.parts.get("fence")!.wrapper.visible, false);
  const changed = structuredClone(f.document);
  changed.objects[0]!.transform.dx++;
  f.publish(changed, false, true);
  assert.equal(internals.loopStaticReplacements, undefined);
  assert.equal(f.parts.get("fence")!.wrapper.visible, true);
  delete (internals.loopClocks as { ready?: boolean }).ready;
  f.viewport.dispose();
});

test("source cover uses the existing placed roof control, with no second patch UI or clock", async () => {
  const { sourceCoverFixture } = await import("./source-cover-visibility.fixture.ts");
  const { c, source, cover, reader, document: example } = await sourceCoverFixture();
  const ref = example.assetSources[0],
    placed = example.groups[0];
  const f = fixture(),
    d = documentFixture();
  d.groups = [placed];
  d.assetSources = [ref];
  d.objects[0]!.group = placed.id;
  d.objects[0]!.node = "asset:" + ref.id + ":roof";
  const roof = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
  roof.name = "actual-controlled-roof";
  roof.userData.reveal_hide_when_applied = ["appearance-2"];
  f.viewport.replaceMap(new THREE.Group(), null, new Map([[d.objects[0]!.node, roof]]));
  f.publish(d);
  const internal = f.viewport as any;
  await internal.loopClocks.set(c.native, c.physical, source, [cover]);
  await internal.nativeArt.set(c.native, source, reader);
  internal.loopFocus = "animation-000";
  internal.loopCoverVisibility = [cover];
  const samples: any[] = [];
  internal.loopClocks.attachPhysical(
    cover.physical_target_id,
    {
      internallyPlaying: () => false,
      sampleExternalTick: (tick: number, visible: boolean) => samples.push({ tick, visible }),
    },
    internal.loopClocks.physicalToken(cover.physical_target_id),
  );
  internal.loopClocks.seekPhysical(cover.physical_target_id, 9);
  const shown = internal.objectsRoot.getObjectByName("actual-controlled-roof");
  assert.ok(shown);
  assert.equal(shown.visible, true);
  f.viewport.setPatchRevealed("patch-002", false);
  const coveredPixels = internal.nativeArt.pixels().data.slice();
  f.viewport.setPatchRevealed("patch-002", true);
  assert.equal(shown.visible, false);
  assert.notDeepEqual(internal.nativeArt.loopDrawSnapshot().background.data, coveredPixels);
  assert.deepEqual(samples.at(-1), { tick: 9, visible: true });
  assert.equal(internal.nativeArt.loopDrawSnapshot().draws.length, 1);
  f.viewport.setPatchRevealed("patch-002", false);
  assert.equal(shown.visible, true);
  assert.deepEqual(samples.at(-1), { tick: 9, visible: false });
  assert.equal(internal.nativeArt.loopDrawSnapshot().draws.length, 0);
  assert.deepEqual(internal.nativeArt.pixels().data, coveredPixels);
  f.viewport.setPatchRevealed("patch-001", true);
  assert.notDeepEqual(internal.nativeArt.pixels().data, coveredPixels);
  assert.equal(shown.visible, true);
  f.viewport.clearMap();
  assert.equal(internal.loopClocks.ready, false);
  f.viewport.dispose();
});

test("disabling actor preview retains the selected physical source-camera composition", () => {
  const { viewport } = fixture();
  const internal = viewport as unknown as {
    nativeArt: { ready: boolean };
    nativeSurface:
      | { setActorPreview(value: boolean): void; update(value: unknown): void }
      | undefined;
  };
  const native = internal.nativeArt;
  const composite = { width: 1, height: 1, data: new Uint8Array([1, 2, 3, 255]) };
  let shown: unknown, actorFlag: boolean | undefined;
  const sample = viewport.nativePreviewPixels;
  viewport.nativePreviewPixels = () => composite;
  internal.nativeArt = { ready: true };
  internal.nativeSurface = {
    setActorPreview(value) {
      actorFlag = value;
    },
    update(value) {
      shown = value;
    },
  };
  viewport.clearNativeActorPreview();
  assert.equal(actorFlag, false);
  assert.equal(shown, composite);
  internal.nativeArt = native;
  internal.nativeSurface = undefined;
  viewport.nativePreviewPixels = sample;
  viewport.dispose();
});

test("native loop viewport passes explicit immutable startup context through the production loader", async () => {
  const f = await deliveredFixture();
  const { missionStateDataHash } = await import("./mission-state-layer.ts");
  const native = f.contract.native;
  const target = structuredClone((f.source.data.targets as object[])[0]!);
  (f.source.data.targets as object[]).push(target);
  Object.assign(f.source.data, {
    mission_patches: [],
    civilians: [],
    pcs_to_rescue: [],
    soldiers: [],
    element_chunk_order: ["Patch", "Element", "Bonus", "Scroll", "Mobile"],
    element_group_order: ["Animal", "BeamMe", "Civilian", "PcToRescue", "Soldier", "Target"],
  });
  Object.assign(f.source.level, { element_chunk_order: ["Animation", "Patch"] });
  native.mission_data_sha256 = await missionStateDataHash(f.source.data);
  native.level_data_sha256 = await missionStateDataHash(f.source.level);
  native.elements.push({
    ...structuredClone(native.elements[0]!),
    id: "loop",
    active: true,
    loop: true,
    creation_order: 1,
    source: { kind: "mission-target", index: 1, sha256: await missionStateDataHash(target) },
  });
  const contract: import("../../shared/src/state-delivery.ts").NativeLoopPreviewContract = {
    version: 1,
    scope: "controlled-native-loop-preview",
    native,
    focus_element_id: "loop",
    initial_context: "immutable-source-initial",
  };
  assert.equal(await f.viewport.setNativeLoopPresentation(contract, f.library, f.source), true);
  const art = (
    f.viewport as unknown as {
      nativeArt: import("./native-state-presentation.ts").NativeStatePresentation;
    }
  ).nativeArt;
  art.seek(40, "loop");
  const idle = art.loopDrawSnapshot().draws.find((row) => row.element.id === "target")!;
  assert.equal(idle.sourceTick, 0);
  assert.equal(idle.sourceActive, false);
  assert.throws(() => art.setElementState("target", true), /Immutable/);
  f.viewport.clearNativeArtPresentation();
  assert.equal(art.ready, false);
  f.viewport.dispose();
});

test("candidate GPU preparation uses final display sampling and cancels on viewport disposal", async () => {
  const { viewport } = fixture();
  const texture = new THREE.Texture();
  const asset = new THREE.Mesh(
    new THREE.BoxGeometry(),
    new THREE.MeshBasicMaterial({ map: texture }),
  );
  let uploads = 0,
    resourceDisposals = 0;
  texture.addEventListener("dispose", () => resourceDisposals++);
  const renderer = {
    capabilities: { getMaxAnisotropy: () => 4 },
    initTexture: (value: THREE.Texture) => {
      uploads++;
      assert.equal(value, texture);
      assert.equal(value.magFilter, THREE.NearestFilter);
      setTimeout(() => viewport.dispose(), 0);
    },
    dispose() {},
    forceContextLoss() {},
    domElement: { remove() {} },
  };
  (viewport as unknown as { renderer: unknown }).renderer = renderer;
  viewport.setTextureDisplay(false, true);
  await assert.rejects(
    viewport.prepareMapTextures(
      asset,
      null,
      new Map(),
      new AbortController().signal,
      () => true,
      () => {},
    ),
    { name: "AbortError" },
  );
  assert.equal(uploads, 1);
  // The detached candidate is still owned by the load, never by the disposed viewport.
  assert.equal(resourceDisposals, 0);
  texture.dispose();
  asset.geometry.dispose();
  asset.material.dispose();
  assert.equal(resourceDisposals, 1);
});

test("target clip motion shows native artwork until its start tick and links its gameplay transition", async () => {
  const boulder = () => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
    mesh.name = "boulder";
    return mesh;
  };
  const applied = new THREE.Group();
  applied.add(boulder());
  const animated = new THREE.Group();
  animated.add(boulder());
  animated.animations = [
    new THREE.AnimationClip("fall", -1, [
      new THREE.VectorKeyframeTrack("boulder.position", [0, 9 / 25], [5, 0, 0, 0, 0, 0]),
    ]),
  ];
  const f = await deliveredFixture((async (binding: { id: string }) =>
    binding.id === "clip" ? animated : applied) as unknown as () => Promise<THREE.Object3D>);
  const { missionStateDataHash } = await import("./mission-state-layer.ts");
  const native = f.contract.native;
  const element = native.elements[0]!;
  element.frames = [0, 1, 2, 3].map(() => ({ ...element.frames[0]! }));
  const patchRow = {
    integrate_in_background: true,
    definitive: true,
    start_animation_valid: false,
    transition_animation_valid: true,
    end_animation_valid: false,
    element_fx: {
      sprite: { position_x: 0, position_y: 0, elevation: 0, profile_name: "receiver" },
      active: true,
      display_polyline: [],
    },
  };
  (f.source.data as { mission_patches?: unknown[] }).mission_patches = [patchRow];
  native.mission_data_sha256 = await missionStateDataHash(f.source.data);
  native.background_states = [
    {
      id: "receiver",
      source: { kind: "mission-patch", index: 0, sha256: await missionStateDataHash(patchRow) },
      display_position: [0, 0],
      restore_bounds: [0, 0, 1, 1],
      definitive: true,
      initial: [],
      transition: [element.frames[0]!],
      final: [],
      initial_loop: false,
      final_loop: false,
    },
  ];
  const family = f.contract.families[0]!;
  const link = "west/west/movement-change-6";
  Object.assign(family, {
    body_terminal_tick: 9,
    background_ids: ["receiver"],
    gameplay_transition_ids: [link],
  });
  family.physical.motion = {
    kind: "native-element-clip",
    element_id: "target",
    source_motion_sha256: "b".repeat(64),
    start_frame: 2,
    binding: { ...(family.physical.applied as never[])[0]!, id: "clip", model: "clip.glb" },
    clip: "fall",
    duration_ticks: 3,
  };
  let opened = 0,
    closed = 0;
  const internal = f.viewport as unknown as {
    nativeSurface: unknown;
    openNativeSurface(): void;
    adoptCompiledGameplay(document: unknown, compiled: unknown): void;
  };
  internal.openNativeSurface = () => {
    opened++;
    internal.nativeSurface = { update() {}, dispose: () => closed++, setActorPreview() {} };
  };
  assert.equal(await f.viewport.setStateDelivery(f.contract, f.library, f.source), true);
  assert.deepEqual(f.viewport.deliveredGameplayStatus(), {
    transitions: [link],
    endpoint: "none",
    verified: false,
    error: "Gameplay link unverified: export the current map to compile its transitions",
  });
  f.viewport.setDeliveredStateMode("physical-motion");
  assert.equal(opened, 0);
  assert.equal(f.legacy.visible, false);
  assert.equal(f.viewport.deliveredStateStatus("trap").handoff, "physical");
  f.viewport.seekDeliveredState("trap", 3);
  assert.equal(opened, 1);
  assert.equal(f.viewport.deliveredStateStatus("trap").handoff, "native");
  // The source target is not suppressed while it still draws its own frames.
  assert.equal(f.legacy.visible, true);
  f.viewport.seekDeliveredState("trap", 5);
  assert.equal(opened, 1);
  f.viewport.seekDeliveredState("trap", 6);
  assert.equal(closed, 1);
  assert.equal(f.viewport.deliveredStateStatus("trap").handoff, "physical");
  assert.equal(f.legacy.visible, false);
  assert.equal(f.delivery.physical.children[2]!.visible, true);
  const compiled = (definitive: boolean, warnings: string[] = []) => ({
    descriptor: {
      asset_geometry: {
        movement_transitions: [{ id: link, definitive, initial_sight: [0] }],
        sight_obstacles: [{ points: [0, 1, 2].map((x) => ({ x, y: x, z_bottom: 0, z_top: 10 })) }],
      },
    },
    warnings,
  });
  internal.adoptCompiledGameplay(null, compiled(true));
  assert.deepEqual(f.viewport.deliveredGameplayStatus(), {
    transitions: [link],
    endpoint: "none",
    verified: true,
  });
  // A visual seek has no authority to assert a receiver's obstacle state.
  await f.viewport.setStateDelivery(f.contract, f.library, f.source);
  f.viewport.setDeliveredStateMode("physical-motion");
  let sequence = 0;
  const sample = (samples: import("../../shared/src/state-event-clocks.ts").StateClockSample[]) =>
    f.delivery.sampleSourceState({
      mission: native.mission,
      mission_data_sha256: native.mission_data_sha256,
      level_data_sha256: native.level_data_sha256,
      sequence: sequence++,
      simulation_tick: sequence,
      samples,
    });
  const receiver = (phase: "initial" | "forward" | "applied") =>
    sample([
      {
        kind: "background",
        id: "receiver",
        source: native.background_states![0]!.source,
        phase,
        tick: 0,
      },
    ]);
  const owner = (tick: number) =>
    sample([
      {
        kind: "element",
        id: element.id,
        source: element.source,
        active: true,
        tick,
      },
    ]);
  receiver("initial");
  owner(3);
  assert.equal(f.viewport.deliveredGameplayStatus().endpoint, "initial");
  assert.equal(f.delivery.elementClipPhase, "native");
  receiver("forward");
  owner(7);
  assert.equal(f.viewport.deliveredGameplayStatus().endpoint, "initial");
  assert.equal(f.delivery.elementClipPhase, "physical");
  receiver("applied");
  assert.equal(f.viewport.deliveredGameplayStatus().endpoint, "applied");
  owner(0);
  assert.equal(f.viewport.deliveredGameplayStatus().endpoint, "applied");
  receiver("initial");
  assert.equal(f.viewport.deliveredGameplayStatus().endpoint, "initial");
  internal.adoptCompiledGameplay(null, compiled(false));
  assert.match(f.viewport.deliveredGameplayStatus().error!, /permanence/);
  internal.adoptCompiledGameplay(
    null,
    compiled(true, [`Transition ${link}: control omitted; retained its initial state; x`]),
  );
  assert.match(f.viewport.deliveredGameplayStatus().error!, /omitted/);
  f.viewport.clearStateDelivery();
  assert.deepEqual(f.viewport.deliveredGameplayStatus(), {
    transitions: [],
    endpoint: "none",
    verified: false,
  });
  f.viewport.dispose();
});

test("selection tint owns temporary clones and restores exact textured source materials", () => {
  const { viewport, publish } = fixture();
  const texture = new THREE.Texture();
  const materials = [
    new THREE.MeshStandardMaterial({
      color: 0,
      emissive: 0xffffff,
      emissiveMap: texture,
      metalness: 1,
      roughness: 1,
      side: THREE.DoubleSide,
    }),
    new THREE.MeshBasicMaterial({ color: 0xffffff, map: texture, side: THREE.DoubleSide }),
  ];
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), materials);
  const source = new THREE.Group();
  source.add(mesh);
  viewport.replaceMap(source, null, new Map([["building-000", mesh]]));
  publish(documentFixture());
  const internals = viewport as unknown as {
    partViews: Map<string, { meshes: THREE.Mesh[] }>;
    tinted: Map<THREE.Mesh, THREE.Material | THREE.Material[]>;
  };
  const placed = internals.partViews.get("part")!.meshes[0]!;
  const original = placed.material;
  let sourceDisposals = 0;
  for (const material of materials) material.addEventListener("dispose", () => sourceDisposals++);
  try {
    for (let i = 0; i < 2; i++) {
      viewport.select({ kind: "group", id: "house" });
      assert.equal(internals.tinted.get(placed), original);
      const highlighted = placed.material as typeof materials;
      assert.notEqual(highlighted, original);
      for (const material of highlighted)
        assert.deepEqual(material.color.toArray(), new THREE.Color(0xffd27a).toArray());
      assert.deepEqual(materials[0]!.color.toArray(), [0, 0, 0]);
      assert.deepEqual(materials[1]!.color.toArray(), [1, 1, 1]);
      assert.equal((highlighted[0] as THREE.MeshStandardMaterial).emissiveMap, texture);
      assert.equal((highlighted[1] as THREE.MeshBasicMaterial).map, texture);
      viewport.select(null);
      assert.equal(placed.material, original);
      assert.equal(internals.tinted.size, 0);
      assert.equal(sourceDisposals, 0);
    }
  } finally {
    viewport.dispose();
  }
});

test("map bake omits selection tint while preserving the published editor selection", () => {
  const { viewport, publish, selection } = fixture();
  const material = new THREE.MeshBasicMaterial({ color: 0xffffff });
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), material);
  const source = new THREE.Group();
  source.add(mesh);
  viewport.replaceMap(source, null, new Map([["building-000", mesh]]));
  const document = documentFixture();
  publish(document);
  const internals = viewport as unknown as {
    partViews: Map<string, { meshes: THREE.Mesh[] }>;
    prepareMapBake(document: Level3D): { root: THREE.Group };
  };
  const placed = internals.partViews.get("part")!.meshes[0]!;
  viewport.select({ kind: "group", id: "house" });
  const highlighted = placed.material;
  try {
    const { root } = internals.prepareMapBake(document);
    const baked: THREE.Mesh[] = [];
    root.traverse((node) => {
      if (node instanceof THREE.Mesh) baked.push(node);
    });
    assert.equal(baked.length, 1);
    assert.equal(baked[0]!.material, material);
    assert.deepEqual(material.color.toArray(), [1, 1, 1]);
    assert.equal(placed.material, highlighted);
    assert.deepEqual(selection(), { kind: "group", id: "house" });
    viewport.select(null);
    assert.equal(placed.material, material);
  } finally {
    viewport.dispose();
  }
});

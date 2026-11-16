import * as THREE from "three";
import { DEFAULT_LIGHTING, sceneToMap, type MapCamera } from "@rle/shared";
import { stableOpaqueSort } from "./render-order.ts";
import { bakeTextureDisplay, syncBakeLighting, type BakeAppearance } from "./bake-appearance.ts";
import { TextureDisplay } from "./texture-display.ts";
import { inheritCompactFoliageMaterial } from "./compact-foliage.ts";
import { SunLighting } from "./sun-lighting.ts";
import { PatchDisplay } from "./patch-display.ts";
import { validateBakeBounds, type BakeBounds, type BakePixels } from "./map-compile.ts";
import type { GameplayAssetDescriptor } from "../../shared/src/asset-gameplay.ts";

export interface BakeProgress {
  stage: string;
  completed: number;
  total: number;
}

/** Let progress paint and pending input run before borrowing the GPU again. */
export const yieldBakeFrame = () =>
  new Promise<void>((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));

export function maskOcclusionObjects(
  document: import("@rle/shared").Level3D,
  assets?: ReadonlyMap<string, GameplayAssetDescriptor>,
): Set<string> {
  return new Set(
    document.objects
      .filter((part) => {
        const match = /^asset:([^:]+):(.+)$/.exec(part.node);
        return match && assets?.get(match[1]!)?.gameplay?.maskOcclusionNodes?.includes(match[2]!);
      })
      .map((part) => part.id),
  );
}

/** Omit only explicitly mask-owned parts; underlying meshes still write depth. */
export function withDepthOcclusion<T>(
  root: THREE.Object3D,
  excluded: ReadonlySet<string>,
  render: () => T,
): T {
  const restore = hideDepthOcclusion(root, excluded);
  try {
    return render();
  } finally {
    restore();
  }
}

function hideDepthOcclusion(root: THREE.Object3D, excluded: ReadonlySet<string>) {
  const hidden: THREE.Object3D[] = [];
  root.traverse((node) => {
    if (node.visible && excluded.has(node.userData.map_bake_object_id)) {
      hidden.push(node);
      node.visible = false;
    }
  });
  return () => {
    for (const node of hidden) node.visible = true;
  };
}

/** Sources are in the editor's Z-up map frame. Copy the full hierarchy so applied
 * states can reveal hidden meshes. Geometry/textures are borrowed during rendering. */
export function bakeScene(
  roots: THREE.Object3D[],
  appliedPatches: ReadonlySet<string> = new Set(),
): THREE.Group {
  const scene = new THREE.Group();
  const display = new PatchDisplay();
  for (const patch of appliedPatches) display.set(patch, true);
  for (const source of roots) {
    const clone = source.clone(true);
    // Export state is explicit and independent of viewport preview switches.
    display.apply(clone);
    scene.add(clone);
  }
  return scene;
}

export function contentBakeBounds(
  root: THREE.Object3D,
  camera: MapCamera,
  includeAppearanceStates = false,
): BakeBounds {
  root.updateMatrixWorld(true);
  const bounds = new THREE.Box2();
  function visit(node: THREE.Object3D) {
    const controlled =
      includeAppearanceStates &&
      ["reveal_material_patch", "reveal_hide_when_applied", "reveal_show_when_applied"].some(
        (key) => node.userData[key] !== undefined,
      );
    if (!node.visible && !controlled) return;
    if (node instanceof THREE.Mesh) {
      const positions = node.geometry.getAttribute("position");
      for (let i = 0; i < positions.count; i++) {
        const point = new THREE.Vector3()
          .fromBufferAttribute(positions, i)
          .applyMatrix4(node.matrixWorld);
        bounds.expandByPoint(new THREE.Vector2(...sceneToMap(camera, point.toArray())));
      }
    }
    for (const child of node.children) visit(child);
  }
  visit(root);
  if (bounds.isEmpty()) throw new Error("Add visible geometry before exporting a map.");
  return validateBakeBounds([
    bounds.min.x,
    bounds.min.y,
    bounds.max.x - bounds.min.x,
    bounds.max.y - bounds.min.y,
  ]);
}

function depthMaterial(source: THREE.Material, camera: MapCamera, bounds: BakeBounds) {
  if (
    !(
      source instanceof THREE.MeshBasicMaterial ||
      source instanceof THREE.MeshLambertMaterial ||
      source instanceof THREE.MeshStandardMaterial
    )
  )
    throw new Error(
      `Cannot compile depth for material ${source.name || source.type}. Expected a map or terrain material.`,
    );
  const material = source.clone();
  // Clones drop shader hooks; compact leaves need theirs for the atlas charts and the cutout.
  inheritCompactFoliageMaterial(source, material);
  if (source.userData.terrainMaterialBlend) {
    material.onBeforeCompile = (shader, renderer) => source.onBeforeCompile(shader, renderer);
    material.customProgramCacheKey = () => source.customProgramCacheKey();
  }
  // Preserve physical alpha coverage, but never blend encoded depth bytes.
  material.transparent = false;
  material.blending = THREE.NoBlending;
  material.depthWrite = true;
  material.alphaTest = Math.max(source.alphaTest, 0.5);
  material.toneMapped = false;
  const display = new TextureDisplay();
  display.material(material);
  const prepare = material.onBeforeCompile.bind(material);
  material.onBeforeCompile = (shader, renderer) => {
    prepare(shader, renderer);
    shader.uniforms.bakeSin = { value: Math.sin((camera.elevation_deg * Math.PI) / 180) };
    shader.uniforms.bakeOriginY = { value: bounds[1] };
    shader.uniforms.bakeHeight = { value: bounds[3] };
    shader.vertexShader =
      "varying float bakeGroundY;\nuniform float bakeSin;\n" + shader.vertexShader;
    shader.vertexShader = shader.vertexShader.replace(
      "#include <project_vertex>",
      // Instanced meshes place each instance in the vertex shader; the ground row must follow it.
      "#include <project_vertex>\n#ifdef USE_INSTANCING\nbakeGroundY = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).z * bakeSin;\n#else\nbakeGroundY = (modelMatrix * vec4(transformed, 1.0)).z * bakeSin;\n#endif",
    );
    shader.fragmentShader =
      "varying float bakeGroundY;\nuniform float bakeOriginY;\nuniform float bakeHeight;\n" +
      shader.fragmentShader;
    const end = shader.fragmentShader.lastIndexOf("}");
    shader.fragmentShader =
      shader.fragmentShader.slice(0, end) +
      `
      float encoded = floor(clamp((bakeGroundY - bakeOriginY) / bakeHeight, 0.0, 1.0) * 65535.0 + 0.5);
      gl_FragColor = vec4(floor(encoded / 256.0) / 255.0, mod(encoded, 256.0) / 255.0, 0.0, 1.0);
    }`;
  };
  material.customProgramCacheKey = () =>
    "map-bake-ground-depth-v1:" + JSON.stringify(source.userData);
  return material;
}

/** Both drivers share the same tile pipeline and guaranteed GPU resource cleanup. */
function* mapBakeTiles(
  root: THREE.Group,
  cameraModel: MapCamera,
  bounds: BakeBounds,
  lighting?: import("@rle/shared").Level3D["lighting"],
  ground?: THREE.Object3D | null,
  depthExcludedObjects: ReadonlySet<string> = new Set(),
  tileLimit = 1024,
  region?: BakeBounds,
  transparentCutout = false,
  appearance: BakeAppearance = "map",
): Generator<BakeProgress, BakePixels> {
  const [, , width, height] = validateBakeBounds(bounds);
  const [regionX, regionY, outputWidth, outputHeight] = region ?? [0, 0, width, height];
  if (
    ![regionX, regionY, outputWidth, outputHeight].every(Number.isSafeInteger) ||
    regionX < 0 ||
    regionY < 0 ||
    outputWidth <= 0 ||
    outputHeight <= 0 ||
    regionX + outputWidth > width ||
    regionY + outputHeight > height
  )
    throw new Error("Bake region must be an integer rectangle inside the export frame");
  const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: transparentCutout });
  renderer.setPixelRatio(1);
  renderer.setOpaqueSort(stableOpaqueSort);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.debug.onShaderError = (gl, program) => {
    throw new Error(`Map bake shader failed: ${gl.getProgramInfoLog(program)}`);
  };
  const scene = new THREE.Scene();
  scene.background = transparentCutout ? null : new THREE.Color(0);
  renderer.setClearColor(0, transparentCutout ? 0 : 1);
  const frame = new THREE.Group();
  frame.quaternion.set(-Math.SQRT1_2, 0, 0, Math.SQRT1_2);
  const parent = root.parent;
  const siblingIndex = parent?.children.indexOf(root);
  frame.add(root);
  scene.add(frame);
  const sunlight = new SunLighting();
  frame.add(sunlight.root);
  const materials = new Set<THREE.Material>();
  const original = new Map<THREE.Mesh, THREE.Material | THREE.Material[]>();
  const colorMaterials = new Map<THREE.Material, THREE.Material>();
  const display = bakeTextureDisplay(appearance);
  try {
    root.traverseVisible((node) => {
      if (!(node instanceof THREE.Mesh)) return;
      const copy = (source: THREE.Material) => {
        const cached = colorMaterials.get(source);
        if (cached) return cached;
        const material = source.clone();
        inheritCompactFoliageMaterial(source, material);
        if (source.userData.terrainMaterialBlend) {
          material.onBeforeCompile = (shader, renderer) => source.onBeforeCompile(shader, renderer);
          material.customProgramCacheKey = () => source.customProgramCacheKey();
        }
        display.material(material);
        materials.add(material);
        colorMaterials.set(source, material);
        return material;
      };
      original.set(node, node.material);
      node.material = Array.isArray(node.material) ? node.material.map(copy) : copy(node.material);
    });
    scene.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(root);
    if (box.isEmpty()) throw new Error("The map has no renderable geometry.");
    sunlight.setGround(ground ?? null);
    syncBakeLighting(sunlight, appearance, lighting, [root], box);
    renderer.shadowMap.enabled =
      appearance === "map" && (lighting?.enabled ?? DEFAULT_LIGHTING.enabled);
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    // Every tile sees the same scene and full-map light camera; rebuild once per appearance.
    renderer.shadowMap.autoUpdate = false;
    renderer.shadowMap.needsUpdate = true;
    const angle = (cameraModel.elevation_deg * Math.PI) / 180;
    const center = new THREE.Vector3(
      bounds[0] + width / 2,
      0,
      (bounds[1] + height / 2) / Math.sin(angle),
    );
    const distance =
      box.getSize(new THREE.Vector3()).length() +
      center.distanceTo(box.getCenter(new THREE.Vector3())) +
      1000;
    const camera = new THREE.OrthographicCamera(
      -width / 2,
      width / 2,
      height / 2,
      -height / 2,
      0.1,
      distance * 3,
    );
    camera.position
      .copy(center)
      .add(new THREE.Vector3(0, Math.sin(angle), Math.cos(angle)).multiplyScalar(distance));
    camera.lookAt(center);
    camera.updateMatrixWorld(true);
    const tile = Math.min(tileLimit, renderer.capabilities.maxTextureSize);
    const color = new Uint8Array(outputWidth * outputHeight * 4),
      depth = new Uint16Array(outputWidth * outputHeight);
    const startX = Math.floor(regionX / tile) * tile;
    const startY = Math.floor(regionY / tile) * tile;
    const endX = regionX + outputWidth;
    const endY = regionY + outputHeight;
    const total = Math.ceil((endX - startX) / tile) * Math.ceil((endY - startY) / tile) * 2;
    let completed = 0;
    const renderPass = function* (isDepth: boolean): Generator<BakeProgress> {
      for (let y = startY; y < endY; y += tile)
        for (let x = startX; x < endX; x += tile) {
          const w = Math.min(tile, width - x),
            h = Math.min(tile, height - y);
          const target = new THREE.WebGLRenderTarget(w, h, {
            depthBuffer: true,
            colorSpace: isDepth ? THREE.NoColorSpace : THREE.SRGBColorSpace,
          });
          try {
            // Preserve tile boundaries too: shifting them can change edge rasterization.
            camera.setViewOffset(width, height, x, y, w, h);
            renderer.setRenderTarget(target);
            renderer.render(scene, camera);
            const bytes = new Uint8Array(w * h * 4);
            renderer.readRenderTargetPixels(target, 0, 0, w, h, bytes);
            if (renderer.getContext().isContextLost())
              throw new Error(
                "The GPU context was lost while compiling. Try a smaller export frame.",
              );
            const left = Math.max(x, regionX);
            const copiedWidth = Math.min(x + w, endX) - left;
            for (let row = Math.max(y, regionY); row < Math.min(y + h, endY); row++) {
              const source = ((h - (row - y) - 1) * w + left - x) * 4,
                dest = (row - regionY) * outputWidth + left - regionX;
              if (!isDepth) color.set(bytes.subarray(source, source + copiedWidth * 4), dest * 4);
              else
                for (let column = 0; column < copiedWidth; column++)
                  depth[dest + column] =
                    bytes[source + column * 4]! * 256 + bytes[source + column * 4 + 1]!;
            }
          } finally {
            target.dispose();
          }
          yield {
            stage: isDepth ? "Rendering depth" : "Rendering color",
            completed: ++completed,
            total,
          };
        }
    };
    yield* renderPass(false);
    sunlight.root.visible = false;
    renderer.shadowMap.enabled = false;
    const depthMaterials = new Map<THREE.Material, THREE.Material>();
    for (const node of original.keys()) {
      const source = node.material;
      const convert = (material: THREE.Material) => {
        const cached = depthMaterials.get(material);
        if (cached) return cached;
        const depth = depthMaterial(material, cameraModel, bounds);
        materials.add(depth);
        depthMaterials.set(material, depth);
        return depth;
      };
      node.material = Array.isArray(source) ? source.map(convert) : convert(source);
    }
    const restoreVisibility = hideDepthOcclusion(root, depthExcludedObjects);
    try {
      yield* renderPass(true);
    } finally {
      restoreVisibility();
    }
    if (transparentCutout) {
      for (let i = 0; i < depth.length; i++) {
        const alpha = color[i * 4 + 3]!;
        if (alpha !== 0 && alpha !== 255)
          throw new Error("Native physical frames require binary cutout alpha.");
        if (!alpha) {
          color.fill(0, i * 4, i * 4 + 4);
          depth[i] = 0;
        }
      }
    }
    return { color, depth };
  } finally {
    sunlight.dispose();
    for (const [node, material] of original) node.material = material;
    for (const material of materials) material.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
    root.removeFromParent();
    if (parent && siblingIndex !== undefined) {
      parent.add(root);
      parent.children.splice(parent.children.indexOf(root), 1);
      parent.children.splice(siblingIndex, 0, root);
    }
  }
}

/** Synchronous driver for callers that already own the uninterrupted render lifetime. */
export function renderMapBake(...args: Parameters<typeof mapBakeTiles>): BakePixels {
  const tiles = mapBakeTiles(...args);
  let result = tiles.next();
  while (!result.done) result = tiles.next();
  return result.value;
}

/** Render a bounded tile at a time so progress updates and cancellation can run. */
export async function renderMapBakeAsync(
  root: THREE.Group,
  cameraModel: MapCamera,
  bounds: BakeBounds,
  lighting?: import("@rle/shared").Level3D["lighting"],
  ground?: THREE.Object3D | null,
  depthExcludedObjects: ReadonlySet<string> = new Set(),
  progress: (progress: BakeProgress) => void = () => {},
  checkCurrent: () => void = () => {},
  region?: BakeBounds,
  transparentCutout = false,
  appearance: BakeAppearance = "map",
): Promise<BakePixels> {
  const tiles = mapBakeTiles(
    root,
    cameraModel,
    bounds,
    lighting,
    ground,
    depthExcludedObjects,
    512,
    region,
    transparentCutout,
    appearance,
  );
  try {
    while (true) {
      checkCurrent();
      const result = tiles.next();
      if (result.done) return result.value;
      progress(result.value);
      await yieldBakeFrame();
    }
  } finally {
    // Closing a suspended generator restores materials, visibility, parents, and GPU resources.
    tiles.return(undefined as never);
  }
}

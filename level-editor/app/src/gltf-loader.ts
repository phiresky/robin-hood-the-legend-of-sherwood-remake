import { type InstancedMesh, LoadingManager, type Object3D, TextureLoader } from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "meshoptimizer";
import { registerCompactFoliage } from "./compact-foliage.ts";

export function createGltfLoader(manager?: LoadingManager): GLTFLoader {
  const loader = new GLTFLoader(manager).setMeshoptDecoder(MeshoptDecoder);
  registerCompactFoliage(loader);
  loader.register((parser) => {
    // HTML images let the browser evict decoded pixels after GPU upload, while
    // remaining usable for texture reuploads and additional renderers. Retained
    // ImageBitmaps pin a second, uncompressed copy of every atlas in CPU memory.
    parser.textureLoader = new TextureLoader(loader.manager)
      .setCrossOrigin(parser.options.crossOrigin)
      .setRequestHeader(parser.options.requestHeader);
    return { name: "RLE_reloadable_texture_images" };
  });
  loader.register((parser) => ({
    name: "RLE_instanced_mesh_associations",
    // EXT_mesh_gpu_instancing replaces a single-primitive node mesh with a new InstancedMesh that only
    // receives the node association. Restore the mesh/primitive association the loaded primitive came from,
    // so pinned-geometry consumers (native extraction contexts) can bind instanced meshes like ordinary ones.
    afterRoot: async (result: { scene: Object3D }) => {
      result.scene.traverse((object) => {
        if (!(object as InstancedMesh).isInstancedMesh) return;
        const mapping = parser.associations.get(object);
        if (!mapping || mapping.nodes === undefined || mapping.meshes !== undefined) return;
        const meshIndex = parser.json.nodes?.[mapping.nodes]?.mesh;
        if (!Number.isInteger(meshIndex) || parser.json.meshes[meshIndex].primitives.length !== 1) return;
        parser.associations.set(object, { ...mapping, meshes: meshIndex, primitives: 0 });
      });
    },
  }));
  return loader;
}

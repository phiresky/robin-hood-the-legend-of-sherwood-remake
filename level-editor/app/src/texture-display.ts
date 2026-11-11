import * as THREE from "three";
import { materialTextures } from "./resources.ts";
import {
  compactFoliageShaderKind,
  compactFoliageTextureSampling,
  hasQualifiedCompactFoliageShader,
  inheritCompactFoliageMaterial,
  retainCompactFoliageWrapper,
  setCompactFoliageDisplay,
} from "./compact-foliage.ts";
import {
  AMBIANCE_FIELD_PROGRAM_KEY,
  ambianceFieldUniforms,
  injectAmbianceField,
  isAmbianceNativeMaterial,
  setAmbianceFieldUniforms,
  supportsAmbianceField,
  type AmbianceColorField,
} from "./fog-field.ts";

const variants = new WeakMap<THREE.Mesh, readonly THREE.Material[]>();
/** Include inactive appearance frames in the same display policy as their receiving mesh. */
export function retainDisplayMaterialVariants(
  mesh: THREE.Mesh,
  materials: readonly THREE.Material[],
) {
  if (materials.length) variants.set(mesh, materials);
  else variants.delete(mesh);
}
function displayMaterials(mesh: THREE.Mesh): THREE.Material[] {
  return [
    ...new Set([
      ...(Array.isArray(mesh.material) ? mesh.material : [mesh.material]),
      ...(variants.get(mesh) ?? []),
    ]),
  ];
}

const sourceDisplayHooks = new WeakMap<
  THREE.Material,
  {
    compile: THREE.Material["onBeforeCompile"];
    key: THREE.Material["customProgramCacheKey"];
  }
>();

/** Accept only the standard shader or the exact ownership-only display hook. */
export function hasQualifiedSourceDisplayShader(material: THREE.Material): boolean {
  const known = sourceDisplayHooks.get(material);
  return known
    ? material.onBeforeCompile === known.compile && material.customProgramCacheKey === known.key
    : hasQualifiedCompactFoliageShader(material) ||
        (material.onBeforeCompile === THREE.Material.prototype.onBeforeCompile &&
          material.customProgramCacheKey === THREE.Material.prototype.customProgramCacheKey);
}

/** Display preferences do not change the source atlas or the saved map. */
export class TextureDisplay {
  smooth = true;
  readonly synthesized = { value: true };
  /** Native ambiance colour field of the open mission (Fog), shared by every hooked material. */
  readonly ambiance = ambianceFieldUniforms();
  private ambianceField: AmbianceColorField | null = null;
  /** Only this renderer draws the field; offline bake renderers reuse hooks but keep Day colours. */
  private ambianceRenderer: THREE.WebGLRenderer | null = null;
  private readonly ambianceConfigured = new WeakSet<THREE.Material>();
  private readonly configured = new WeakSet<THREE.Material>();
  private readonly samplingConfigured = new WeakSet<THREE.Material>();
  private readonly nearestRequired = new WeakSet<THREE.Texture>();
  private readonly noMipmapsRequired = new WeakSet<THREE.Texture>();

  material(material: THREE.Material) {
    if (this.configured.has(material)) return;
    const foliage = material.userData.foliage_physical_opacity === true;
    if (foliage) {
      if (
        material.userData.opacity_semantics !== "physical-coverage" ||
        material.userData.source_ownership_semantics !== "separate-mask" ||
        material.userData.source_ownership_channel !== "vertex-color-r"
      )
        throw new Error(
          "Foliage requires explicit physical opacity and separate vertex ownership metadata",
        );
      const colored = material as THREE.MeshBasicMaterial;
      if (
        !colored.vertexColors ||
        !colored.map ||
        material.alphaTest !== 0.5 ||
        material.transparent ||
        material.side !==
          (material.userData.foliage_card_sides === "paired-one-sided"
            ? THREE.FrontSide
            : THREE.DoubleSide)
      )
        throw new Error(
          "Foliage requires COLOR_0 ownership, a base color map, MASK cutoff 0.5 and its declared card-sidedness",
        );
    } else if (material.userData.source_ownership_fill !== "synthesized") return;
    this.configured.add(material);
    const compactKind = compactFoliageShaderKind(material);
    if (compactKind === "instanced-leaf") {
      setCompactFoliageDisplay(material, this.synthesized);
      return;
    }
    const qualifiedShader = hasQualifiedSourceDisplayShader(material);
    // A view-faded shell keeps the ordinary observed-foliage display on top of its fade.
    const originalCompile = material.onBeforeCompile;
    const originalKey = material.customProgramCacheKey;
    const previous = material.onBeforeCompile.bind(material);
    material.onBeforeCompile = (shader, renderer) => {
      previous(shader, renderer);
      shader.uniforms.showSynthesized = this.synthesized;
      shader.fragmentShader = "uniform bool showSynthesized;\n" + shader.fragmentShader;
      if (foliage) {
        // COLOR_0 carries provenance only. Its alpha must not multiply coverage,
        // and its RGB must not tint the physical base-color texture.
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <color_fragment>",
          `float sourceOwnership = ${material.userData.source_ownership_backface === "inferred" ? "(gl_FrontFacing ? clamp(vColor.r, 0.0, 1.0) : 0.0)" : "clamp(vColor.r, 0.0, 1.0)"};
           if (!showSynthesized) diffuseColor.rgb = mix(vec3(0.24), diffuseColor.rgb, sourceOwnership);
           ${material.userData.foliage_backface_fill === "neutral" ? "if (!gl_FrontFacing) diffuseColor.rgb = vec3(0.24);" : ""}`,
        );
        return;
      }
      shader.fragmentShader = shader.fragmentShader.replace(
        "#include <map_fragment>",
        THREE.ShaderChunk.map_fragment.replace(
          "diffuseColor *= sampledDiffuseColor;",
          // Alpha encodes source ownership, not surface transparency. The shade
          // is linear, matching the neutral source-only projection material.
          "if (!showSynthesized) sampledDiffuseColor.rgb = mix(vec3(0.24), sampledDiffuseColor.rgb, sampledDiffuseColor.a);\n" +
            "sampledDiffuseColor.a = 1.0;\ndiffuseColor *= sampledDiffuseColor;",
        ),
      );
    };
    const previousKey = material.customProgramCacheKey();
    const contractKey = foliage
      ? `foliage-ownership-color-r-v1:${material.userData.source_ownership_backface}:${material.userData.foliage_backface_fill}`
      : "source-ownership-display-v1";
    material.customProgramCacheKey = () => `${previousKey}:${contractKey}`;
    if (compactKind === "observed-shell")
      retainCompactFoliageWrapper(material, originalCompile, originalKey);
    if (qualifiedShader)
      sourceDisplayHooks.set(material, {
        compile: material.onBeforeCompile,
        key: material.customProgramCacheKey,
      });
    material.needsUpdate = true;
  }

  /** Recolour Day-painted textures with a native field (null restores the source colours).
   * Hooks are installed lazily on first use, so sessions that never open a Fog mission keep the
   * unmodified standard shaders; afterwards a null field only disables the uniform. */
  setAmbianceField(field: AmbianceColorField | null, renderer: THREE.WebGLRenderer | null) {
    this.ambianceField = field;
    this.ambianceRenderer = renderer;
    setAmbianceFieldUniforms(this.ambiance, field);
  }

  private ambianceMaterial(material: THREE.Material) {
    const field = this.ambianceField;
    if (!field || this.ambianceConfigured.has(material)) return;
    if (!supportsAmbianceField(material) || isAmbianceNativeMaterial(material, field)) return;
    this.ambianceConfigured.add(material);
    const qualifiedShader = hasQualifiedSourceDisplayShader(material);
    const compactShader = hasQualifiedCompactFoliageShader(material);
    const originalCompile = material.onBeforeCompile;
    const originalKey = material.customProgramCacheKey;
    const previous = material.onBeforeCompile.bind(material);
    material.onBeforeCompile = (shader, renderer) => {
      previous(shader, renderer);
      if (renderer === this.ambianceRenderer) injectAmbianceField(shader, this.ambiance);
    };
    const previousKey = material.customProgramCacheKey();
    material.customProgramCacheKey = () => `${previousKey}:${AMBIANCE_FIELD_PROGRAM_KEY}`;
    if (compactShader) retainCompactFoliageWrapper(material, originalCompile, originalKey);
    // The field is a display-only colour transform like the ownership display hook above.
    if (qualifiedShader)
      sourceDisplayHooks.set(material, {
        compile: material.onBeforeCompile,
        key: material.customProgramCacheKey,
      });
    material.needsUpdate = true;
  }

  apply(root: THREE.Object3D, maxAnisotropy = 1) {
    // Authored room floors sit just above retained floor shells. Their narrow
    // separation can lose the depth test in the editor's full-map projection.
    const roomFloor = (object: THREE.Object3D) =>
      /^patch-\d+-room-floor$/.test(object.userData.projection_component ?? "");
    const unrelated = new Set<THREE.Material>();
    root.traverse((object) => {
      if (!(object instanceof THREE.Mesh) || roomFloor(object)) return;
      for (const material of displayMaterials(object)) unrelated.add(material);
    });
    const textures = new Set<THREE.Texture>();
    root.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      if (roomFloor(object)) {
        const offset = (material: THREE.Material) => {
          const target = unrelated.has(material) ? material.clone() : material;
          if (target !== material) inheritCompactFoliageMaterial(material, target);
          target.polygonOffset = true;
          target.polygonOffsetFactor = -2;
          target.polygonOffsetUnits = -2;
          return target;
        };
        object.material = Array.isArray(object.material)
          ? object.material.map(offset)
          : offset(object.material);
      }
      for (const material of displayMaterials(object)) {
        if (
          material.userData.foliage_physical_opacity === true &&
          !object.geometry.getAttribute("color")
        )
          throw new Error(
            `Foliage mesh ${object.name} is missing its separate ownership COLOR_0 attribute`,
          );
        this.material(material);
        this.ambianceMaterial(material);
        if (
          material.userData.export_rgb_sampling === "nearest-required" &&
          material.userData.export_complementary_binary_ownership !== true
        ) {
          // Observed foliage patches hold original pixels behind a binary physical
          // cutout. material() has already required MASK 0.5, separate COLOR_0
          // ownership and the declared sidedness; alpha stays coverage here.
          const observedFoliage =
            material.userData.foliage_physical_opacity === true &&
            material.userData.foliage_observed === true &&
            compactFoliageShaderKind(material) !== "instanced-leaf";
          if (
            !(material instanceof THREE.MeshBasicMaterial) ||
            (!observedFoliage &&
              (material.userData.source_ownership_fill !== "synthesized" ||
                material.userData.source_ownership_alpha !==
                  "one=observed,zero=inferred;material remains opaque" ||
                material.userData.foliage_physical_opacity ||
                material.alphaTest !== 0)) ||
            material.opacity !== 1 ||
            material.transparent ||
            material.alphaHash ||
            material.alphaToCoverage ||
            material.alphaMap ||
            material.premultipliedAlpha ||
            material.blending !== THREE.NormalBlending ||
            !(material.map instanceof THREE.Texture) ||
            material.map.premultiplyAlpha
          )
            throw new Error(
              "Required opaque RGB sampling needs an unlit synthesized atlas with ownership alpha and opaque coverage (or an observed physical foliage cutout)",
            );
          // Small face islands cannot share mip levels: averaging mixes both
          // unrelated source colors and their discrete ownership. Isolate the
          // sampler so other materials using the same image still follow UI settings.
          if (!this.samplingConfigured.has(material)) {
            material.map = material.map.clone();
            this.nearestRequired.add(material.map);
            this.samplingConfigured.add(material);
          }
        }
        if (material.userData.export_rgb_sampling === "linear-no-mipmap-required") {
          if (
            !(material instanceof THREE.MeshBasicMaterial) ||
            material.userData.source_ownership_bake !== true ||
            !/^[a-f0-9]{64}$/.test(material.userData.reprojection_source_sha256 ?? "") ||
            !(material.map instanceof THREE.Texture) ||
            material.map instanceof THREE.CompressedTexture ||
            material.map.premultiplyAlpha ||
            material.opacity !== 1 ||
            material.transparent ||
            material.alphaTest !== 0 ||
            material.alphaHash ||
            material.alphaToCoverage ||
            material.alphaMap ||
            material.premultipliedAlpha ||
            material.blending !== THREE.NormalBlending ||
            material.userData.foliage_physical_opacity ||
            material.userData.export_complementary_binary_ownership
          ) {
            throw new Error(
              "Required nonmipmapped atlas sampling needs a pinned opaque unlit source atlas",
            );
          }
          // Packed face islands cannot share reduced mip levels. Keep the user's
          // linear/nearest choice and isolate the atlas from shared ordinary maps.
          if (!this.samplingConfigured.has(material)) {
            material.map = material.map.clone();
            this.noMipmapsRequired.add(material.map);
            this.samplingConfigured.add(material);
          }
        }
        if (
          material.userData.export_complementary_binary_ownership === true &&
          !this.samplingConfigured.has(material)
        ) {
          if (material.alphaTest !== 0.5 || material.transparent)
            throw new Error("Complementary ownership requires binary MASK cutoff 0.5");
          // Alpha is discrete ownership data; smoothing it mixes the two
          // coincident branches. RGB keeps the normal display preference.
          const masked = material as THREE.MeshStandardMaterial;
          if (!(masked.map instanceof THREE.Texture))
            throw new Error("Complementary ownership requires a binary mask texture");
          // Isolate the mask so shared RGB textures keep their own sampling.
          masked.map = masked.map.clone();
          this.nearestRequired.add(masked.map);
          // Some projected atlases have non-surface padding beside valid RGB.
          // Only exports explicitly declaring that constraint lock RGB too.
          if (material.userData.export_rgb_sampling === "nearest-required") {
            if (!(masked.emissiveMap instanceof THREE.Texture))
              throw new Error("Required RGB sampling needs an emissive texture");
            masked.emissiveMap = masked.emissiveMap.clone();
            this.nearestRequired.add(masked.emissiveMap);
          }
          this.samplingConfigured.add(material);
        }
        for (const texture of materialTextures(material)) {
          if (compactFoliageTextureSampling(texture) === "linear-no-mipmap")
            this.noMipmapsRequired.add(texture);
          textures.add(texture);
        }
      }
    });
    for (const texture of textures) {
      const smooth = this.smooth && !this.nearestRequired.has(texture);
      const compressed = texture instanceof THREE.CompressedTexture;
      // Compressed levels are authored offline; the GPU cannot generate them.
      const noMipmaps = this.noMipmapsRequired.has(texture);
      const generateMipmaps = smooth && !compressed && !noMipmaps;
      const mipmapped = !noMipmaps && (!compressed || texture.mipmaps.length > 1);
      const mag = smooth ? THREE.LinearFilter : THREE.NearestFilter;
      const min = smooth
        ? mipmapped
          ? THREE.LinearMipmapLinearFilter
          : THREE.LinearFilter
        : THREE.NearestFilter;
      const anisotropy = smooth ? maxAnisotropy : 1;
      if (
        texture.magFilter === mag &&
        texture.minFilter === min &&
        texture.anisotropy === anisotropy &&
        texture.generateMipmaps === generateMipmaps
      )
        continue;
      texture.magFilter = mag;
      texture.minFilter = min;
      texture.generateMipmaps = generateMipmaps;
      texture.anisotropy = anisotropy;
      texture.needsUpdate = true;
    }
  }
}

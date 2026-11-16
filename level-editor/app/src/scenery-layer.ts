import { placedScenerySourceCandidates, resolveScenerySourceCorrespondence } from './scenery-source-correspondence.ts';
import type { NativeStatePresentationContract } from '../../shared/src/native-state-presentation.ts';
import type { ProtoLevel } from '../../shared/src/level.ts';
import { ScenerySourceClocks } from "./scenery-source-clocks.ts";
import * as THREE from "three";
import { gameToScene, partMatrix, sceneToGame, type Level3D } from "@rle/shared";
import type { GameplayAssetDescriptor } from "../../shared/src/asset-gameplay.ts";
import { sceneryDisplayAnchor, sceneryResourceDirectory, type SceneryAmbiance } from "./scenery-ambiance.ts";
import { compileSceneryAnimation } from "../../shared/src/compile-scenery-animation.ts";
import { libraryFile, readPinnedAssetDescriptors } from "./projection-library.ts";
import { loadSceneryFrames, sceneryFrameAtTick } from "./scenery-frames.ts";

type Frames = Awaited<ReturnType<typeof loadSceneryFrames>>;
interface Effect {
  mesh: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
  key: string;
  descriptorSha256?: string;
  clockError?: string;
  start: number;
  frames?: Frames;
  place?: () => void;
  /** Placed part whose display state (reveal patch appearance) gates this sprite. */
  partId?: string;
}

/** Borrowed map placements; owned preview resources stay outside the bake roots. */
export class SceneryLayer {
  readonly root = new THREE.Group();
  readonly sourceClocks = new ScenerySourceClocks();
  private library: FileSystemDirectoryHandle | null = null;
  private document: Level3D | null = null;
  private descriptors = new Map<string, GameplayAssetDescriptor>();
  private effects = new Map<string, Effect>();
  private resources = new Map<string, Promise<Frames>>();
  private sourceKey = "";
  private ambiance: SceneryAmbiance = "Day";
  private descriptorLoad: Promise<void> = Promise.resolve();
  private sourceClockEpoch = 0;
  private sourceIdentities = new Map<string, string>();
  private epoch = 0;
  private changed: () => void;
  private warning: (message: string) => void;
  private matrix: (part: string) => THREE.Matrix4 | undefined;
  private partShown: (part: string) => boolean;
  constructor(
    changed: () => void,
    warning: (message: string) => void,
    matrix: (part: string) => THREE.Matrix4 | undefined = () => undefined,
    /** Display state of the placed part (e.g. hidden while its reveal patch is covered). */
    partShown: (part: string) => boolean = () => true,
  ) {
    this.changed = changed;
    this.warning = warning;
    this.matrix = matrix;
    this.partShown = partShown;
  }

  setLibrary(library: FileSystemDirectoryHandle | null) {
    if (library === this.library) return;
    const document = this.document;
    this.clear();
    this.library = library;
    if (document) this.sync(document);
  }
  /** The open mission's ambiance selects the native sprite bank (Day when no mission is open). */
  setAmbiance(ambiance: SceneryAmbiance) {
    if (ambiance === this.ambiance) return;
    this.clearSourceClocks();
    this.ambiance = ambiance;
    if (this.document) this.reconcile(this.document);
  }
  clear() {
    this.epoch++;
    this.clearSourceClocks();
    for (const effect of this.effects.values()) this.remove(effect);
    this.effects.clear();
    for (const resource of this.resources.values())
      void resource.then(
        (value) => value.dispose(),
        () => {},
      );
    this.resources.clear();
    this.descriptors.clear();
    this.sourceKey = "";
    this.document = null;
  }
  private remove(effect: Effect) {
    if (!effect.frames) effect.mesh.geometry.dispose();
    effect.mesh.material.dispose();
    effect.mesh.removeFromParent();
  }
  sync(document: Level3D) {
    this.document = document;
    const library = this.library;
    if (!library) return;
    const key = JSON.stringify(document.assetSources ?? []);
    if (key !== this.sourceKey) {
      this.sourceKey = key;
      const epoch = ++this.epoch;
      this.descriptorLoad = readPinnedAssetDescriptors(library, document.assetSources ?? []).then(
        (descriptors) => {
          if (epoch !== this.epoch) return;
          this.descriptors = descriptors;
          if (this.document) this.reconcile(this.document);
        },
        (error) => {
          if (epoch === this.epoch) this.warning(`Scenery previews unavailable: ${String(error)}`);
        },
      );
    }
    this.reconcile(document);
  }
  private reconcile(document: Level3D) {
    const hidden = new Set(
      document.groups.filter((group) => group.hidden).map((group) => group.id),
    );
    const live = new Set<string>();
    for (const part of document.objects) {
      const match = /^asset:([^:]+):(.+)$/.exec(part.node);
      if (!match || (part.group && hidden.has(part.group))) continue;
      const descriptor = this.descriptors.get(match[1]!);
      const animations = descriptor?.gameplay?.animations;
      if (!descriptor || !animations?.length) continue;
      if (
        part.hidden &&
        !document.objects.some(
          (other) =>
            other.group === part.group &&
            part.group &&
            !other.hidden &&
            other.node.startsWith(`asset:${match[1]}:`),
        )
      )
        continue;
      const pin = document.assetSources?.find((source) => source.id === descriptor.id);
      for (const animation of animations) {
        if (animation.node !== match[2] || !animation.active) continue;
        const id = `${part.id}/${animation.id}`;
        const directory = sceneryResourceDirectory(animation, this.ambiance);
        const key = JSON.stringify([
          pin?.descriptor_sha256,
          descriptor.id,
          animation.id,
          document.camera,
          directory,
        ]);
        live.add(id);
        let effect = this.effects.get(id);
        if (effect && effect.key !== key) {
          this.remove(effect);
          this.effects.delete(id);
          effect = undefined;
        }
        if (!effect) {
          const mesh = new THREE.Mesh(
            new THREE.SphereGeometry(4),
            new THREE.MeshBasicMaterial({
              color: 0xffcc55,
              side: THREE.DoubleSide,
              alphaTest: 0.25,
            }),
          );
          mesh.userData.sceneryPart = part.id;
          mesh.name = `${part.name}: ${animation.id}`;
          effect = {
            mesh,
            key,
            descriptorSha256: pin?.descriptor_sha256,
            start: performance.now(),
            partId: part.id,
          };
          this.effects.set(id, effect);
          this.root.add(mesh);
          let resource = this.resources.get(key);
          if (!resource) {
            const library = this.library!;
            resource = directory
              ? loadSceneryFrames(
                  descriptor,
                  animation,
                  async (name) =>
                    new Uint8Array(await (await libraryFile(library, name)).arrayBuffer()),
                  directory,
                  document.camera.elevation_deg,
                )
              : Promise.reject(
                  new Error("no pinned sprite bank; add animation resources to this asset"),
                );
            this.resources.set(key, resource);
          }
          const own = effect;
          void resource.then(
            (frames) => {
              if (this.effects.get(id) !== own) return;
              own.mesh.geometry.dispose();
              own.frames = frames;
              own.mesh.material.color.setHex(0xffffff);
              own.mesh.material.needsUpdate = true;
              this.update(performance.now());
              this.changed();
            },
            (error) => {
              if (this.effects.get(id) !== own) return;
              own.mesh.material.color.setHex(0xff45ce);
              this.warning(`${mesh.name}: scenery preview unavailable: ${String(error)}`);
            },
          );
        }
        const own = effect;
        effect.place = () => {
          const matrix =
            this.matrix(part.id) ??
            new THREE.Matrix4().fromArray(partMatrix(document.camera, document, part));
          try {
            const compiled = compileSceneryAnimation(animation, (_node, point) => {
              const placed = new THREE.Vector3(
                ...gameToScene(document.camera, ...point),
              ).applyMatrix4(matrix);
              return sceneToGame(document.camera, [placed.x, placed.y, placed.z]);
            });
            const [x, y, z] = gameToScene(
              document.camera,
              ...sceneryDisplayAnchor(compiled.sprite, animation.center, animation.viewLift ?? 0),
            );
            own.mesh.position.set(x, z, -y);
            own.mesh.visible = true;
          } catch (error) {
            if (own.mesh.visible) this.warning(`${own.mesh.name}: ${String(error)}`);
            own.mesh.visible = false;
          }
        };
      }
    }
    for (const [id, effect] of this.effects)
      if (!live.has(id)) {
        this.remove(effect);
        this.effects.delete(id);
      }
    this.update(performance.now());
    this.changed();
  }
  clearSourceClocks() {
    this.sourceClockEpoch++;
    this.sourceIdentities.clear();
    this.sourceClocks.clear();
  }
  async bindNativeSourceClocks(native: NativeStatePresentationContract, level: ProtoLevel) {
    this.clearSourceClocks();
    const epoch = this.sourceClockEpoch;
    await this.descriptorLoad;
    const document = this.document, library = this.library;
    if (epoch !== this.sourceClockEpoch) return false;
    if (!document || !library) {
      if (this.effects.size) throw new Error('Scenery source clocks have no displayed library document');
      return true;
    }
    const resolved = await resolveScenerySourceCorrespondence(
      document, this.descriptors, native, level,
      async path => new Uint8Array(await (await libraryFile(library, path)).arrayBuffer()),
      this.ambiance,
    );
    if (epoch !== this.sourceClockEpoch || library !== this.library) return false;
    await Promise.all(resolved.bindings.map(binding => {
      const effect = this.effects.get(binding.effectId);
      const resource = effect && this.resources.get(effect.key);
      if (!resource) throw new Error('Matched scenery source resource is not available');
      return resource;
    }));
    if (epoch !== this.sourceClockEpoch || !this.document || library !== this.library) return false;
    const current = new Map(placedScenerySourceCandidates(this.document, this.descriptors).map(row => [row.effectId, row.identity]));
    for (const [id, identity] of resolved.identities)
      if (current.get(id) !== identity) throw new Error('Scenery placement changed during source clock admission');
    this.sourceIdentities = resolved.identities;
    this.sourceClocks.bind(resolved.bindings);
    return true;
  }
  update(now: number) {
    let currentIdentities: Map<string, string> | undefined;
    let identityError: unknown;
    try {
      if (this.sourceIdentities.size && this.document)
        currentIdentities = new Map(placedScenerySourceCandidates(this.document, this.descriptors).map(row => [row.effectId, row.identity]));
    } catch (error) { identityError = error; }
    for (const [id, effect] of this.effects) {
      effect.place?.();
      if (effect.partId !== undefined && !this.partShown(effect.partId)) {
        // A sprite on a part shown only in one appearance (e.g. candles inside a revealed keep)
        // follows that part; its clock keeps running so it resumes in phase.
        effect.mesh.visible = false;
        continue;
      }
      if (!effect.frames) continue;
      const frames = effect.frames.frames;
      let external: number | undefined;
      try {
        if (this.sourceIdentities.has(id) && identityError) throw identityError;
        if (this.sourceIdentities.has(id) && currentIdentities?.get(id) !== this.sourceIdentities.get(id))
          throw new Error('Bound scenery placement or descriptor changed');
        external = this.sourceClocks.frame(id, effect.descriptorSha256, frames.length);
        effect.clockError = undefined;
      } catch (error) {
        const message = `${effect.mesh.name}: ${String(error)}`;
        if (effect.clockError !== message) this.warning(message);
        effect.clockError = message;
        effect.mesh.visible = false;
        continue;
      }
      if (external === -1) {
        effect.mesh.visible = false;
        continue;
      }
      const frame =
        frames[
          external ??
            sceneryFrameAtTick(
              frames.map((frame) => frame.delay),
              Math.max(0, Math.floor((now - effect.start) / 40)),
            )
        ]!;
      effect.mesh.geometry = frame.geometry;
      effect.mesh.material.map = frame.texture;
    }
  }
}

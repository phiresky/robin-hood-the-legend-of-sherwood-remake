/** Acceptance helper for the actual editor viewport; never installs clock bindings itself. */
import type { EditorViewport } from '../../app/src/editor-viewport.ts';

export async function checkInstalledTrioAutomaticClocks(
  viewport: EditorViewport,
  library: FileSystemDirectoryHandle,
  cases: readonly { mission: string; contract: any; source: any }[],
  expectedDescriptorSha256: string,
) {
  const assert = (value: unknown, message: string) => { if (!value) throw new Error(message); };
  const internal = viewport as any;
  const report: any = { status: 'RUNNING', missions: [], fixture_installed_bindings: false, whole_map_complete: false };
  for (const item of cases) {
    const sourceElement = item.contract.native.elements.find((e: any) => e.source.kind === 'map-animation' && e.source.index === 5);
    assert(sourceElement?.frames.length === 14 && sourceElement.loop, 'Exact fourteen-frame source animation5 required');
    assert(await viewport.setNativeLoopPresentation(item.contract, library, item.source), 'Installed native mission loop must load');
    viewport.setNativeArtPlaying(false);
    const effects = [...internal.scenery.effects.entries()].filter(([id]: any) => id.endsWith('/native-arbre06')) as [string, any][];
    assert(effects.length === 1, 'One canonical native-arbre06 owner before disposable palette insertion');
    const [id, effect] = effects[0]!;
    assert(effect.descriptorSha256 === expectedDescriptorSha256, 'Exact installed scenery descriptor pin');
    assert(effect.frames?.frames.length === 14, 'Complete installed scenery frames loaded');
    const row: any = { mission: item.mission, effect_id: id, source: sourceElement.source, phases: [] };
    report.missions.push(row);
    let tick = 0;
    for (let phase = 0; phase < 14; phase++) {
      viewport.seekNativeArt(tick);
      const boundFrame = internal.scenery.sourceClocks.frame(id, expectedDescriptorSha256, 14);
      assert(boundFrame === phase, 'Production application must automatically bind scenery to source phase ' + phase);
      for (const elapsed of [0, 12345, 987654]) {
        // This intentionally changes only the scenery wall clock. Paused source time must win.
        internal.scenery.update(effect.start + elapsed);
        assert(effect.mesh.material.map === effect.frames.frames[phase].texture, 'Scenery material must follow source, not independent elapsed time');
        assert(effect.mesh.geometry === effect.frames.frames[phase].geometry, 'Scenery geometry must use the same source phase');
        assert(!effect.clockError && effect.mesh.visible, 'Exact source effect must remain visible');
      }
      row.phases.push({ phase, tick, source_clock_owns_resource_frame: true, independent_elapsed_time_cannot_advance: true });
      tick += sourceElement.frames[phase].delay + 1;
    }
    assert(tick === 56, 'Exact source cycle length');
    viewport.seekNativeArt(tick);
    assert(internal.scenery.sourceClocks.frame(id, expectedDescriptorSha256, 14) === 0, 'Source cycle wraps to phase0');
    viewport.seekNativeArt(0);
    viewport.clearNativeArtPresentation();
    assert(internal.scenery.sourceClocks.frame(id, expectedDescriptorSha256, 14) === undefined, 'Retired mission binding cannot survive source teardown');
  }
  report.status = 'PASS_INSTALLED_TRIO_AUTOMATIC_SOURCE_CLOCKS';
  return report;
}

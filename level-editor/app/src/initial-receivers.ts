import type { Level3D, ProtoLevel, SceneAssetSource } from '@rle/shared';
export const INITIAL_RECEIVER_PREFIX = '__initial_receiver:';
export interface InitialReceiver {
  id: string;
  family: string;
  patch_index: number;
  patch_sha256: string;
  binding: SceneAssetSource & { position: [number, number, number] };
  native_targets: { mission: string; index: number; sha256: string; data: unknown }[];
}
const hash = async (data: unknown) => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(data)))),v=>v.toString(16).padStart(2,'0')).join('');
export async function initialReceivers(document: Level3D, level: ProtoLevel | null): Promise<InitialReceiver[]> {
  const value=document.sceneMetadata?.initialReceivers;
  if(value===undefined)return [];
  if(!level||!Array.isArray(value))throw Error('Initial receivers require validated map source');
  const ids=new Set<string>(),families=new Set<string>(), targets=new Set<string>();
  for(const raw of value){
    const r=raw as InitialReceiver;
    if(!r||typeof r.id!=='string'||!r.id||ids.has(r.id)||typeof r.family!=='string'||!r.family||families.has(r.family)||!Number.isSafeInteger(r.patch_index)||r.patch_index<0||!r.binding||r.binding.role!=='objects'||!Array.isArray(r.binding.position)||r.binding.position.length!==3||!r.binding.position.every(Number.isFinite)||!Array.isArray(r.native_targets))throw Error('Invalid initial receiver');
    ids.add(r.id);families.add(r.family);
    const patch=level.patches[r.patch_index];
    if(!patch||await hash(patch)!==r.patch_sha256)throw Error('Initial receiver patch source differs');
    for(const target of r.native_targets){const key=target.mission+':'+target.index;if(!target.mission||!Number.isSafeInteger(target.index)||target.index<0||targets.has(key)||await hash(target.data)!==target.sha256)throw Error('Initial receiver target source differs');targets.add(key);}
  }
  return structuredClone(value) as InitialReceiver[];
}
export function initialReceiverVisible(row: InitialReceiver, revealed: boolean, delivery: {family?: string; physical: boolean}): boolean {
  return !revealed && !(delivery.physical && delivery.family===row.family);
}
export function initialReceiverTargets(row: InitialReceiver, mission: string, actualTargets: readonly unknown[]): number[] {
  return row.native_targets.filter(t=>t.mission===mission).map(t=>{if(JSON.stringify(actualTargets[t.index])!==JSON.stringify(t.data))throw Error('Initial receiver native target identity differs');return t.index;});
}
export function replaceInitialReceiverDraws<T extends {element:{source:{kind:string;index:number;sha256:string}}}>(draws: readonly T[], rows: readonly InitialReceiver[], mission: string) {
  const replacements=new Map(rows.flatMap(row=>row.native_targets.filter(t=>t.mission===mission).map(t=>[t.index,t.sha256]as const)));
  const replaced:T[]=[],kept:T[]=[];
  for(const draw of draws){const source=draw.element.source;if(source.kind==='mission-target'&&replacements.has(source.index)){if(source.sha256!==replacements.get(source.index))throw Error('Initial receiver draw source differs');replaced.push(draw);}else kept.push(draw);}
  return {kept,replaced};
}

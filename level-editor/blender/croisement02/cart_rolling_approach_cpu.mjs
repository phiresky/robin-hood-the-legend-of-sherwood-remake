import fs from 'node:fs';
import assert from 'node:assert/strict';
import * as THREE from '../../app/node_modules/three/build/three.module.js';
import {GLTFLoader} from '../../app/node_modules/three/examples/jsm/loaders/GLTFLoader.js';
import {captureStateAppearance,StateAppearancePlayer} from '../../app/src/state-appearance-player.ts';
const folder='level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/south-cart/'+(process.argv.includes('--ground-contact')?'rolling-approach-ground-v3':'rolling-approach-prototype-v2');
const bytes=fs.readFileSync(folder+'/candidate.glb');
const m=JSON.parse(fs.readFileSync(folder+'/manifest.json'));
const loader=new GLTFLoader();
loader.register(()=>({name:'CPU_GEOMETRY_ONLY',loadMaterial:async()=>new THREE.MeshBasicMaterial()}));
const gltf=await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
const player=new StateAppearancePlayer(captureStateAppearance(gltf.scene,gltf.animations),true);
const terminal=m.keys.at(-1).local_tick;
player.select(m.clip??'Private axle-aligned rolling approach',{mode:'clamp',terminalTick:terminal});
const named=(name)=>{let result;player.content.traverse(o=>{if(o.name===name.replaceAll(' ','_'))result=o});assert.ok(result,name);return result;};
const root=named(m.clip??'Private axle-aligned rolling approach');
let maximumCenterError=0;
for(let tick=0;tick<=terminal;tick+=1){
 player.sampleExternalTick(tick);player.content.updateMatrixWorld(true);
 const left=m.keys.findLast(k=>k.local_tick<=tick),right=m.keys.find(k=>k.local_tick>=tick);
 const t=right.local_tick===left.local_tick?0:(tick-left.local_tick)/(right.local_tick-left.local_tick);
 const expected=new THREE.Vector3().fromArray(left.translation).lerp(new THREE.Vector3().fromArray(right.translation),t);
 assert.ok(root.position.distanceTo(expected)<1e-4,'root source pose');
 for(const wheel of m.wheels){
  const mesh=named(wheel.nodes[0]);
  const actual=mesh.localToWorld(new THREE.Vector3().fromArray(wheel.center));
  const center=new THREE.Vector3().fromArray(wheel.center).sub(new THREE.Vector3().fromArray(m.position)).add(expected);
  maximumCenterError=Math.max(maximumCenterError,actual.distanceTo(center));
  assert.ok(actual.distanceTo(center)<1e-4,'wheel pivot must not wander between keys');
 }
}
player.sampleExternalTick(terminal+100);assert.ok(root.position.distanceTo(new THREE.Vector3().fromArray(m.keys.at(-1).translation))<1e-4);
player.sampleExternalTick(0);player.content.updateMatrixWorld(true);assert.ok(root.position.length()<1e-6);
for(const wheel of m.wheels){const pivot=named(wheel.nodes[0]).parent.parent;assert.ok(pivot.quaternion.angleTo(new THREE.Quaternion())<1e-6)}
const result={status:'PASS geometry and native-clock clip playback; no RGB or terrain claim',sampleCount:terminal+1,terminalTick:terminal,maximumCenterError,resetIdentity:true,finalClamp:true};
fs.writeFileSync(folder+'/cpu-playback.json',JSON.stringify(result,null,2)+'\n');console.log(result);player.dispose();

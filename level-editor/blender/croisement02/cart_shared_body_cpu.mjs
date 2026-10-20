import fs from 'node:fs';
import assert from 'node:assert/strict';
import * as THREE from '../../app/node_modules/three/build/three.module.js';
import {GLTFLoader} from '../../app/node_modules/three/examples/jsm/loaders/GLTFLoader.js';
import {captureStateAppearance,StateAppearancePlayer} from '../../app/src/state-appearance-player.ts';
const folder=process.argv[2];
assert.ok(folder,'Pass an explicit private candidate folder');
const manifest=JSON.parse(fs.readFileSync(folder+'/manifest.json'));
const bytes=fs.readFileSync(folder+'/candidate.glb');
const loader=new GLTFLoader();
loader.register(()=>({name:'CPU_GEOMETRY_ONLY',loadMaterial:async()=>new THREE.MeshBasicMaterial()}));
const gltf=await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
const player=new StateAppearancePlayer(captureStateAppearance(gltf.scene,gltf.animations),true);
const terminal=manifest.keys.at(-1).local_tick;
player.select(manifest.clip,{mode:'clamp',terminalTick:terminal});
let rig;const meshes=[];
player.content.traverse(o=>{if(o.name===manifest.clip.replaceAll(' ','_'))rig=o;if(o.isMesh)meshes.push(o)});
const document=JSON.parse(bytes.subarray(20,20+bytes.readUInt32LE(12)).toString());
const expectedMeshes=document.nodes.filter(node=>manifest.parts.includes(node.name)).reduce((sum,node)=>sum+document.meshes[node.mesh].primitives.length,0);
assert.ok(rig);assert.equal(meshes.length,expectedMeshes);
assert.equal(document.nodes.filter(node=>node.mesh!==undefined).length,manifest.parts.length);
const pivot=new THREE.Vector3().fromArray(manifest.pivot);
const binding=new THREE.Vector3().fromArray(manifest.position);
let maximumWorldError=0;
for(const key of manifest.keys){
 player.sampleExternalTick(key.local_tick);player.content.updateMatrixWorld(true);
 const translation=new THREE.Vector3().fromArray(key.translation),rotation=new THREE.Quaternion().fromArray(key.rotation);
 assert.ok(rig.position.distanceTo(translation)<.0002);
 assert.ok(rig.quaternion.clone().normalize().angleTo(rotation.clone().normalize())<.0002);
 for(const mesh of meshes){
  const positions=mesh.geometry.attributes.position;
  for(let index=0;index<positions.count;index+=Math.max(1,Math.floor(positions.count/17))){
   const source=new THREE.Vector3().fromBufferAttribute(positions,index);
   const expected=source.clone().sub(pivot).applyQuaternion(rotation).add(translation).sub(binding);
   const actual=mesh.localToWorld(source);
   maximumWorldError=Math.max(maximumWorldError,actual.distanceTo(expected));
   assert.ok(actual.distanceTo(expected)<.001,'rigid component world pose');
  }
 }
}
player.sampleExternalTick(terminal+100);assert.ok(rig.position.distanceTo(pivot)<.0002);assert.ok(rig.quaternion.angleTo(new THREE.Quaternion())<.0002);
player.sampleExternalTick(0);assert.ok(rig.position.distanceTo(new THREE.Vector3().fromArray(manifest.keys[0].translation))<.0002);
const report={status:'PASS isolated rigid clip and reset; no source fidelity, RGB or contact claim',modelSha256:manifest.model_sha256,partCount:manifest.parts.length,primitiveMeshCount:meshes.length,nativeFrameRange:[manifest.keys[0].native_frame,99],sampleCount:manifest.keys.length,terminalTick:terminal,maximumWorldError,finalIdentity:true,reset:true};
fs.writeFileSync(folder+'/cpu-playback.json',JSON.stringify(report,null,2)+'\n');console.log(report);player.dispose();

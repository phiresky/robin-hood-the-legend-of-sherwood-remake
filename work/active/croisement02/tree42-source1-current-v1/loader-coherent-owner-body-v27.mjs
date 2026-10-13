import {bakeTextureDisplay} from '../../../../level-editor/app/src/bake-appearance.ts';
import {validateNativeEffectMaterial} from '../../../../level-editor/app/src/native-physical-effect-preview.ts';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {GLTFLoader} from '../../../../level-editor/app/node_modules/three/examples/jsm/loaders/GLTFLoader.js';
import {AnimationMixer,LoopOnce} from '../../../../level-editor/app/node_modules/three/build/three.module.js';
globalThis.self=globalThis;
globalThis.ProgressEvent=class {constructor(type,init){Object.assign(this,{type},init)}};
// CPU image adapter validates dimensions; the independent Python audit verifies decoded RGBA.
globalThis.createImageBitmap=async blob=>{const b=await blob.arrayBuffer();const v=new DataView(b);if(v.getUint32(0)!==0x89504e47)throw Error('expected PNG');return {width:v.getUint32(16),height:v.getUint32(20),close(){}}};
const base=path.dirname(fileURLToPath(import.meta.url));const out=path.join(base,'coherent-owner-body-v27');const req=JSON.parse(await fs.readFile(path.join(base,'capture/request.json')));const rows=[];
for(let phase=0;phase<14;phase++){
 const b=await fs.readFile(path.join(out,`phase-${String(phase).padStart(2,'0')}.glb`));const gltf=await new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),'');bakeTextureDisplay('native-source').apply(gltf.scene);gltf.scene.traverse(n=>{if(n.isMesh)for(const m of Array.isArray(n.material)?n.material:[n.material])validateNativeEffectMaterial(m)});const mixer=new AnimationMixer(gltf.scene);const clip=gltf.animations.find(a=>a.name===req.clip);if(!clip)throw Error('clip missing');mixer.clipAction(clip).setLoop(LoopOnce,1).play();mixer.setTime(req.rows[0].frames[phase].clip_time_seconds);let count=0;gltf.scene.traverse(n=>{if(!n.isMesh)return;count++;for(const value of n.geometry.attributes.position.array)if(!Number.isFinite(value))throw Error('nonfinite');if(n.morphTargetInfluences?.length){const want=Array(13).fill(0);if(phase)want[phase-1]=1;if(JSON.stringify(want)!==JSON.stringify(n.morphTargetInfluences))throw Error('weights mismatch');}});if(count!==6)throw Error('primitive count');rows.push({phase,primitives:count,exactPhaseWeights:true});
}
await fs.writeFile(path.join(out,'actual-gltfloader-cpu-proof.json'),JSON.stringify({status:'PASS_14_MODELS_ACTUAL_GLTFLOADER_AND_ANIMATIONMIXER',imageAdapter:'CPU PNG dimensions only; independent preservation audit decoded all images',rows},null,2)+'\n');console.log('PASS 14 actual GLTFLoader parses and exact AnimationMixer weights');

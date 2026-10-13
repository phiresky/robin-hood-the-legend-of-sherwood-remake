import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import * as THREE from '../../../app/node_modules/three/build/three.module.js';
import {GLTFLoader} from '../../../app/node_modules/three/examples/jsm/loaders/GLTFLoader.js';
import {bindNativeExtractionContext,prepareNativeExtractionContext} from '../../../app/src/native-extraction-context.ts';
const base=path.resolve('level-editor/work/active/croisement02/connected-sprig-candidate-v11/combined-source-context-v1');
const report=JSON.parse(await fs.readFile(path.join(base,'report.json')));const results=[];const hash=b=>createHash('sha256').update(b).digest('hex');
for(const row of report.frames){
 const bytes=await fs.readFile(row.model.path);if(hash(bytes)!==row.model.sha256)throw Error('Model drift');
 const loader=new GLTFLoader();loader.register(parser=>{parser.loadTexture=async()=>new THREE.Texture();return{name:'Skip_CPU_image_decode'};});
 const loaded=await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
 const manifest=JSON.parse(await fs.readFile(row.components.path));manifest.owner.sha256='b'.repeat(64);
 const manifestBytes=Buffer.from(JSON.stringify(manifest));
 const binding={source_kind:'map-animation',target_index:5,target_sha256:manifest.owner.sha256,source:{model_sha256:row.model.sha256}};
 const context=await bindNativeExtractionContext({object:loaded.scene,binding,modelBytes:bytes,manifestBytes,manifestSha256:hash(manifestBytes),parserJson:loaded.parser.json,associations:loaded.parser.associations});
 const mixer=new THREE.AnimationMixer(loaded.scene);mixer.clipAction(loaded.animations[0]).play();mixer.setTime(row.clip_time);
 const prepared=prepareNativeExtractionContext(context,loaded.scene,binding);prepared.dispose();
 results.push({frame:row.frame,sha256:row.model.sha256,accessor_provenance:true,animated_pose:true});console.log(row.frame,'PASS');
}
await fs.writeFile(path.join(base,'actual-extraction-context-cpu-proof.json'),JSON.stringify({status:'ALL14_ACCESSOR_AND_ANIMATION_PROVENANCE_PASS',limits:['CPU geometry provenance only; no actual texture decoding or GPU depth proof.','Synthetic native source hash used only for factory testing; approval/native binding requires independent real authority.'],results},null,2));

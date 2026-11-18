import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const root=process.cwd();
const base=path.resolve(root, process.argv[2] ?? 'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v4/temporal-v1');
const THREE=await import(pathToFileURL(path.join(root,'level-editor/app/node_modules/three/build/three.module.js')));
const {GLTFLoader}=await import(pathToFileURL(path.join(root,'level-editor/app/node_modules/three/examples/jsm/loaders/GLTFLoader.js')));
const input=JSON.parse(await fs.readFile(path.join(base,'report.json')));const rows=[];
for(const frame of input.frames){
 const raw=await fs.readFile(frame.model.path);assert.equal(createHash('sha256').update(raw).digest('hex'),frame.model.sha256);
 const loader=new GLTFLoader();loader.register(parser=>{parser.loadTexture=async()=>new THREE.Texture();return{name:'CPU_no_image_decode'};});
 const result=await loader.parseAsync(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength),'');
 const animated=[];let primitives=0;
 result.scene.traverse(object=>{
  if(!object.isMesh)return;primitives++;
  let source;for(let current=object;current;current=current.parent){const association=result.parser.associations.get(current);if(association?.nodes!==undefined){source=association.nodes;break;}}
  const geometry=object.geometry;for(const index of geometry.index.array)assert(index<geometry.attributes.position.count);
  if([0,3,5].includes(source)){assert.equal(object.morphTargetInfluences.length,13);animated.push({object,node:source});}
 });
 assert.equal(primitives,14);assert.equal(animated.length,8);
 const mixer=new THREE.AnimationMixer(result.scene);mixer.clipAction(result.animations[0]).play();mixer.setTime(frame.clip_time);
 const expected=Array.from({length:13},(_,i)=>+(frame.frame>0&&i===frame.frame-1));
 for(const {object}of animated)assert.deepEqual(object.morphTargetInfluences,expected);
 rows.push({frame:frame.frame,model_sha256:frame.model.sha256,clip_time:frame.clip_time,actual_weights:expected,animated_primitives:animated.length});
 mixer.stopAllAction();mixer.uncacheRoot(result.scene);
}
await fs.writeFile(path.join(base,'actual-loader-and-weights.json'),JSON.stringify({status:'PASS_ALL14_ACTUAL_LOADER_AND_EXACT_STEP_WEIGHTS',rows,limits:['No image decode or GPU source-fidelity assertion.']},null,2)+'\n');
console.log('PASS',rows.length,'models with exact sampled morph weights');

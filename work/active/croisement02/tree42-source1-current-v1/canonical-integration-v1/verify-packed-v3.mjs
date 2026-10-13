import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {pathToFileURL} from 'node:url';
const R=process.cwd(),B=path.join(R,'work/active/croisement02/tree42-source1-current-v1'),O=path.join(B,'canonical-integration-v1/packed-v3');
const T=await import(pathToFileURL(path.join(R,'level-editor/app/node_modules/three/build/three.module.js')));
const {GLTFLoader}=await import(pathToFileURL(path.join(R,'level-editor/app/node_modules/three/examples/jsm/loaders/GLTFLoader.js')));
globalThis.self=globalThis;globalThis.ProgressEvent=class{constructor(type,init){Object.assign(this,{type},init)}};globalThis.createImageBitmap=async blob=>{const v=new DataView(await blob.arrayBuffer());if(v.getUint32(0)!==0x89504e47)throw Error('PNG required');return {width:v.getUint32(16),height:v.getUint32(20),close(){}}};
const read=async p=>{const b=await fs.readFile(p);return new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),'')};
const packed=await read(path.join(O,'model.glb')), req=JSON.parse(await fs.readFile(path.join(B,'capture/request.json'))),report=JSON.parse(await fs.readFile(path.join(O,'report.json')));const mixer=new T.AnimationMixer(packed.scene);mixer.clipAction(packed.animations[0]).setLoop(T.LoopOnce,1).play();
function meshes(scene){const a=[];scene.updateMatrixWorld(true);scene.traverse(n=>{if(n.isMesh&&Math.abs(n.matrixWorld.determinant())>1e-10)a.push(n)});return a;}
function signature(n){const h=crypto.createHash('sha256'),p=n.geometry.attributes.position,v=new T.Vector3();for(let i=0;i<p.count;i++){n.getVertexPosition(i,v);v.applyMatrix4(n.matrixWorld);const a=new Float64Array(v.toArray());h.update(Buffer.from(a.buffer));}for(const k of ['uv','normal']){const a=n.geometry.attributes[k];if(a)h.update(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength));}const a=n.geometry.index;if(a)h.update(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength));return h.digest('hex');}
const rows=[];
for(let phase=0;phase<14;phase++){
 const time=req.rows[0].frames[phase].clip_time_seconds,old=await read(path.join(B,`coherent-owner-body-v27/phase-${String(phase).padStart(2,'0')}.glb`)),om=new T.AnimationMixer(old.scene);om.clipAction(old.animations[0]).setLoop(T.LoopOnce,1).play();om.setTime(time);mixer.setTime(time);
 const expected=meshes(old.scene),actual=meshes(packed.scene);let maxError=0;const used=new Set();for(const am of actual){const em=expected.find(e=>!used.has(e)&&e.geometry.attributes.position.count===am.geometry.attributes.position.count&&e.geometry.index.count===am.geometry.index.count);if(!em)throw Error('primitive mismatch');used.add(em);const av=new T.Vector3(),ev=new T.Vector3();for(let i=0;i<am.geometry.attributes.position.count;i++){am.getVertexPosition(i,av);em.getVertexPosition(i,ev);av.applyMatrix4(am.matrixWorld);ev.applyMatrix4(em.matrixWorld);maxError=Math.max(maxError,av.distanceTo(ev));}if(!Buffer.from(am.geometry.index.array.buffer).equals(Buffer.from(em.geometry.index.array.buffer)))throw Error('indices');}if(maxError>0.0001)throw Error('position roundoff '+maxError);
 rows.push({phase,time,visible_primitives:actual.length,world_position_max_error:maxError,indices_exact:true});om.stopAllAction();
 old.scene.traverse(n=>{if(n.isMesh)n.geometry.dispose()});
}
const {captureStateAppearance,StateAppearancePlayer}=await import(pathToFileURL(path.join(R,"level-editor/app/src/state-appearance-player.ts")));
const player=new StateAppearancePlayer(captureStateAppearance(packed.scene,packed.animations),true);player.select(packed.animations[0].name,{mode:"loop",cycleTicks:56});
const boundaries=[];
for(let tick=0;tick<113;tick++){const phase=Math.floor((tick%56)/4);player.sampleExternalTick(tick);const enabled=[];player.content.traverse(n=>{if(n.userData.native_source_owner==='map-animation:1'&&n.scale.x!==0)enabled.push(n.userData.native_phase_index)});if(JSON.stringify(enabled)!==JSON.stringify([phase]))throw Error('boundary '+tick+' '+enabled);boundaries.push({tick,phase});}
const result={status:'PASS14_FLOAT32_SAMPLED_PHASE_GEOMETRY_AND113_SOURCE_TICK_SELECTIONS',rows,boundaries,model_sha256:report.model_sha256,limits:['CPU PNG adapter verifies image dimensions only; packer preserves exact image bytes. Actual GPU render and editable reopen remain required.']};await fs.writeFile(path.join(O,'loader-verification.json'),JSON.stringify(result,null,2)+'\n');console.log(result.status);

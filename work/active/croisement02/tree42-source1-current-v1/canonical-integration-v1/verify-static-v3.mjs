import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {pathToFileURL} from 'node:url';
const R=process.cwd(),B=path.join(R,'work/active/croisement02/tree42-source1-current-v1'),O=path.join(B,'canonical-integration-v1/packed-v3');
const T=await import(pathToFileURL(path.join(R,'level-editor/app/node_modules/three/build/three.module.js')));
const {GLTFLoader}=await import(pathToFileURL(path.join(R,'level-editor/app/node_modules/three/examples/jsm/loaders/GLTFLoader.js')));
globalThis.self=globalThis;globalThis.ProgressEvent=class{constructor(type,init){Object.assign(this,{type},init)}};globalThis.createImageBitmap=async blob=>{const v=new DataView(await blob.arrayBuffer());if(v.getUint32(0)!==0x89504e47)throw Error('PNG required');return {width:v.getUint32(16),height:v.getUint32(20),close(){}}};
const read=async p=>{const b=await fs.readFile(p);return new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),'')};
function meshes(scene){const a=[];scene.updateMatrixWorld(true);scene.traverse(n=>{if(n.isMesh&&Math.abs(n.matrixWorld.determinant())>1e-10)a.push(n)});return a;}
function signature(n){const h=crypto.createHash('sha256'),p=n.geometry.attributes.position,v=new T.Vector3();for(let i=0;i<p.count;i++){n.getVertexPosition(i,v);v.applyMatrix4(n.matrixWorld);const a=new Float64Array(v.toArray());h.update(Buffer.from(a.buffer));}for(const k of ['uv','normal']){const a=n.geometry.attributes[k];if(a)h.update(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength));}const a=n.geometry.index;if(a)h.update(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength));return h.digest('hex');}

const candidate=path.join(B,'canonical-integration-v1/publication-v3/library/3d-assets/croisement02/croisement02-tree-42/model.glb');
const actual=await read(candidate),approved=await read(path.join(B,'coherent-owner-body-v27/phase-00.glb'));
if(actual.animations.length)throw Error('Static model retains animation');
const a=meshes(actual.scene).map(signature).sort(),b=meshes(approved.scene).map(signature).sort();
if(JSON.stringify(a)!==JSON.stringify(b)||a.length!==6)throw Error('Static primitive mismatch');
const report={status:'PASS_ACTUAL_GLTFLOADER_STATIC6_PRIMITIVES_EXACT_TO_APPROVED_PHASE0',model_sha256:crypto.createHash('sha256').update(await fs.readFile(candidate)).digest('hex'),signatures:a};
await fs.writeFile(path.join(B,'canonical-integration-v1/publication-v3/static-loader-v1.json'),JSON.stringify(report,null,2)+'\n');console.log(report.status);

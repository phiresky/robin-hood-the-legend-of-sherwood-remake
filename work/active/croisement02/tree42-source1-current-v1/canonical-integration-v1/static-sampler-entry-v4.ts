import * as THREE from 'three';
import { createGltfLoader } from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/gltf-loader.ts';
import {encode} from 'fast-png';
import {renderMapBakeAsync} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/map-bake-render.ts';
import {bakeTextureDisplay} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/bake-appearance.ts';
import {nativeBytesHash} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/native-export-sampler.ts';
const out=window as any;
try {
 const requests=await(await fetch('/sampling-input?path=requests.json')).json(),files:Record<string,Uint8Array>={},frames:any[]=[],checks:any[]=[];let manifest:any;
 for(const [i,request] of requests.entries()){
  const read=async(pin:any)=>{const r=await fetch('/sampling-input?path='+encodeURIComponent(pin.path));if(!r.ok)throw Error('HTTP input');const b=new Uint8Array(await r.arrayBuffer());if(await nativeBytesHash(b)!==pin.sha256)throw Error('Input drift');return b;};
  const bytes=await read(request.model),model=await createGltfLoader().parseAsync(bytes.buffer,'');if(model.animations.length)throw Error('Static model unexpectedly animated');
  const root=new THREE.Group();root.matrixAutoUpdate=false;root.matrix.fromArray(request.placement.matrix);root.add(model.scene);bakeTextureDisplay('native-source').apply(root);root.updateMatrixWorld(true);
  const pixels=await renderMapBakeAsync(root,request.camera,request.source_bounds,request.lighting,null,new Set(),p=>out.samplerProgress={model:i,progress:p},()=>{},request.crop,true,'native-source');
  const prefix='Data/Levels/editor-croisement02-tree42-source1-prototype-frames/map-animation-1/pose-'+i,[,,width,height]=request.crop;
  const cp=prefix+'/row-0-frame-0.png',dp=prefix+'/row-0-frame-0.depth.png',rp=prefix+'/receiver.json';files[cp]=encode({width,height,data:pixels.color,channels:4,depth:8});files[dp]=encode({width,height,data:pixels.depth,channels:1,depth:16});files[rp]=await read(request.receiver);
  frames.push({color:{path:cp,sha256:await nativeBytesHash(files[cp]),width,height},depth:{path:dp,sha256:await nativeBytesHash(files[dp]),width,height},provenance:{model_sha256:request.model.sha256,clip_time_seconds:0,representation:i===0?'lossless-static':'derived-static'}});
  if(!manifest)manifest={version:1,receiver:{path:rp,sha256:request.receiver.sha256},rows:[{row:0,frames}]};checks.push({name:'Exact static model pin '+i,pass:true});
  root.traverse(n=>{if(n instanceof THREE.Mesh)n.geometry.dispose()});
 }
 const encoded:Record<string,string>={};for(const [p,b]of Object.entries(files)){let s='';for(let i=0;i<b.length;i+=32768)s+=String.fromCharCode(...b.subarray(i,i+32768));encoded[p]=btoa(s)}out.samplerResult={status:'PHYSICAL_MODEL_SAMPLES_EXECUTED_PENDING_VISUAL_AND_RECEIVER_QUALIFICATION',manifest,checks,files:encoded};out.samplerDone=true;
}catch(e){out.samplerError=String(e instanceof Error?e.stack:e);out.samplerDone=true;}

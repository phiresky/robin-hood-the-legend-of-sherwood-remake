/** Exercise the real standalone-asset descriptor loader with decoded PNGs, no GPU. */
import fs from 'node:fs/promises';import{resolve,join}from'node:path';import assert from'node:assert/strict';
import {decode}from'../../app/node_modules/fast-png/lib/index.js';import {prepareProjectionAsset}from'../../app/src/projection-library.ts';import{TextureDisplay}from'../../app/src/texture-display.ts';
globalThis.document={createElementNS:(_ns,_tag)=>{const listeners=new Map();return{width:0,height:0,addEventListener(type,fn){listeners.set(type,fn);},removeEventListener(type){listeners.delete(type);},set src(url){this._src=url;fetch(url).then(r=>r.arrayBuffer()).then(bytes=>{const image=decode(new Uint8Array(bytes));this.width=image.width;this.height=image.height;this.naturalWidth=image.width;this.naturalHeight=image.height;this.data=image.data;listeners.get('load')?.call(this,{type:'load',target:this});}).catch(error=>listeners.get('error')?.call(this,{type:'error',error,target:this}));},get src(){return this._src;}};}};
globalThis.self=globalThis;globalThis.ProgressEvent=class{constructor(type,data){this.type=type;Object.assign(this,data);}};globalThis.createImageBitmap=async(blob)=>{const i=decode(new Uint8Array(await blob.arrayBuffer()));return{width:i.width,height:i.height,data:i.data,close(){}};};
const root=resolve('.'),base=join(root,'level-editor/work/active/croisement03/recovery-oct12-v1');
const transferred=join(base,'root-current-clock-source-transfer-oct20-v1/level-editor/library'),payload=join(base,'root-trio-metadata-transfer-oct20-v1/installed-source-packet');
const read=async name=>{try{return await fs.readFile(join(transferred,name));}catch(error){if(error.code!=='ENOENT')throw error;return fs.readFile(join(payload,name));}};
const dir=(prefix='')=>({kind:'directory',getDirectoryHandle:async name=>dir(prefix+name+'/'),getFileHandle:async name=>({getFile:async()=>new File([await read(prefix+name)],name)})});
const scene=JSON.parse(await read('scenes/croisement03.rhlos-map.json')),rows=[];
for(const id of ['croisement03-tree-12','croisement03-tree-13','croisement03-tree-14']){
 const ref=scene.assetSources.find(x=>x.id===id),descriptor=JSON.parse(await read(ref.descriptor));
 const asset=await prepareProjectionAsset(dir(),ref,'Croisement03',ref,undefined,descriptor);
 const display=new TextureDisplay();display.apply(asset.asset);let meshes=0;asset.asset.traverse(o=>{if(o.isMesh)meshes++;});
 rows.push({id,sources:[...asset.sources.keys()],meshes});
}
const result={status:'PASS_INSTALLED_TRIO_PROJECTION_LOADER_AND_TEXTURE_DISPLAY_CPU',rows,limits:['Actual pinned descriptors and PNG decoding; no GPU or current live-editor claim.']};
await fs.writeFile(join(base,'trio-installed-loader-cpu-oct21-v1.json'),JSON.stringify(result,null,2)+'\n');console.log(result);

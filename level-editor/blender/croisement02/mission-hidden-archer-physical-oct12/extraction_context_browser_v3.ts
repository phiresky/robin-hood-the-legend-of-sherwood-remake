import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { bindNativeExtractionContext, prepareNativeExtractionContext } from "../../../app/src/native-extraction-context.ts";
import { nativeEffectCamera, renderPhysicalEffect } from "../../../app/src/native-physical-effect-preview.ts";
import { TextureDisplay } from "../../../app/src/texture-display.ts";
const digest = async (b: Uint8Array) => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", b))).map(v=>v.toString(16).padStart(2,"0")).join("");
async function bytes(pin: {path:string;sha256:string}) { const r=await fetch('/@fs'+pin.path);if(!r.ok)throw Error('HTTP '+r.status);const b=new Uint8Array(await r.arrayBuffer());if(await digest(b)!==pin.sha256)throw Error('Pin drift '+pin.path);return b; }
async function png(pin: {path:string;sha256:string}) {const b=await bytes(pin),im=await createImageBitmap(new Blob([b],{type:'image/png'})),c=document.createElement('canvas');c.width=im.width;c.height=im.height;const ctx=c.getContext('2d')!;ctx.drawImage(im,0,0);const out=ctx.getImageData(0,0,c.width,c.height).data;im.close();return out;}
function image(p:{width:number;height:number;data:Uint8Array}) {const c=document.createElement('canvas');c.width=p.width;c.height=p.height;c.getContext('2d')!.putImageData(new ImageData(new Uint8ClampedArray(p.data),p.width,p.height),0,0);return c.toDataURL();}
export async function runExtraction(configPin:{path:string;sha256:string}) {
 const config=JSON.parse(new TextDecoder().decode(await bytes(configPin)));const level=JSON.parse(new TextDecoder().decode(await bytes(config.level)));if(await digest(new TextEncoder().encode(JSON.stringify(level.animations[config.owner.index])))!==config.owner.sha256)throw Error('Native source identity drift');const renderer=new THREE.WebGLRenderer({antialias:false,alpha:true});renderer.setPixelRatio(1);renderer.outputColorSpace=THREE.SRGBColorSpace;
 const captures:any[]=[],results:any[]=[];const capture=(name:string,p:any)=>captures.push({name,image:image(p)});
 try {
  for (const [name,z,alpha,visible] of [['opaque-front',1,255,false],['alpha-hole',1,0,true],['opaque-behind',-1,255,true]] as const) {
   const owner=new THREE.Scene(),depth=new THREE.Scene();const m=new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.MeshBasicMaterial({color:0xff0000}));owner.add(m);
   const tex=new THREE.DataTexture(new Uint8Array([255,255,255,alpha]),1,1);tex.needsUpdate=true;const mat=new THREE.MeshBasicMaterial({map:tex,alphaTest:.5,colorWrite:false});const r=new THREE.Mesh(new THREE.PlaneGeometry(2,2),mat);r.position.z=z;depth.add(r);const camera=new THREE.OrthographicCamera(-1,1,1,-1,.1,20);camera.position.z=5;camera.lookAt(0,0,0);camera.updateMatrixWorld(true);
   const p=renderPhysicalEffect(renderer,owner,camera,1,1,false,depth);capture('witness-'+name,p);if((p.data[3]===255)!==visible)throw Error('GPU depth witness failed '+name);
   m.geometry.dispose();(m.material as THREE.Material).dispose();r.geometry.dispose();mat.dispose();tex.dispose();
  }
  for(const row of config.frames){
   const model=await bytes(row.model),manifest=await bytes(row.components);const manager=new THREE.LoadingManager();manager.setURLModifier(url=>{if(url.startsWith('blob:')||url.startsWith('data:'))return url;throw Error('Embedded resources required');});const loaded=await new GLTFLoader(manager).parseAsync(model.buffer,'');
   const binding={source_kind:'map-animation',target_index:config.owner.index,target_sha256:config.owner.sha256,source:{model_sha256:row.model.sha256}} as any;
   const context=await bindNativeExtractionContext({object:loaded.scene,binding,modelBytes:model,manifestBytes:manifest,manifestSha256:row.components.sha256,parserJson:loaded.parser.json,associations:loaded.parser.associations as any});
   const display=new TextureDisplay();display.smooth=false;display.apply(loaded.scene);const mixer=new THREE.AnimationMixer(loaded.scene);mixer.clipAction(loaded.animations[0]!).play();mixer.setTime(row.clip_time);loaded.scene.updateMatrixWorld(true);
   const prepared=prepareNativeExtractionContext(context,loaded.scene,binding),scene=new THREE.Scene(),owner=new THREE.Scene(),depth=new THREE.Scene();scene.add(loaded.scene);owner.add(prepared.owner);depth.add(prepared.depth);
   const view=nativeEffectCamera(new THREE.Box3().setFromObject(loaded.scene),35,{x:490,y:9,width:36,height:31});
   const full=renderPhysicalEffect(renderer,scene,view.camera,36,31),isolated=renderPhysicalEffect(renderer,owner,view.camera,36,31),extracted=renderPhysicalEffect(renderer,owner,view.camera,36,31,false,depth);
   capture(`phase-${row.frame}-full`,full);capture(`phase-${row.frame}-isolated-owner`,isolated);capture(`phase-${row.frame}-extracted-owner`,extracted);
   const source=await png(row.native),scope=await png(row.scope),background=await png(config.background);const differences={ownerAlpha:0,ownerColor:0,fullColor:0,isolatedExtra:0};const witnesses:any[]=[];
   for(let i=0;i<36*31;i++){if(!scope[i*4+3])continue;const own=source[i*4+3]!>0;let mismatch=false;if((extracted.data[i*4+3]!>0)!==own){differences.ownerAlpha++;mismatch=true;}if(own&&[0,1,2,3].some(c=>extracted.data[i*4+c]!==source[i*4+c])){differences.ownerColor++;mismatch=true;}const expected=own?source:background;if([0,1,2,3].some(c=>full.data[i*4+c]!==expected[i*4+c])){differences.fullColor++;mismatch=true;}if(!own&&isolated.data[i*4+3])differences.isolatedExtra++;if(mismatch)witnesses.push({x:490+i%36,y:9+Math.floor(i/36),own,source:[...source.slice(i*4,i*4+4)],full:[...full.data.slice(i*4,i*4+4)],extracted:[...extracted.data.slice(i*4,i*4+4)]});}
   results.push({frame:row.frame,differences,witnesses,model_sha256:row.model.sha256});prepared.dispose();mixer.stopAllAction();mixer.uncacheRoot(loaded.scene);const textures=new Set<THREE.Texture>(),materials=new Set<THREE.Material>();loaded.scene.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();for(const m of Array.isArray(o.material)?o.material:[o.material]){materials.add(m);for(const v of Object.values(m))if(v instanceof THREE.Texture)textures.add(v);}}});textures.forEach(t=>t.dispose());materials.forEach(m=>m.dispose());
  }
  return {status:'PASS_CAPTURED_PENDING_FIDELITY_REVIEW',sampling:'NEAREST_DIAGNOSTIC_CURRENT_SMOOTH_DEFAULT_REMAINS_HOLD',qualification:results.every(r=>!r.differences.ownerAlpha&&!r.differences.ownerColor&&!r.differences.fullColor)?'EXACT_FIXED_SCOPE_RGBA':'DIFFERENCES_REQUIRE_REVIEW',results,captures,limits:['No geometry or inferred rear appearance approval.','Isolated extras are diagnostic; actual extraction retains receiver depth.','No source-order composition consumer change or whole-map completion claim.']};
 } finally {renderer.dispose();renderer.forceContextLoss();}
}

/** Private production-loader lifecycle checks for reviewed discrete phase contracts. */
import * as THREE from 'three';
import { StateDelivery } from '../../../app/src/state-delivery.ts';
import { NativeStatePresentation } from '../../../app/src/native-state-presentation.ts';
import { SceneAssetLoader } from '../../../app/src/scene-assets.ts';
import { TextureDisplay } from '../../../app/src/texture-display.ts';
import type { StateDeliveryContract } from '../../../shared/src/state-delivery.ts';
type Pin = {path:string;sha256:string};
function check(value:unknown,label:string):asserts value {if(!value)throw Error(label)}
async function hash(bytes:Uint8Array){return [...new Uint8Array(await crypto.subtle.digest('SHA-256',new Uint8Array(bytes)))].map(b=>b.toString(16).padStart(2,'0')).join('')}
export async function runDiscretePhases(configPin:Pin,planPin:Pin) {
 const checked=async(p:Pin)=>{const r=await fetch('/@fs'+p.path);check(r.ok,'Missing '+p.path);const b=new Uint8Array(await r.arrayBuffer());check(await hash(b)===p.sha256,'Changed '+p.path);return b};
 const json=async(p:Pin)=>JSON.parse(new TextDecoder().decode(await checked(p)));
 const config=await json(configPin),plan=await json(planPin);check(config.bindings.length===10,'Ten occurrences required');
 const modelPins=new Map<string,Pin>(Object.entries(config.models));
 function directory(prefix=''):FileSystemDirectoryHandle{return {async getDirectoryHandle(name:string){check(!name.includes('/')&&name!=='.'&&name!=='..','Unsafe directory');return directory(prefix+name+'/')},async getFileHandle(name:string){const pin=modelPins.get(prefix+name);check(pin,'Unknown model '+prefix+name);return {async getFile(){return new File([new Uint8Array(await checked(pin))],name)}}}} as unknown as FileSystemDirectoryHandle}
 const renderer=new THREE.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true});renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.toneMapping=THREE.NoToneMapping;renderer.setClearColor(0x303030,1);document.body.append(renderer.domElement);
 const display=new TextureDisplay(),scene=new THREE.Scene();let loads=0,disposals=0;
 const delivery=new StateDelivery(root=>{const loader=new SceneAssetLoader(root);return {async load(binding){const result=await loader.load(binding);display.apply(result,renderer.capabilities.getMaxAnisotropy());loads++;return result},dispose(){disposals++;loader.dispose()}}});scene.add(delivery.physical);
 const baseline=new NativeStatePresentation();
 const captures:{name:string;image:string}[]=[],results:unknown[]=[];
 const nativeRead=async(resource:Pin)=>{const pin=config.native_resources[resource.path];check(pin&&pin.sha256===resource.sha256,'Unknown source '+resource.path);return checked(pin)};
 function capture(row:any,phase:string,label=phase){
  const view=plan.rows.find((r:any)=>r.key===row.profile+'-'+phase).native;
  const aspect=view.width/view.height,camera=new THREE.OrthographicCamera(-view.ortho_scale/2,view.ortho_scale/2,view.ortho_scale/2/aspect,-view.ortho_scale/2/aspect,.01,30000);
  const matrix=new THREE.Matrix4().fromArray(view.camera_matrix.flat()).transpose().premultiply(new THREE.Matrix4().makeRotationX(-Math.PI/2));
  camera.matrixAutoUpdate=false;camera.matrix.copy(matrix);camera.matrixWorld.copy(matrix);camera.matrixWorldInverse.copy(matrix).invert();scene.updateMatrixWorld(true);const active=delivery.physical.children.find(g=>g.visible);check(active,'No visible model');const bounds=new THREE.Box3().setFromObject(active),depths:number[]=[];for(const x of[bounds.min.x,bounds.max.x])for(const y of[bounds.min.y,bounds.max.y])for(const z of[bounds.min.z,bounds.max.z])depths.push(-new THREE.Vector3(x,y,z).applyMatrix4(camera.matrixWorldInverse).z);camera.near=Math.max(.01,Math.min(...depths)-1);camera.far=Math.max(...depths)+1;camera.updateProjectionMatrix();renderer.setSize(view.width,view.height);renderer.render(scene,camera);
  captures.push({name:row.family_id+'-'+label+'-physical',image:renderer.domElement.toDataURL('image/png')});
 }
 try {
  for(const [index,row] of config.bindings.entries()){
   const c=await json(row.contract) as StateDeliveryContract,old=[...delivery.physical.children];
   const source={name:row.mission,data:await json(row.mission_source.data),level:await json(row.mission_source.level),camera:row.mission_source.camera};
   check(await delivery.set(c,source,directory(),nativeRead),'Load failed');
   check(await baseline.set(c.native,source,nativeRead),'Baseline load failed');baseline.setPlaying(true);
   check(old.every(g=>g.parent===null),'Old phase still attached');check(disposals===index,'Retired loader leak');
   const groups=delivery.physical.children;check(groups.length===5,'Missing phase groups');check(groups.every(g=>g.children.length===1),'Missing model');
   delivery.selectMode('physical-motion');
   const visible=(expected:number)=>check(groups.every((g,i)=>g.visible===(i===expected)),'Wrong visible phase');visible(0);capture(row,'initial');
   delivery.activate(row.family_id);delivery.setPlaying(true);
   for(let tick=0;tick<=8;tick++){
    check(delivery.familyTick(row.family_id)===tick,'Clock drift');visible(tick<5?2+Math.floor(tick/2):1);
    if(tick===0)capture(row,'transition-0');if(tick===2)capture(row,'transition-1');if(tick===4)capture(row,'applied','transition-2');if(tick===5)capture(row,'applied');
    delivery.advance(1/25);baseline.advance(1/25);
   }
   delivery.setPlaying(false);delivery.seekFamily(row.family_id,2);visible(3);
   delivery.selectMode('physical-endpoint');visible(0);delivery.selectMode('physical-motion');visible(3);
   delivery.reset(row.family_id);visible(0);check(await hash(delivery.native.pixels().data)===await hash(baseline.pixels().data),'Native reset drift');
   results.push({id:row.id,source_mission:delivery.native.mission,ticks:9,phases:4,terminal:5,reset_exact:true,mode_switch:true});
   (window as any).archerProgress={completed:index+1,total:10};
  }
  delivery.dispose();check(disposals===10,'Final loader leak');check(delivery.physical.children.length===0,'Final roots retained');check(loads===50,'Unexpected load count');
  return {status:'PASS_ACTUAL_PRODUCTION_DISCRETE_LIFECYCLE_PENDING_VISUAL_REVIEW',results,loads,disposals,captures,canonical_writes:false,limits:['No gameplay trigger execution or full scene receiver/actor composition claim.']};
 } finally {baseline.dispose();delivery.dispose();renderer.dispose();renderer.domElement.remove()}
}

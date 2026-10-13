import * as THREE from 'three';
import {decode,encode} from 'fast-png';
import {NativeActorComposition} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/native-actor-composition.ts';
import {queryActorMasks} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/native-actor-source.ts';
import {decodeActorMask} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/native-actor-pixels.ts';
const out=window as any,checks:any[]=[],files:Record<string,string>={},cards:any[]=[];
const hash=async(b:Uint8Array)=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b))).map(x=>x.toString(16).padStart(2,'0')).join('');
const check=(name:string,pass:boolean,detail:any={})=>{checks.push({name,pass,...detail});if(!pass)throw Error(name+' '+JSON.stringify(detail));};
const same=(a:any,b:any)=>JSON.stringify(a)===JSON.stringify(b);
const identity=(a:any)=>a.source?({'map_animations':'map-animation','targets':'mission-target'}[a.source.family]??a.source.family)+':'+a.source.index:'native-runtime:'+Object.keys(a.id)[0]+':'+Object.values(a.id)[0];
let renderer:THREE.WebGLRenderer|undefined,composition:NativeActorComposition|undefined;
try{
 const cfg=await(await fetch('/sampling-input?path=actor-config.json')).json();
 const read=async(n:string)=>{const p=cfg.inputs[n];if(!p)throw Error('Unlisted '+n);const r=await fetch('/sampling-input?path='+encodeURIComponent(p.path));if(!r.ok)throw Error('InputHTTP');const b=new Uint8Array(await r.arrayBuffer());check('Input '+n,await hash(b)===p.sha256);return b;};
 const json=async(n:string)=>JSON.parse(new TextDecoder().decode(await read(n))),png=async(n:string)=>{const p=decode(await read(n));check('RGBA8 '+n,p.depth===8&&p.channels===4);return{width:p.width,height:p.height,data:new Uint8Array(p.data)}};
 const rawbytes=await read('observation'),raw=JSON.parse(new TextDecoder().decode(rawbytes)),binding=await json('binding'),level=await json('level');
 check('Exact observed Emb05 authority',raw.mission==='Emb05_FoB_MP'&&await hash(rawbytes)===binding.observation_sha256&&raw.samples.length===57&&raw.inventory.length===127);
 const ranks=new Map(raw.inventory.map((a:any)=>[identity(a),a.creation_serial]));check('Complete observed unique rank inventory',ranks.size===127&&new Set(ranks.values()).size===127);
 check('All normalized identities retain observed serials',binding.full_observed_creation_ranks.every((a:any)=>ranks.get(a.identity)===a.creation_serial));
 for(const m of raw.masks){const mask=level.masks[m.index];check('Native decoded mask '+m.index,await hash(decodeActorMask(mask))===m.bitmap_sha256&&same(mask.box_size,[m.width,m.height])&&mask.layer===m.layer&&mask.mask_type===m.type);}
 const background=await png('static'),native=[];for(let i=0;i<14;i++)native.push(await png('native'+i));const images=new Map();for(const sha of Object.keys(binding.resources))images.set(sha,await png('sprite-'+sha));
 renderer=new THREE.WebGLRenderer({antialias:false,alpha:true});composition=new NativeActorComposition({epoch:106,mission:'Emb05_FoB_MP',creationRanks:ranks as any,backgroundEffects:new Set()});
 const cpu=(bg:any,draws:any[])=>{const d=bg.data.slice();for(const row of draws){const p=row.pixels;for(let y=0;y<p.height;y++)for(let x=0;x<p.width;x++){const dx=x+Math.floor(row.x),dy=y+Math.floor(row.y);if(dx<0||dy<0||dx>=bg.width||dy>=bg.height)continue;const s=(y*p.width+x)*4,j=(dy*bg.width+dx)*4,a=p.data[s+3];if(!a)continue;if(row.shadow&&row.shadow.rgb.every((v:number,k:number)=>v===p.data[s+k])){const factor=Math.floor((100-row.shadow.strength_percent)*256/100);for(let k=0;k<3;k++){const bits=k===1&&row.shadow.pixel_format==='rgb565'?6:5,v=((d[j+k]>>(8-bits))*factor)>>8;d[j+k]=(v<<(8-bits))|(v>>(2*bits-8));}}else{if(a!==255)throw Error('Nonbinary source');d.set(p.data.subarray(s,s+4),j);}}}return d;};
 let number=0;
 for(const snapshot of binding.snapshots){
  const observed=raw.samples[snapshot.tick];check('Observed tick/frame '+snapshot.tick,observed.tick_after_init===snapshot.tick&&same(snapshot.source1,observed.source1)&&same(snapshot.mask_active,observed.mask_active));
  for(const drawHidden of [false,true]){
   out.samplerProgress={tick:snapshot.tick,drawHidden};const actors=[];
   for(const a of snapshot.actors){
    const actual=observed.actors.find((v:any)=>identity(v)===a.identity);check('Actual actor binding '+snapshot.tick+'/'+a.identity+'/'+drawHidden,!!actual&&actual.creation_serial===a.creation_serial&&actual.active===a.active&&same(a.screen_box,actual.sprite.world_bounds)&&same(a.map_position,[actual.map.x,actual.map.y])&&same(a.mask_ids,actual.mask_ids_in_query_order)&&actual.sprite.row===a.sprite.row&&actual.sprite.frame===a.sprite.frame&&actual.sprite.bank_id===a.sprite.bank_id&&actual.sprite.cache_key===a.sprite.cache_key&&actual.sprite.display_depth===a.display_order&&actual.position_interface.layer===a.layer&&same(actual.outline_colors,a.outline_colors)&&actual.sprite.display_order_ref===null&&!actual.blipped&&!actual.hidden_in_building);
    const pixels=images.get(a.sprite.png_sha256);check('Observed exact frame geometry '+a.identity,same(actual.sprite.frame_size,[pixels.width,pixels.height])&&same(a.screen_origin,a.screen_box.slice(0,2)));
    const q={layer:a.layer,mapPosition:a.map_position,screenOrigin:a.screen_origin,drawHidden,outlineColor:a.outline_colors[0],depth:16,shadowKey:31,shadowStrength:40};const masks=queryActorMasks(level.masks,snapshot.mask_active,{layer:q.layer,mapPosition:q.mapPosition},a.screen_box,[28,22]);check('Observed mask query '+snapshot.tick+'/'+a.identity+'/'+drawHidden,same(masks.map(m=>Number(m.id.slice(5))),a.mask_ids));
    actors.push({identity:a.identity,active:a.active,displayOrder:a.display_order,maskQuery:q,masks,sprite:{visible:true,frame:{legacy:true,pixels}}});
   }
   const source=observed.source1;check('Observed source1 active',source.active&&source.sprite.row===0&&source.sprite.frame>=0&&source.sprite.frame<14);
   const element={source:{kind:'map-animation',index:1},display_order:source.sprite.display_depth,sort_position:[source.map.x,source.map.y],polyline:level.animations[1].display_polyline};
   const loop={revision:snapshot.tick,mission:'Emb05_FoB_MP',origin:[594,659],background,draws:[{element,frame:source.sprite.frame,sourceTick:snapshot.tick,sourceActive:true,pixels:native[source.sprite.frame],x:0,y:0}]};const current={epoch:106,mission:'Emb05_FoB_MP',tick:snapshot.tick,actors};const prepared=composition.prepare(loop as any,current as any),result=composition.compose(renderer,loop as any,current as any);
   const active=snapshot.actors.filter((a:any)=>a.active);check('All actual active guards behind Tree42 polyline',active.length===3&&active.every((a:any)=>a.map_position[1]<1031));active.sort((a:any,b:any)=>Math.fround(a.display_order)-Math.fround(b.display_order)||a.creation_serial-b.creation_serial);const ids=active.map((a:any)=>a.identity).concat('map-animation:1');check('Observed scalar+source order '+snapshot.tick+'/'+drawHidden,same(result.identities,ids));check('Actual inactive soldier9 absent',!result.identities.includes('soldiers:9'));
   const expected=cpu(background,prepared.draws);let diff=0;for(let i=0;i<expected.length;i++)if(expected[i]!==result.pixels.data[i])diff++;check('GPU byte-space oracle '+snapshot.tick+'/'+drawHidden,diff===0,{mismatched_bytes:diff});
   const path='case-'+String(number++).padStart(3,'0')+'.png',p=encode({width:result.pixels.width,height:result.pixels.height,data:result.pixels.data,channels:4,depth:8});let text='';for(let i=0;i<p.length;i+=32768)text+=String.fromCharCode(...p.subarray(i,i+32768));files[path]=btoa(text);cards.push({tick:snapshot.tick,phase:source.sprite.frame,probe:drawHidden?'conditional-outlined':'conditional-hidden',path,sha256:await hash(p),identities:result.identities,actor_receipts:result.actors,observed_actors:snapshot.actors.map((a:any)=>({identity:a.identity,active:a.active,screen_origin:a.screen_origin,sprite:a.sprite,mask_ids:a.mask_ids}))});
  }
 }
 out.samplerResult={status:'OBSERVED_EMB05_ACTOR_GPU_CONDITIONAL_PASS_PENDING_ROOT_REVIEW',checks,cards,files,scope:cfg.scope,limits:cfg.limits};
}catch(e){out.samplerError=String(e instanceof Error?e.stack:e);}finally{composition?.dispose();renderer?.dispose();out.samplerDone=true;}

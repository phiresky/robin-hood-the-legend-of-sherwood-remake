import * as THREE from 'three';
import {decode,encode} from 'fast-png';
import {NativeActorComposition} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/native-actor-composition.ts';
import {bindInitialActorSource,queryActorMasks} from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/native-editor-delivery/level-editor/app/src/native-actor-source.ts';
const out=window as any,checks:any[]=[],files:Record<string,string>={},cards:any[]=[];
const check=(name:string,pass:boolean,detail:any={})=>{checks.push({name,pass,...detail});if(!pass)throw Error(name+' '+JSON.stringify(detail));};
const hash=async(b:Uint8Array)=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b))).map(x=>x.toString(16).padStart(2,'0')).join('');
let renderer:THREE.WebGLRenderer|undefined,composition:NativeActorComposition|undefined;
try{
 const cfg=await(await fetch('/sampling-input?path=actor-config.json')).json();
 const read=async(name:string)=>{const p=cfg.inputs[name];if(!p)throw Error('Unlisted input');const r=await fetch('/sampling-input?path='+encodeURIComponent(p.path));if(!r.ok)throw Error('Input HTTP '+p.path);const b=new Uint8Array(await r.arrayBuffer());check('Pinned input '+name,await hash(b)===p.sha256);return b;};
 const json=async(n:string)=>JSON.parse(new TextDecoder().decode(await read(n)));
 const png=async(n:string)=>{const p=decode(await read(n));check('RGBA8 '+n,p.depth===8&&p.channels===4);return {width:p.width,height:p.height,data:new Uint8Array(p.data)};};
 const level=await json('level'),mission=await json('mission'),contract=(await json('contract')).native,fixture=await json('fixture');
 const binding=await bindInitialActorSource({name:'S03_FoB_MP',data:mission,level,camera:{elevation_deg:35} as any},contract,17);
 check('Full construction rank resolves source1 and actor probe',binding.authority.creationRanks.has('map-animation:1')&&binding.authority.creationRanks.has('soldiers:0'));
 try{await bindInitialActorSource({name:'Emb05_FoB_MP',data:mission,level,camera:{elevation_deg:35}as any},{...contract,mission:'Emb05_FoB_MP'},17);throw Error('Accepted unsupported mission')}catch(e){check('Unaudited Emb05 actor authority rejected',String(e).includes('does not cover'));}
 const background=await png('static'),native=[];for(let i=0;i<14;i++)native.push(await png('native'+i));
 const actorPixels={...fixture.source,data:new Uint8Array(fixture.source.data)},originalActor=actorPixels.data.slice();
 const element=contract.elements.find((e:any)=>e.source.kind==='map-animation'&&e.source.index===1);check('Source1 metadata present',!!element);
 renderer=new THREE.WebGLRenderer({antialias:false,alpha:true});composition=new NativeActorComposition(binding.authority);
 // Independent byte-space composition reference; masked actor pixels are separately checked by the existing packed oracle.
 const cpu=(bg:any,draws:any[])=>{const d=bg.data.slice();for(const row of draws){const p=row.pixels;for(let y=0;y<p.height;y++)for(let x=0;x<p.width;x++){const dx=x+Math.floor(row.x),dy=y+Math.floor(row.y);if(dx<0||dy<0||dx>=bg.width||dy>=bg.height)continue;const s=(y*p.width+x)*4,j=(dy*bg.width+dx)*4,a=p.data[s+3];if(!a)continue;if(row.shadow&&row.shadow.rgb.every((v:number,k:number)=>v===p.data[s+k])){const factor=Math.floor((100-row.shadow.strength_percent)*256/100);for(let k=0;k<3;k++){const bits=k===1&&row.shadow.pixel_format==='rgb565'?6:5,v=((d[j+k]>>(8-bits))*factor)>>8;d[j+k]=(v<<(8-bits))|(v>>(2*bits-8));}}else{if(a!==255)throw Error('Nonbinary source alpha');d.set(p.data.subarray(s,s+4),j);}}}return d;};
 const probes=[
  {name:'behind-hidden',point:[760,900],drawHidden:false,layer:0,active:true},
  {name:'behind-outline',point:[760,900],drawHidden:true,layer:0,active:true},
  {name:'on-display-line',point:[621,1031],drawHidden:true,layer:0,active:true},
  {name:'ahead-display-line',point:[760,1034],drawHidden:true,layer:0,active:true},
  {name:'other-layer',point:[760,900],drawHidden:true,layer:1,active:true},
  {name:'inactive-actor',point:[760,900],drawHidden:true,layer:0,active:false},
 ];
 let number=0;
 for(let phase=0;phase<14;phase++)for(const probe of probes){
  out.samplerProgress={phase,probe:probe.name};
  const q={layer:probe.layer,mapPosition:probe.point,screenOrigin:[746,820],drawHidden:probe.drawHidden,outlineColor:0xf800,depth:16,shadowKey:31,shadowStrength:40};
  const masks=queryActorMasks(binding.masks,binding.membership,{layer:q.layer,mapPosition:q.mapPosition as any},[746,820,746+actorPixels.width,820+actorPixels.height],binding.gridSize);
  check('Projectile-only mask129 excluded',!masks.some((m:any)=>m.id==='mask:129'));
  const actor={identity:'soldiers:0',active:probe.active,displayOrder:Math.fround(probe.point[1]),maskQuery:q,masks,sprite:{visible:true,frame:{legacy:true,pixels:actorPixels}}};
  const loop={revision:phase,mission:'S03_FoB_MP',origin:[594,659],background,draws:[{element,frame:phase,sourceTick:phase*4,sourceActive:true,pixels:native[phase],x:0,y:0}]};
  const snapshot={epoch:17,mission:'S03_FoB_MP',tick:phase*4,actors:[actor]};
  const prepared=composition.prepare(loop as any,snapshot as any),result=composition.compose(renderer,loop as any,snapshot as any);
  const behind=probe.name!=='on-display-line'&&probe.name!=='ahead-display-line';const expectedIds=!probe.active?['map-animation:1']:behind?['soldiers:0','map-animation:1']:['map-animation:1','soldiers:0'];
  check('Explicit display order '+phase+'/'+probe.name,JSON.stringify(result.identities)===JSON.stringify(expectedIds),{actual:result.identities,expected:expectedIds});
  const expected=cpu(background,prepared.draws);let mismatch=0;for(let i=0;i<expected.length;i++)if(expected[i]!==result.pixels.data[i])mismatch++;
  check('GPU/independent byte composition '+phase+'/'+probe.name,mismatch===0,{mismatched_bytes:mismatch});
  check('Actor source bytes unchanged',originalActor.every((v:number,i:number)=>v===actorPixels.data[i]));
  const path='case-'+String(number++).padStart(3,'0')+'.png',pngBytes=encode({width:result.pixels.width,height:result.pixels.height,data:result.pixels.data,channels:4,depth:8});let str='';for(let i=0;i<pngBytes.length;i+=32768)str+=String.fromCharCode(...pngBytes.subarray(i,i+32768));files[path]=btoa(str);cards.push({phase,probe:probe.name,path,sha256:await hash(pngBytes),identities:result.identities,queried_masks:masks.map(m=>m.id),actor_receipts:result.actors});
 }
 const loop={revision:0,mission:'S03_FoB_MP',origin:[594,659],background,draws:[]};
 try{composition.prepare(loop as any,{epoch:16,mission:'S03_FoB_MP',tick:0,actors:[]});throw Error('Accepted retired epoch')}catch(e){check('Retired actor epoch rejected',String(e).includes('retired'));}
 out.samplerResult={status:'ACTOR_GPU_DIAGNOSTIC_PASS_PENDING_ROOT_REVIEW',checks,cards,files,scope:cfg.scope,limits:cfg.limits};
}catch(e){out.samplerError=String(e instanceof Error?e.stack:e);}finally{composition?.dispose();renderer?.dispose();out.samplerDone=true;}

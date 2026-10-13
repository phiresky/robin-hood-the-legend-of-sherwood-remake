import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {actorMaskApplies,prepareActorPixels} from '../../../../../level-editor/app/src/native-actor-pixels.ts';
import {behindDisplayPolyline,mergeNativeDisplay} from '../../../../../level-editor/app/src/native-display-merge.ts';
const O=import.meta.dirname,read=n=>JSON.parse(readFileSync(resolve(O,n))),hash=b=>createHash('sha256').update(b).digest('hex');
const level=read('level.json'),f=read('fixture.json'),source={...f.source,data:new Uint8Array(f.source.data)},original=source.data.slice();
const base={layer:0,mapPosition:[760,900],screenOrigin:[746,820],drawHidden:true,outlineColor:0xf800,depth:16,shadowKey:31,shadowStrength:40};
const historical=prepareActorPixels(source,{...base,...f.actor,screenOrigin:f.screenOrigin},[{id:'mask14',mask:level.masks[f.maskIndex],active:true}]);
const packed=Buffer.alloc(source.width*source.height*2);for(let i=0;i<source.width*source.height;i++){const d=historical.pixels.data;packed.writeUInt16LE(!d[i*4+3]?0x7c0:((d[i*4]>>3)<<11)|((d[i*4+1]>>2)<<5)|(d[i*4+2]>>3),i*2)}
assert.equal(hash(packed),f.expectedPackedSha256);assert.equal(historical.applied[0].outlined,f.expectedOutlined);
const mask=level.masks[42],cases=[];
for(const [x,y]of mask.character_polyline)for(const delta of [-.01,0,.01]){const point=[x,y+delta],expected=delta<0;assert.equal(actorMaskApplies(mask,true,0,point),expected);cases.push({kind:'character-line',point,expected});}
for(const [label,active,layer,m]of [['inactive',false,0,mask],['different-layer',true,1,mask],['projectile-only',true,0,level.masks[129]]]){assert.equal(actorMaskApplies(m,active,layer,[760,900]),false);cases.push({kind:label,expected:false});}
const contacts=[];for(const drawHidden of [false,true]){const q={...base,drawHidden},result=prepareActorPixels(source,q,[{id:'mask42',mask,active:true}]);assert(result.applied[0].cleared>0);if(drawHidden)assert(result.applied[0].outlined>0);contacts.push({query:q,applied:result.applied,rgba_sha256:hash(result.pixels.data),scope:'Deliberately translated native actor contact, not a sampled live actor position'});}
assert.deepEqual(source.data,original);
const line=level.animations[1].display_polyline;assert.deepEqual(line,[[621,1031],[958,1032]]);
for(const [x,y]of line)for(const delta of [-.01,0,.01]){const point=[x,y+delta],expected=delta<0;assert.equal(behindDisplayPolyline(line,point),expected);const actor={identity:'actor-case',rank:100,order:Math.fround(y+delta),mapPosition:point,polyline:[],draw:null},tree={identity:'map-animation:1',rank:1,order:0,mapPosition:[625,693],polyline:line,draw:null};const ids=mergeNativeDisplay([tree,actor]).rows.map(x=>x.identity);assert.deepEqual(ids,expected?['actor-case','map-animation:1']:['map-animation:1','actor-case']);cases.push({kind:'display-line-including-empty-art',point,expected,order:ids});}
const report={status:'CPU_BOUNDARY_AND_EXISTING_PACKED_ORACLE_PASS',historical_mask14:{packed_sha256:hash(packed),outlined:historical.applied[0].outlined,scope:f.scope},mask42_contacts:contacts,cases,limits:['Tree42 contact positions are deliberate test probes, not live actor snapshots.','S03 actor construction binding remains restricted; Emb05 has no qualified actor authority.','No GPU composition or source/static separation qualification claimed.','Event-clock interface does not alter actor masks or ranks.']};writeFileSync(resolve(O,'cpu-report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({status:report.status,cases:cases.length,contacts:contacts.length}));

const $=id=>document.getElementById(id);
const links=[['Head','Neck'],['Neck','Chest'],['Chest','Pelvis']];
for (const s of ['Left','Right']) {
  for (const [a,b] of [['Chest','Shoulder'],['Shoulder','Elbow'],['Elbow','Wrist'],['Pelvis','Hip'],['Hip','Knee'],['Knee','Ankle'],['Ankle','Toe']])
    links.push([['Chest','Pelvis'].includes(a)?a:s+' '+a,s+' '+b]);
}
links.push(['Grip','Tip']);
links.push(['Bow upper','Grip'],['Grip','Bow lower'],['Draw hand','Grip'],['Left Ankle','Heel L'],['Right Ankle','Heel R']);
const names=[...new Set(links.flat()),'Feather','Prop','Shield edge'];
for(const name of names) $('joint').add(new Option(name,name));
groupAnimations(Object.keys(source.actions).map(name=>[name,name]));
$('bank').textContent=source.bank.replace('.rhs.d','');
if(source.actions.WalkingUpright) $('action').value='WalkingUpright';
let traces=source.sample?.traces||{}, undo=[], frame=0, version=0, playing=false, timer;
if (source.sample) {
  if (names.includes(source.sample.joint)) $('joint').value=source.sample.joint;
  if (Number.isFinite(source.sample.pitch)) $('pitch').value=source.sample.pitch;
}
const action=()=>$('action').value, views=()=>source.actions[action()], joint=()=>$('joint').value;
const pitch=()=>Math.min(65,Math.max(10,+$('pitch').value||33));
const lengthOfClip=()=>views()[0].frames.length;
const marks=()=>traces[action()]?.[frame]||{};
const cells=[];
let images=[],previous=[],box,points=[],solutions={},yaw=5.1,elevation=17;
for(let d=0;d<16;d++){
  const el=document.createElement('article');
  el.innerHTML='<span>D'+String(d).padStart(2,'0')+'</span><small></small><canvas></canvas>';
  $('grid').append(el);
  const c=el.lastChild;
  c.oncontextmenu=e=>e.preventDefault();
  c.onpointerdown=e=>{
    if(!box||!images.length) return;
    if(playing){stop();rebuild()}
    const r=c.getBoundingClientRect();
    const xy=[box.x+(e.clientX-r.left)*box.w/r.width,box.y+(e.clientY-r.top)*box.h/r.height];
    const pose=((traces[action()]??={})[frame]??={});
    const obs=pose[joint()]??={};
    undo.push({obs,d,old:obs[d],action:action(),frame,joint:joint()});
    if(e.button===2) delete obs[d]; else obs[d]=xy;
    paint();
  };
  cells.push(c);
}
const cache=new Map();
async function decode([x,y,,,,png]){
  const canvas=document.createElement('canvas'), im=new Image();
  im.src='data:image/png;base64,'+png;
  await im.decode();
  const w=canvas.width=im.width,h=canvas.height=im.height;
  const ctx=canvas.getContext('2d');
  ctx.drawImage(im,0,0);
  const bitmap=ctx.getImageData(0,0,w,h);
  const rgba=bitmap.data;
  if(source.keyed) for(let j=0;j<rgba.length;j+=4){
    const r=rgba[j],g=rgba[j+1],b=rgba[j+2];
    if(r===0&&((g===251&&b===0)||(g===0&&b===255))) rgba[j+3]=0;
  }
  ctx.putImageData(bitmap,0,0);
  return {x,y,w,h,canvas,rgba};
}
function loadFrame(n){
  const key=action()+':'+n;
  if(!cache.has(key)){
    if(cache.size>=50)cache.delete(cache.keys().next().value);
    cache.set(key,Promise.all(views().map(v=>decode(v.frames[n]))));
  }
  return cache.get(key);
}
let currentAction;
let bakeWorker;
const hulls=new Map();
function stopBaking(){
  bakeWorker?.terminate();
  bakeWorker=null;
  $('bake').textContent='Build clip hulls';
}
function hullInput(ims){
  return [ims.map(({x,y,w,h,rgba})=>({x,y,w,h,rgba})),pitch(),$('refine').checked];
}
$('bake').onclick=async()=>{
  if(bakeWorker){stopBaking();return}
  if (!images.length) return;
  stop();
  const active=bakeWorker=new Worker(workerURL);
  const count=lengthOfClip();
  active.onerror=()=>{stopBaking();$('status').textContent='Hull worker failed'};
  // Prepare one clip in the background, keeping the UI usable while it runs.
  async function step(n){
    if(n===count){stopBaking();rebuild();return}
    $('bake').textContent='Stop '+(n+1)+' / '+count;
    const ims=await loadFrame(n);
    if(active!==bakeWorker)return;
    active.onmessage=e=>{
      if(active!==bakeWorker)return;
      hulls.set(n,e.data);
      if(frame===n){points=e.data;orbit()}
      step(n+1);
    };
    active.postMessage(hullInput(ims));
  }
  step(0);
};
async function show(n){
  if (currentAction!==action()) stopBaking();
  const serial=++version;worker?.terminate();worker=null;
  clearTimeout(timer);
  const count=lengthOfClip();
  frame=(n+count)%count;
  images=[];points=[];$('ply').disabled=$('obj').disabled=true;
  const [next,old]=await Promise.all([loadFrame(frame),$('ghost').checked&&frame>0?loadFrame(frame-1):[]]);
  if(serial!==version)return;
  images=next;previous=old;
  // Use one fixed viewport for every direction and frame of a clip.
  if(currentAction!==action()){
    currentAction=action();stopBaking();hulls.clear();
    const all=views().flatMap(v=>v.frames);
    const sizes=all.map(f=>{
      const bytes=atob(f[5].slice(0,32));
      return [16,20].map(o=>bytes.charCodeAt(o+2)*256+bytes.charCodeAt(o+3));
    });
    const radius=Math.max(32,...all.map((f,i)=>Math.max(-f[0],f[0]+sizes[i][0])))+6;
    const top=Math.min(...all.map(f=>f[1]))-8;
    box={x:-radius,y:top,w:2*radius,h:Math.max(...all.map((f,i)=>f[1]+sizes[i][1]))+5-top};
  }
  $('frame').max=count-1;$('frame').value=frame;
  $('count').textContent=(frame+1)+' / '+count;
  const [,,delay,distance,sound]=views()[0].frames[frame];
  $('info').textContent='Index '+frame+'   ·   Delay '+delay+'   ·   Travel '+distance+'   ·   Sound '+sound+'   ·   action_done '+views()[0].done;
  paint(); rebuild();
  if(playing)timer=setTimeout(()=>show(frame+1),40*(1+delay)/+$('speed').value);
}
function segment(ctx,a,b,color,width=2){
  ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
}
function skeleton(ctx,coords){
  if(!$('bones').checked)return;
  for(const [a,b] of links)if(coords[a]&&coords[b])segment(ctx,coords[a],coords[b],'#adfbe3c9');
}
function circle(ctx,x,y,r,color){
  ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
}
function paint(){
  if(!images.length)return;
  const zoom=+$('zoom').value;
  $('grid').style.setProperty('--tile',box.w*zoom+'px');
  solutions={};
  for(const [name,obs] of Object.entries(marks())){
    const result=solve(obs,pitch());
    if(result)solutions[name]=result;
  }
  const obs=marks()[joint()]||{},sol=solutions[joint()];
  $('metric').textContent=Object.keys(obs).length+' / 16 views · '+(sol?'RMS '+sol.rms.toFixed(2)+' px':'Mark at least two views');
  const errors=holdout(obs,pitch());
  const rms=Math.sqrt(errors.reduce((s,x)=>s+x*x,0)/errors.length);
  $('held').textContent=errors.length?'Even views predict '+errors.length+' odd · RMS '+rms.toFixed(2)+' px':'Add even and odd views to check predictions';
  $('undo').disabled=!undo.length;
  cells.forEach((c,d)=>{
    c.width=box.w*zoom;c.height=box.h*zoom;
    const ctx=c.getContext('2d'),view=camera(d,pitch());
    const screen=([x,y])=>[(x-box.x)*zoom,(y-box.y)*zoom];
    ctx.imageSmoothingEnabled=false;
    const draw=im=>ctx.drawImage(im.canvas,...screen([im.x,im.y]),im.w*zoom,im.h*zoom);
    if(previous.length){
      ctx.globalAlpha=.32;draw(previous[d]);
      const old={};
      for(const [name,obs] of Object.entries(traces[action()]?.[frame-1]||{})){
        const s=solve(obs,pitch());
        if(s)old[name]=screen(project(s.point,view));
      }
      skeleton(ctx,old);
      ctx.globalAlpha=1;
    }
    draw(images[d]);
    const coords={};
    for(const [name,s] of Object.entries(solutions))coords[name]=screen(project(s.point,view));
    skeleton(ctx,coords);
    c.previousElementSibling.textContent='';
    if(obs[d]){
      const [x,y]=screen(obs[d]);circle(ctx,x,y,6,'#122b29');circle(ctx,x,y,4,'#70ffca');
      if(sol)c.previousElementSibling.textContent=residual(sol.point,view,obs[d]).toFixed(1)+' px';
    }
    if(sol){
      const [x,y]=coords[joint()];
      segment(ctx,[x-9,y],[x+9,y],'#ffca76');segment(ctx,[x,y-9],[x,y+9],'#ffca76');
    }
  });
  orbit();
}
let worker;
const workerURL=URL.createObjectURL(new Blob([camera.toString(), '\n',carve.toString(),
  '\nonmessage=e=>postMessage(carve(...e.data))'],{type:'text/javascript'}));
function rebuild(){
  worker?.terminate();worker=null;
  points=[];$('ply').disabled=$('obj').disabled=true;
  orbit();
  if($('hull').checked&&hulls.has(frame)){
    points=hulls.get(frame);orbit();$('ply').disabled=$('obj').disabled=!points.length;
    $('status').textContent=points.length+' surface samples · drag to rotate';
    return;
  }
  if(playing||!$('hull').checked||!images.length){
    $('status').textContent=playing?'Pause to compute the visual hull.':'Landmarks only';
    return;
  }
  $('status').textContent='Intersecting 16 silhouettes…';
  const active=worker=new Worker(workerURL);
  worker.onmessage=e=>{
    if(active!==worker)return;
    points=e.data;hulls.set(frame,points);
    $('status').textContent=points.length+' surface samples · drag to rotate';
    $('ply').disabled=$('obj').disabled=!points.length;
    orbit();
  };
  worker.onerror=()=>{$('status').textContent='Hull worker failed'};
  worker.postMessage(hullInput(images));
}
function orbit(){
  if(!box)return;
  const c=$('orbit'),ctx=c.getContext('2d'),v=camera(yaw,elevation);
  const a=yaw*Math.PI/8,t=elevation*Math.PI/180;
  const depth=[Math.sin(a)*Math.cos(t),Math.sin(t),-Math.cos(a)*Math.cos(t)];
  const scale=Math.min(532/box.w,474/box.h);
  function screen(p){
    const [u,w]=project(p,v);
    return [285+u*scale,255+(w-box.y-box.h/2)*scale];
  }
  ctx.clearRect(0,0,c.width,c.height);
  for(let n=-30;n<=30;n+=10){
    segment(ctx,screen([n,0,-30]),screen([n,0,30]),'#2a3839');
    segment(ctx,screen([-30,0,n]),screen([30,0,n]),'#2a3839');
  }
  points.sort((a,b)=>dot(a,depth)-dot(b,depth));
  const rgb=$('rgb').checked;
  for(const p of points){
    const light=Math.max(0,Math.min(1,.4+.25*p[4]-.13*p[3]+.15*dot(p.slice(3),depth)));
    ctx.fillStyle=rgb?'rgb('+p[6]+','+p[7]+','+p[8]+')':'hsl(165 24% '+(20+light*60)+'%)';
    const [x,y]=screen(p);ctx.fillRect(x-scale*.65,y-scale*.65,scale*1.3,scale*1.3);
  }
  const coords={};
  for(const [name,s] of Object.entries(solutions))coords[name]=screen(s.point);
  skeleton(ctx,coords);
  if($('bones').checked)for(const [name,p] of Object.entries(coords))circle(ctx,...p,6,name===joint()?'#ffc46c':'#a0ffdf');
}
$('orbit').onpointerdown=e=>$('orbit').setPointerCapture(e.pointerId);
$('orbit').onpointermove=e=>{
  if(!$('orbit').hasPointerCapture(e.pointerId))return;
  yaw+=e.movementX*.04;elevation=Math.max(-85,Math.min(85,elevation+e.movementY*.4));orbit();
};
function stop(){playing=false;clearTimeout(timer);$('play').textContent='Play'}
function jump(n){stop();show(n)}
$('action').onchange=()=>jump(0);
$('prev').onclick=()=>jump(frame-1);
$('next').onclick=()=>jump(frame+1);
$('frame').oninput=e=>jump(+e.target.value);
$('play').onclick=()=>{
  if(playing){stop();rebuild()}
  else{playing=true;$('play').textContent='Pause';show(frame)}
};
$('undo').onclick=()=>{
  const entry=undo.pop();
  if(!entry)return;
  if(entry.old)entry.obs[entry.d]=entry.old;else delete entry.obs[entry.d];
  if (!Array.from($('action').options).some(o=>o.value===entry.action)) {
    $('category').value='';
    $('category').onchange();
  }
  $('action').value=entry.action;$('joint').value=entry.joint;jump(entry.frame);
};
$('rgb').onchange=orbit;
$('refine').onchange=$('pitch').onchange=()=>{stopBaking();hulls.clear();$('pitch').value=pitch();paint();rebuild()};
$('zoom').onchange=$('bones').onchange=$('joint').onchange=paint;
$('ghost').onchange=()=>show(frame);
$('hull').onchange=rebuild;
window.onkeydown=e=>{
  if(['SELECT','INPUT'].includes(e.target.tagName))return;
  if(e.key==='ArrowRight')jump(frame+1);
  if(e.key==='ArrowLeft')jump(frame-1);
};
function download(name,text){
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([text]));link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),3000);
}
$('obj').onclick=()=>download(action()+'-'+frame+'.obj',points.map(p=>'v '+p.slice(0,3).join(' ')).join('\n')+'\np '+points.map((_,i)=>i+1).join(' '));
$('ply').onclick=()=>{
  const header=['ply','format ascii 1.0','element vertex '+points.length,
    'property float x','property float y','property float z','property uchar red',
    'property uchar green','property uchar blue','end_header'];
  download(action()+'-'+frame+'.ply',
    header.concat(points.map(p=>[...p.slice(0,3),...p.slice(6)].join(' '))).join('\n')+'\n');
};
function exportData(){
  const poses={};
  for(const [a,frames] of Object.entries(traces)){
    poses[a]={};
    for(const [n,obs] of Object.entries(frames)){
      const v=source.actions[a][0],f=v.frames[n];
      const joints={};
      for(const [name,marks] of Object.entries(obs)) joints[name]=solve(marks,pitch());
      poses[a][n]={joints,delay:f[2],distance:f[3],sound:f[4],action_done:v.done};
    }
  }
  return {bank:source.bank,pitch:pitch(),axes:'X right, Y up, Z forward in direction 0, native pixel units',traces,poses};
}
$('save').onclick=()=>download(source.bank+'-trace.json',JSON.stringify(exportData(),null,2));
$('load').onclick=()=>$('file').click();
$('file').onchange=async e=>{
  try{
    const obj=JSON.parse(await e.target.files[0].text());
    if(obj.bank!==source.bank||!Number.isFinite(obj.pitch)||obj.pitch<10||obj.pitch>65)throw Error('Bank or camera mismatch');
    for(const [a,fs] of Object.entries(obj.traces))for(const [n,pose] of Object.entries(fs)){
      if(!source.actions[a]?.[0]?.frames[n])throw Error('Unknown action or frame');
      for(const [key,obs] of Object.entries(pose)){
        if(!names.includes(key))throw Error('Unknown landmark');
        for(const [d,xy] of Object.entries(obs))
          if(!/^(?:[0-9]|1[0-5])$/.test(d)||!Array.isArray(xy)||xy.length!==2||!xy.every(Number.isFinite))throw Error('Invalid mark');
      }
    }
    if(undo.length&&!confirm('Replace the current traces with this file?'))return;
    stopBaking();hulls.clear();traces=obj.traces;undo=[];$('pitch').value=obj.pitch;paint();rebuild();
  }catch(err){alert(err.message)}
  finally{e.target.value=''}
};
show(0);

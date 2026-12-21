// X right, Y up, Z forward (away in view 0). All lengths in native sprite pixels.
function camera(direction, pitch) {
  const a = direction * Math.PI / 8, p = pitch * Math.PI / 180;
  const c = Math.cos(a), s = Math.sin(a), t = Math.sin(p);
  return [[c, 0, s], [t*s, -Math.cos(p), -t*c]];
}
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const project = (point, view) => view.map(row => dot(row,point));

// Least squares over all marked views. Reweight isolated bad clicks in native pixels.
function solve(marks, pitch) {
  const observations = Object.entries(marks).map(([d,xy]) => ({view:camera(+d,pitch),xy}));
  if (observations.length < 2) return null;
  let point;
  for (let pass=0; pass<4; pass++) {
    const m = Array.from({length:3}, () => [0,0,0,0]);
    for (const {view,xy} of observations) {
      const w = point ? Math.min(1, 2 / residual(point,view,xy)) : 1;
      view.forEach((row,i) => {
        for (let j=0;j<3;j++)
          for (let k=0;k<4;k++) m[j][k] += w*row[j]*(k===3 ? xy[i] : row[k]);
      });
    }
    for (let i=0;i<3;i++) {
      const diag=m[i][i];
      if (diag<1e-8) return null;
      m[i]=m[i].map(x=>x/diag);
      for (let j=0;j<3;j++) if (i!==j) m[j]=m[j].map((x,k)=>x-m[j][i]*m[i][k]);
    }
    point=m.map(row=>row[3]);
  }
  const errors=observations.map(({view,xy})=>residual(point,view,xy));
  return {point,rms:Math.sqrt(errors.reduce((a,x)=>a+x*x,0)/errors.length),count:errors.length};
}
function residual(point,view,[u,v]) {
  const [x,y]=project(point,view);
  return Math.hypot(x-u,y-v);
}

// Keep the surface of an approximate visual hull. Missing coverage in up to two
// directions is allowed because rasterization clips small features differently.
function carve(images,pitch,refine=true) {
  const views=images.map((im,d)=>({...im,axes:camera(im.direction??d,pitch)}));
  const radius=Math.ceil(Math.max(...images.flatMap(im=>[Math.abs(im.x),Math.abs(im.x+im.w)])))+2;
  const h=Math.ceil(Math.max(...images.flatMap(im=>[Math.abs(im.y),Math.abs(im.y+im.h)]))/Math.cos(pitch*Math.PI/180))+2;
  const side=2*radius+3, stride=side*side;
  const grid=new Uint8Array(stride*(2*h+3)), points=[];
  for(let y=-h;y<=h;y++) for(let z=-radius;z<=radius;z++) for(let x=-radius;x<=radius;x++){
    let misses=0;
    for(const im of views) {
      const [a,b]=im.axes;
      const u=Math.floor(a[0]*x+a[2]*z-im.x),v=Math.floor(b[0]*x+b[1]*y+b[2]*z-im.y);
      if(u<0||v<0||u>=im.w||v>=im.h||!im.rgba[4*(v*im.w+u)+3]) {
        if(++misses>2) break;
      }
    }
    if(misses<=2) grid[(y+h+1)*stride+(z+radius+1)*side+x+radius+1]=1;
  }
  // Extract the boundary after each peel. Use an explicit camera depth test
  // so a sleeve on the front cannot vote on the color of the back.
  const offsets=[1,side,stride];
  const occupied=[];
  for(let i=0;i<grid.length;i++) if(grid[i]) occupied.push(i);
  const tilt=pitch*Math.PI/180;
  for(const im of views){
    const [c,,s]=im.axes[0];
    im.depth=[s*Math.cos(tilt),Math.sin(tilt),-c*Math.cos(tilt)];
    im.front=new Float32Array(im.w*im.h);
  }
  function pixel(p,im){
    const [a,b]=im.axes;
    const u=Math.floor(a[0]*p[0]+a[2]*p[2]-im.x);
    const v=Math.floor(b[0]*p[0]+b[1]*p[1]+b[2]*p[2]-im.y);
    return u<0||v<0||u>=im.w||v>=im.h ? -1 : v*im.w+u;
  }
  function depth(p,im){
    return p[0]*im.depth[0]+p[1]*im.depth[1]+p[2]*im.depth[2];
  }
  // Compare chromaticity with a dark-pixel floor plus a weaker brightness
  // term. A single outlier is common at the boundary of two materials.
  function difference(a,b){
    const dr=a[3]-b[3],dg=a[4]-b[4],db=a[5]-b[5],dl=a[6]-b[6];
    return dr*dr+dg*dg+db*db+dl*dl;
  }
  for(let pass=0;pass<=(refine?2:0);pass++){
    points.length=0;
    for(const im of views)im.front.fill(-Infinity);
    for(const i of occupied){
      if(!grid[i])continue;
      const nx=grid[i-1]-grid[i+1],ny=grid[i-stride]-grid[i+stride],nz=grid[i-side]-grid[i+side];
      if(!(nx||ny||nz))continue;
      const p=[i%side-radius-1,Math.floor(i/stride)-h-1,Math.floor(i/side)%side-radius-1,nx,ny,nz];
      points.push(p);
      for(const im of views){
        const j=pixel(p,im);
        if(j>=0)im.front[j]=Math.max(im.front[j],depth(p,im));
      }
    }
    const remove=[];
    for(const p of points){
      const samples=[];
      let nearest=null,bestDepth=-Infinity;
      for(const im of views){
        const k=pixel(p,im),j=4*k,rgba=im.rgba;
        if(k<0||!rgba[j+3])continue;
        const dz=depth(p,im)-im.front[k];
        if(dz>bestDepth){nearest=[rgba[j],rgba[j+1],rgba[j+2]];bestDepth=dz}
        if(dz < -0.85)continue;
        const r=rgba[j],g=rgba[j+1],b=rgba[j+2],sum=r+g+b;
        const f=255/(sum+60);
        samples.push([r,g,b,r*f,g*f,b*f,sum*.085]);
      }
      if(!samples.length){p.push(...nearest);continue}
      // Use the medoid to avoid blending unrelated colors across occlusions.
      let center,loss=Infinity;
      for(const a of samples){
        let cost=0;
        for(const b of samples)cost+=Math.min(3600,difference(a,b));
        if(cost<loss){loss=cost;center=a}
      }
      const rgb=[0,0,0];
      let weight=0,agree=0;
      for(const s of samples){
        const delta=difference(center,s);
        if(delta<900)agree++;
        const w=1/(1+delta/400);
        for(let i=0;i<3;i++)rgb[i]+=s[i]*w;
        weight+=w;
      }
      p.push(...rgb.map(x=>Math.round(x/weight)));
      if(pass<2&&refine&&samples.length>=4&&agree*2<=samples.length&&loss/samples.length>1150){
        const i=(p[1]+h+1)*stride+(p[2]+radius+1)*side+p[0]+radius+1;
        // Don't erase isolated details such as feathers and weapon shafts.
        if(offsets.reduce((n,k)=>n+grid[i-k]+grid[i+k],0)>=4)remove.push(i);
      }
    }
    if(!remove.length)break;
    for(const i of remove)grid[i]=0;
  }
  return points;
}

// A prediction check rather than a residual of the fitted observations.
function holdout(marks,pitch) {
  const training=Object.fromEntries(Object.entries(marks).filter(([d])=>d%2===0));
  const result=solve(training,pitch);
  if(!result)return [];
  return Object.entries(marks).filter(([d])=>d%2===1)
    .map(([d,xy])=>residual(result.point,camera(+d,pitch),xy));
}
if(typeof module!=='undefined')module.exports={camera,project,solve,holdout,carve};

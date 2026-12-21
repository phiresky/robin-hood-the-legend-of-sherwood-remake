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
function carve(images,pitch) {
  const views=images.map((im,d)=>({...im,axes:camera(d,pitch)}));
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
  for(let i=0;i<grid.length;i++) if(grid[i]){
    const nx=grid[i-1]-grid[i+1],ny=grid[i-stride]-grid[i+stride],nz=grid[i-side]-grid[i+side];
    if(nx||ny||nz) points.push([i%side-radius-1,Math.floor(i/stride)-h-1,Math.floor(i/side)%side-radius-1,nx,ny,nz]);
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

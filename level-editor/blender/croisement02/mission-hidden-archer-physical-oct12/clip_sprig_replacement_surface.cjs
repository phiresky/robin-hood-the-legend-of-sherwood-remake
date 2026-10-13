/** Preserve parent surfaces outside the actual projected receiver body. */
const fs=require('node:fs'),path=require('node:path');
const C=require('../../../shared/node_modules/clipper-lib');
const earcut=require('../../../shared/node_modules/earcut');
const scale=1e6;
const toPath=ring=>ring.map(([x,y])=>({X:Math.round(x*scale),Y:Math.round(y*scale)}));
const fromPath=ring=>ring.map(p=>[p.X/scale,p.Y/scale]);
const dir=process.argv[2],mode=process.argv[3]||'union';
if(mode==='union'){
 const triangles=JSON.parse(fs.readFileSync(path.join(dir,'receiver-projected-triangles.json')));
 const paths=triangles.map(toPath).filter(p=>Math.abs(C.Clipper.Area(p))>0);
 paths.forEach(p=>{if(!C.Clipper.Orientation(p))p.reverse()});
 const clip=new C.Clipper();clip.AddPaths(paths,C.PolyType.ptSubject,true);const result=new C.Paths();
 if(!clip.Execute(C.ClipType.ctUnion,result,C.PolyFillType.pftNonZero,C.PolyFillType.pftNonZero))throw Error('Union failed');
 fs.writeFileSync(path.join(dir,'receiver-projection-paths.json'),JSON.stringify({scale,paths:result.map(fromPath)}));
 console.log('union',result.length,'rings');
}else{
 const mask=JSON.parse(fs.readFileSync(path.join(dir,'receiver-projection-paths.json'))).paths.map(toPath);
 const inputs=JSON.parse(fs.readFileSync(path.join(dir,'parent-triangles.json')));const outputs=[];
 for(const input of inputs){
  const triangle=toPath(input.xy);if(!C.Clipper.Orientation(triangle))triangle.reverse();
  const clip=new C.Clipper();clip.AddPath(triangle,C.PolyType.ptSubject,true);clip.AddPaths(mask,C.PolyType.ptClip,true);const result=new C.PolyTree();
  if(!clip.Execute(C.ClipType.ctDifference,result,C.PolyFillType.pftNonZero,C.PolyFillType.pftNonZero))throw Error('Difference failed');
  const polys=C.JS.PolyTreeToExPolygons(result);const triangles=[];
  for(const p of polys){const rings=[p.outer,...p.holes].map(fromPath);const flat=earcut.flatten(rings),ids=earcut.default(flat.vertices,flat.holes,flat.dimensions);for(let j=0;j<ids.length;j+=3)triangles.push(ids.slice(j,j+3).map(i=>flat.vertices.slice(i*2,i*2+2)));}
  const area=triangles.reduce((n,t)=>n+Math.abs((t[1][0]-t[0][0])*(t[2][1]-t[0][1])-(t[1][1]-t[0][1])*(t[2][0]-t[0][0]))/2,0);
  outputs.push({key:input.key,triangles,retained_area:area});
 }
 fs.writeFileSync(path.join(dir,'parent-differences.json'),JSON.stringify(outputs));console.log('differences',outputs.length);
}

const assert = require("node:assert/strict");
const {camera,project,solve,holdout,carve}=require("./geometry.js");
const point=[-3.5,26,10];
const marks=Object.fromEntries(Array.from({length:16},(_,i)=>[i,project(point,camera(i,33))]));
assert.equal(solve({},33),null);
assert.equal(solve({0:marks[0]},33),null);
for(const observations of [marks,{0:marks[0],4:marks[4]}]){
  const result=solve(observations,33);
  for(let i=0;i<3;i++)assert.ok(Math.abs(result.point[i]-point[i])<1e-8);
}
assert.equal(holdout(marks,33).length,8);
assert.ok(Math.max(...holdout(marks,33))<1e-8);
const bad={...marks,3:[90,22]};
assert.ok(holdout(bad,33)[1]>60);
assert.ok(Math.abs(solve(bad,33).point[1]-point[1])<1);
const mask={x:-3,y:-3,w:6,h:6,rgba:new Uint8Array(144).fill(255)};
const blank={...mask,rgba:new Uint8Array(144)};
const views=Array(16).fill(mask);
assert.ok(carve(views,33).length>0);
views.fill(blank,0,3);
assert.equal(carve(views,33).length,0);
console.log("Passed projection, triangulation, held-out view, outlier and hull checks.");
const red=Uint8Array.from(mask.rgba,(_,i)=>i%4===0||i%4===3 ? 255 : 0);
const redViews=Array(16).fill({...mask,rgba:red});
const colored=carve(redViews,33);
assert.ok(colored.length>0);
assert.ok(colored.every(p=>p.slice(6).join(',')==='255,0,0'));
assert.deepEqual(colored,carve(redViews,33,false));

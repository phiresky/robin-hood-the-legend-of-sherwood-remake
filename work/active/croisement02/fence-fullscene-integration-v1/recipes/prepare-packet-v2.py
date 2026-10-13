"""Add two applied oblique terrain-contact views; preserve frozen V1."""
from pathlib import Path
import json,hashlib,shutil,subprocess
L=Path(__file__).resolve().parent.parent;S=L/'browser-packet-v1';D=L/'browser-packet-v2';D.mkdir(exist_ok=False)
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for name in json.loads((S/'packet-pins.json').read_text()):
 p=D/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(S/name,p)
cfg=json.loads((D/'config.json').read_text());scene=json.loads((L/'root-input/current-scene.json').read_text());terrain=next(s for s in scene['sceneAssets'] if s['id']=='croisement02-terrain');cfg['terrain']=terrain;cfg['terrain_scene_sha256']=h(L/'root-input/current-scene.json');cfg['terrain_placement']='sceneAssets role ground; no external position override; preserve loaded authored matrix and mapRoot matrix'
for row in cfg['missions']:assert row['contract']['families'][0]['physical']['applied']==cfg['missions'][0]['contract']['families'][0]['physical']['applied']
(D/'config.json').write_text(json.dumps(cfg,separators=(',',':'))+'\n')
p=D/'check.js';s=p.read_text();s=s.replace("const capture=async(name,contact)=>{", "const capture=async(name,contact)=>{await wait(()=>!v.flight,'camera settled '+name);")
needle="   samples.push({mission:row.mission"
# Use an extra contact record, after original+crop for final applied phase.
end="await capture(prefix+'-original',false);await capture(prefix+'-contact',true);"
assert end in s
extra="""
   if(round===0&&row.mission==='Emb05_FoB_MP'&&batch.simulation_tick===71){
    const terrainBinding=doc.sceneAssets.find(s=>s.id===cfg.terrain.id);check('Exact terrain scene binding',JSON.stringify(terrainBinding)===JSON.stringify(cfg.terrain));const ground=v.groundNode;check('Actual terrain attached and visible',!!ground&&visible(ground));let terrainMeshes=0;ground.traverse(n=>{if(n.isMesh&&visible(n)){terrainMeshes++;check('Terrain geometry populated',n.geometry.attributes.position.count>0)}});check('Loaded terrain meshes',terrainMeshes>0);
    const context={binding:terrainBinding,scene_sha256:cfg.terrain_scene_sha256,world_matrix:ground.matrixWorld.toArray(),local_matrix:ground.matrix.toArray(),parent_world_matrix:ground.parent.matrixWorld.toArray(),mesh_count:terrainMeshes};
    const overlay=new T.Box3().setFromObject(roots[expected].children[1]),gb=new T.Box3().setFromObject(ground),points=[[.5,.5],[.25,.25],[.25,.75],[.75,.25],[.75,.75]],contacts=[];
    for(const [u,w]of points){const x=T.MathUtils.lerp(overlay.min.x,overlay.max.x,u),z=T.MathUtils.lerp(overlay.min.z,overlay.max.z,w),ray=new T.Raycaster(new T.Vector3(x,Math.max(gb.max.y,overlay.max.y)+100),new T.Vector3(0,-1,0)),hits=ray.intersectObject(ground,true).filter(h=>visible(h.object));check('Actual terrain ray contact '+u+','+w,hits.length>0);const hit=hits[0],gap=overlay.min.y-hit.point.y;check('Overlay meets loaded terrain '+u+','+w,Math.abs(gap)<0.02,{point:hit.point.toArray(),gap});contacts.push({x,z,terrain_point:hit.point.toArray(),overlay_y:overlay.min.y,gap,receiver_mesh:hit.object.name})}
    for(const [label,azimuth]of [['oblique-ne',Math.PI/4],['oblique-nw',-Math.PI/4]]){v.orientCamera(azimuth);await wait(()=>!v.flight,'oblique camera settled');check('Terrain remains loaded and unmoved',visible(ground)&&JSON.stringify(ground.matrixWorld.toArray())===JSON.stringify(context.world_matrix));await capture(prefix+'-'+label,true);samples.push({mission:row.mission,simulation_tick:71,view:label,camera:{position:v.camera.position.toArray(),quaternion:v.camera.quaternion.toArray(),target:v.orbit.target.toArray()},terrain:context,contacts})}
    v.setCardinalView('N');await wait(()=>!v.flight,'restore original camera');
   }
"""
s=s.replace(end,end+extra);p.write_text(s)
p=D/'run.mjs';s=p.read_text().replace('(original|contact)$','(original|contact|oblique-ne|oblique-nw)$');needle=" const result={status:'FENCE_FULLSCENE_AND_RELOAD_PASS_PENDING_ROOT_VISUAL_REVIEW'";assert needle in s;s=s.replace(needle," const terrain=deps[cfg.terrain.model];if(!terrain||terrain.sha256!==cfg.terrain.model_sha256||consumed.get(terrain.path)!==cfg.terrain.model_sha256)throw Error('Exact terrain model was not consumed');\n"+needle);p.write_text(s)
p=D/'packet-scope.json';x=json.loads(p.read_text());x['extra_views']={'count':2,'mission':'Emb05_FoB_MP','simulation_tick':71,'camera':'Oblique NE/NW after original camera capture; full loaded scene retained','geometry_equivalence':'All three contracts applied model bindings and positions compare equal'};x['receiver_contact']='Exact terrain source binding/consumption, preserved loaded matrix, five actual ray intersections, and two oblique contact images pending root review';p.write_text(json.dumps(x,indent=2)+'\n')
(D/'packet-pins.json').write_text(json.dumps({str(p.relative_to(D)):h(p) for p in D.rglob('*') if p.is_file()},indent=2)+'\n')
for name in ['check.js','run.mjs']:subprocess.run(['node','--check',str(D/name)],check=True)
print(D)

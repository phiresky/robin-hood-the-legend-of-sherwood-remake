import pathlib,json,hashlib,shutil,struct
R=pathlib.Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';S=B/'coherent-owner-proof-v27';O=B/'runtime-static-receiver-proof-v2';O.mkdir(exist_ok=True)
def h(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def save(n,v):(O/n).write_text(json.dumps(v,indent=2)+'\n')
# Compare exact static node, mesh, accessor, material and embedded image dependencies.
def static_signature(p):
 data=p.read_bytes();n=struct.unpack_from('<I',data,12)[0];g=json.loads(data[20:20+n]);bn=data[28+n:];deps={};seen=set()
 def accessor(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];deps['accessor:'+str(i)]=[a,{k:x for k,x in v.items() if k!='byteOffset'},hashlib.sha256(bn[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']]).hexdigest()]
 def material(i):
  m=g['materials'][i];deps['material:'+str(i)]=m
  def walk(x):
   if isinstance(x,dict):
    for k,v in x.items():
     if k.endswith('Texture') and isinstance(v,dict):
      t=g['textures'][v['index']];im=g['images'][t['source']];bv=g['bufferViews'][im['bufferView']];deps['texture:'+str(v['index'])]=[t,im,g.get('samplers',[])[t['sampler']] if 'sampler'in t else None,hashlib.sha256(bn[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']]).hexdigest()]
     else:walk(v)
   elif isinstance(x,list):
    for v in x:walk(v)
  walk(m)
 for node in [1,3,7]:
  nd=g['nodes'][node];deps['node:'+str(node)]=nd;mesh=g['meshes'][nd['mesh']];deps['mesh:'+str(nd['mesh'])]=mesh
  for pr in mesh['primitives']:
   for a in list(pr['attributes'].values())+([pr['indices']] if 'indices'in pr else []):accessor(a)
   for target in pr.get('targets',[]):
    for a in target.values():accessor(a)
   material(pr['material'])
 # All animated channels must exclude static receiver nodes.
 assert all(c['target']['node'] not in [1,3,7] for a in g.get('animations',[]) for c in a['channels'])
 return hashlib.sha256(json.dumps(deps,sort_keys=True).encode()).hexdigest()
rows=[]
for i in range(14):
 p=B/'coherent-owner-body-v27'/f'phase-{i:02}.glb';rows.append({'phase':i,'model_sha256':h(p),'static_signature':static_signature(p)})
assert len({r['static_signature']for r in rows})==1
save('static-preservation.json',{'status':'ALL_14_STATIC_COMPONENT_DEPENDENCIES_EXACT','nodes':[1,3,7],'rows':rows})
for n in ['run.mjs','admit.py','shared_admission.py','bounded-cdp.mjs','bounded-cdp.test.mjs','dev-dependencies.mjs','dev-dependencies.json','source-snapshot.json','sampler-entry.ts']:shutil.copyfile(S/n,O/n)
p=O/'run.mjs';p.write_text(p.read_text().replace('/home/phire/.cache/c2-tree42-v27','/home/phire/.cache/c2-tree42-static2').replace('Tree42 full14phase candidate','Tree42 isolated static receiver').replace('frames:14','frames:result.manifest.rows.reduce((n,row)=>n+row.frames.length,0)'))
p=O/'sampler-entry.ts';p.write_text(p.read_text().replace('requests.length!==14','requests.length!==1').replace('Expected14 phase requests','Expected one static receiver request').replace('action_done_frame:13','action_done_frame:0').replace('delete manifest.component_selection;',''))
r=json.loads((S/'requests.json').read_text())[0];manifest={'version':1,'model_sha256':r['model']['sha256'],'owner':r['owner'],'components':[{'node':n,'role':'source-owner' if n==0 else 'static-receiver'}for n in [0,1,3,7]]};save('component-roles.json',manifest)
r['component_selection']={'manifest':{'path':'component-roles.json','sha256':h(O/'component-roles.json')},'role':'static-receiver'};save('request.json',r);save('requests.json',[r])
oldroutes=json.loads((S/'input-routes.json').read_text());routes={x['path']:oldroutes[x['path']]for x in [r['model'],r['source'],r['receiver']]};routes.update({'requests.json':str(O/'requests.json'),'component-roles.json':str(O/'component-roles.json')});save('input-routes.json',routes)
oldpins=json.loads((S/'frozen-inputs.json').read_text());pins={p:v for p,v in oldpins.items() if not p.startswith(str(S)+'/')};pins.update({p:h(p)for p in routes.values()});pins.update({str(p):h(p)for p in O.iterdir() if p.is_file()});save('frozen-inputs.json',pins)
save('packet-pins.json',{p.name:h(p)for p in O.iterdir() if p.is_file()})
print(O)

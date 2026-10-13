from pathlib import Path
import hashlib,json,shutil
from PIL import Image
B=Path(__file__).resolve().parent.parent;I=B/'emb05-native-observation-input-v1';O=B/'emb05-observed-actor-binding-v1';O.mkdir(exist_ok=False);(O/'resources').mkdir();D=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
for f in read(I/'transfer.json')['files']:assert sha(I/f['file'])==f['sha256']
d=read(I/'native-v106-emb05-actors.json');assert d['mission']=='Emb05_FoB_MP';assert sha(I/'Emb05_FoB_MP.rhm.json')==d['mission_sha256'];assert sha(I/'Croisement02.rhp.json')==d['level_sha256'];assert sha(I/'native-v105-bank-dimensions.json')==d['dimensions_sha256'];dims=read(I/'native-v105-bank-dimensions.json')['sizes'];assert len(d['samples'])==57
pins={str(I/f['file']):f['sha256']for f in read(I/'transfer.json')['files']};resources={};manifests={};bankbindings={};fullranks=[]
def key(a):
 s=a['source'];family={'map_animations':'map-animation','targets':'mission-target'}.get(s['family'],s['family'])if s else None
 return f"{family}:{s['index']}"if s else 'native-runtime:'+next(iter(a['id']))+':'+str(next(iter(a['id'].values())))
for a in d['inventory']:fullranks.append({'identity':key(a),'native_id':a['id'],'source':a['source'],'creation_serial':a['creation_serial']})
assert len({r['identity']for r in fullranks})==127;assert len({r['creation_serial']for r in fullranks})==127
selected=set()
for s in d['samples']:
 for a in s['actors']:
  if (a['active']and a['sprite']['intersects_tree42'])or a['source']=={'family':'soldiers','index':9}:selected.add(key(a))
snapshots=[]
for tick,s in enumerate(d['samples']):
 assert s['tick_after_init']==tick;assert s['source1']['sprite']['frame']==(tick//4)%14;actors=[]
 for a in s['actors']:
  if key(a)not in selected:continue
  p=a['sprite'];assert not p['alternate'];assert not p['display_order_ref'];assert a['mask_query_kind']=='character';assert not a['blipped']and not a['hidden_in_building'];assert all(x==int(x)for x in p['world_bounds']);file,profile=p['cache_key'].split('/',1);bank=D/'Characters'/(file+'.rhs.d');mp=bank/'manifest.json';pins[str(mp)]=sha(mp)
  if str(mp)not in manifests:manifests[str(mp)]=read(mp)
  manifest=manifests[str(mp)];pr=next(pr for pr in manifest['profiles']if pr['name']==profile);row=pr['rows'][p['row']];f=row['frames'][p['frame']]
  assert row['action']==p['action']and row['direction']==p['direction'];assert [f['offset_x'],f['offset_y']]==[p['offset']['x'],p['offset']['y']];assert [row['hotspot_x'],row['hotspot_y']]==[p['center']['x'],p['center']['y']];assert f['delay']==p['wait']
  png=bank/row['path']/f['file'];im=Image.open(png);assert list(im.size)==p['frame_size']==dims[p['bank_id']];assert list(im.size)==[p['world_bounds'][2]-p['world_bounds'][0],p['world_bounds'][3]-p['world_bounds'][1]]
  digest=sha(png);target=O/'resources'/(digest+'.png')
  if not target.exists():shutil.copyfile(png,target)
  resources[digest]={'path':str(target),'sha256':digest,'source':str(png),'width':im.width,'height':im.height};pins[str(target)]=digest
  binding={'cache_key':p['cache_key'],'row':p['row'],'frame':p['frame'],'bank_id':p['bank_id'],'png_sha256':digest,'sprite_manifest_sha256':sha(mp)};bankbindings[str(p['bank_id'])]=binding
  actors.append({'identity':key(a),'native_id':a['id'],'creation_serial':a['creation_serial'],'active':a['active'],'map_position':[a['map']['x'],a['map']['y']],'layer':a['position_interface']['layer'],'screen_origin':list(map(int,p['world_bounds'][:2])),'screen_box':p['world_bounds'],'display_order':p['display_depth'],'mask_ids':a['mask_ids_in_query_order'],'sprite':binding,'current_outline':a['current_outline'],'outline_colors':a['outline_colors'],'posture':a['posture'],'host_draw_hidden':a['host_draw_hidden']})
 assert len(actors)==4;assert sum(a['active']for a in actors)==3
 snapshots.append({'tick':tick,'engine_frame':s['engine_frame'],'source1':s['source1'],'mask_active':s['mask_active'],'actors':actors})
report={'status':'ACTUAL57_TICK_ACTOR_METADATA_AND_SOURCE_PNG_BINDINGS_MATCH','observation_sha256':sha(I/'native-v106-emb05-actors.json'),'mission':'Emb05_FoB_MP','full_observed_creation_ranks':fullranks,'selected_identities':sorted(selected),'snapshots':snapshots,'resources':resources,'bank_bindings':bankbindings,'pins':pins,'limits':['PNG source bank matching verifies exact profile row/frame, metadata, delay, dimensions and immutable input hashes; compressed sprite pixel decode equivalence is not asserted by the simulation observer.','Host drawHidden and shadow rendering policy are unresolved. Conditional policy branches cannot be called one observed game-render state.','Unbound runtime entities retain observed IDs and creation serials, with source null; no guessed source family/index.','Three actual active guards and one actual inactive source actor cover the bounded Tree42 actor interaction; all other native effects are outside this composition scope.','S03 production binding remains unchanged; this is a private exact-observation adapter input requiring root review.']};(O/'binding.json').write_text(json.dumps(report,indent=2)+'\n');print({'snapshots':len(snapshots),'selected':sorted(selected),'images':len(resources),'banks':len(bankbindings),'inventory':len(fullranks)})

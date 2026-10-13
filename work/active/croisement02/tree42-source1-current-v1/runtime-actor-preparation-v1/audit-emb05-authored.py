from pathlib import Path
import json,hashlib,shutil
import numpy as np
from PIL import Image
R=Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';O=B/'emb05-authored-actor-evidence-v1';O.mkdir(exist_ok=False);(O/'resources').mkdir()
D=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data');L=R/'work/active/croisement02/c2-approved-loops-integration-v1/input/level-editor/library/mission-states/croisement02';pins={}
def hashbytes(b):return hashlib.sha256(b).hexdigest()
def load(p):
 pins[str(p)]=hashbytes(p.read_bytes());return json.loads(p.read_text())
def stage(p):
 digest=hashbytes(p.read_bytes());out=O/'resources'/(digest+p.suffix);shutil.copyfile(p,out);assert hashbytes(out.read_bytes())==digest;pins[str(out)]=digest;return {'path':str(out),'sha256':digest,'source':str(p)}
mission=load(L/'source/Emb05_FoB_MP.rhm.json');level=load(L/'source/Croisement02.rhp.json');profiles=load(D/'Configuration/profile.cpf.json');contract=load(L/'reviewed-tree42-motion-v1/contracts/Emb05_FoB_MP.json')['native']
assert mission['element_chunk_order']==['Patch','Element','Bonus','Scroll','Mobile'];assert mission['element_group_order']==['Animal','BeamMe','Civilian','PcToRescue','Soldier','Target'];assert level['element_chunk_order']==['Animation','Patch']
# Stream-order baseline only. Script-created and beam-spawned actors require observed identities.
ranks=[]
for family,items in [('map-animation',level['animations']),('map-patch',level['patches']),('mission-patch',mission['mission_patches']),('civilians',mission['civilians']),('pcs_to_rescue',mission['pcs_to_rescue']),('soldiers',mission['soldiers']),('mission-target',mission['targets']),('bonuses',mission['bonuses']),('scrolls',mission['scrolls']),('mobile_elements',mission['mobile_elements'])]:
 for i,a in enumerate(items):ranks.append({'identity':f'{family}:{i}','authored_stream_ordinal':len(ranks),'source_record_sha256':hashbytes(json.dumps(a,separators=(',',':'),ensure_ascii=False).encode())})
sourceunion=np.zeros((357,368),bool)
for i in range(14):
 p=B/f'review-v1/native-{i:02}.png';pins[str(p)]=hashbytes(p.read_bytes());sourceunion|=np.array(Image.open(p))[:,:,3]>0
rows=[]
for family,orderkey,profilekey,idkey in [('soldiers','soldier_order','soldiers','profile_number'),('civilians','civilian_order','civilians','profile_number'),('pcs_to_rescue','character_order','characters','profile_index')]:
 for i,a in enumerate(mission[family]):
  key=profiles[orderkey][a[idkey]];profile=profiles[profilekey][key];bank=D/'Characters'/(profile['filename']+'.rhs.d');m=load(bank/'manifest.json');pr=next(p for p in m['profiles']if p['name']==profile['profile_name']);candidates=[r for r in pr['rows']if r['action_id']==a['action'] and r['direction']==a['direction']];assert len(candidates)==1,(family,i,'No exact authored action/direction')
  row=candidates[0];f=row['frames'][0];png=bank/row['path']/f['file'];im=np.array(Image.open(png).convert('RGBA'));w,h=im.shape[1],im.shape[0];center=profile['center'];assert [row['hotspot_x'],row['hotspot_y']]==[center['x'],center['y']]
  x=a['position_x']+f['offset_x']-center['x'];y=a['position_y']+f['offset_y']-center['y'];assert x==int(x) and y==int(y);x,y=int(x),int(y)
  intersects=x<962 and x+w>594 and y<1016 and y+h>659;opaque=(im[:,:,3]>0);rgb=im[:,:,:3].astype(np.uint16);packed=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);opaque&=(packed!=0x7c0)&(packed!=0x1f)
  overlap=0
  if intersects:
   xa,ya=max(x,594),max(y,659);xb,yb=min(x+w,962),min(y+h,1016);overlap=int((opaque[ya-y:yb-y,xa-x:xb-x]&sourceunion[ya-659:yb-659,xa-594:xb-594]).sum())
  result={'identity':f'{family}:{i}','source_record':a,'profile_key':key,'filename':profile['filename'],'profile_name':profile['profile_name'],'center':center,'authored_action':a['action'],'authored_direction':a['direction'],'source_row':{k:v for k,v in row.items()if k!='frames'},'first_frame':f,'unprojected_screen_box':[x,y,w,h],'support_requires_projection':a['obstacle_index']!=65535,'bbox_intersects_tree42':intersects,'opaque_source_union_overlap_pixels':overlap,'script_can_change_initial_state':a.get('script_class') is not None}
  if intersects:
   result['image']=stage(png);result['sprite_manifest']=stage(bank/'manifest.json')
  rows.append(result)
report={'status':'EXACT_AUTHORED_ACTOR_SOURCE_MAPPING_ONLY_NOT_LIVE_QUALIFICATION','mission':'Emb05_FoB_MP','required_mission_data_sha256':contract['mission_data_sha256'],'required_level_data_sha256':contract['level_data_sha256'],'mission_source':stage(L/'source/Emb05_FoB_MP.rhm.json'),'level_source':stage(L/'source/Croisement02.rhp.json'),'profile_source':stage(D/'Configuration/profile.cpf.json'),'counts':{'authored_characters':len(rows),'bounding_boxes_intersect':sum(r['bbox_intersects_tree42']for r in rows),'opaque_source_intersect':sum(r['opaque_source_union_overlap_pixels']>0 for r in rows),'script_bound':sum(r['script_can_change_initial_state']for r in rows),'beam_spawn_records':len(mission['beam_mes']),'authored_stream_entities':len(ranks)},'actors':rows,'authored_stream_ranks':ranks,'pins':pins,'limits':['First exact authored action/direction/frame, with no idle fallback; actual simulation may select another frame/action before the first delivered snapshot.','Unprojected screen box is qualified only for obstacle_index65535; support surfaces require exact projection.','Construction ordinals cover serialized entries only. Constructor scripts can run before actor registration; beam spawning and other script-created actors need actual runtime identity evidence.','S03-only production actor binding unchanged. No Emb05 authority or live actor appearance claimed.','Original color keys and source images are preserved; no translated substitutes or invented sprite identities.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report['counts']);print([(r['identity'],r['filename'],r['opaque_source_union_overlap_pixels'])for r in rows if r['bbox_intersects_tree42']])

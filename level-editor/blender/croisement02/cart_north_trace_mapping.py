"""Map staged engine sprite states to pinned north-cart presentation images."""
import hashlib,json
from PIL import Image,ImageDraw
import numpy as np
from cart_motion_glb_survey import OUT,LIB

def main():
 dest=OUT/'north-cart/trace-handoff-mapping-v3';dest.mkdir(exist_ok=False);tp=OUT/'inputs/native/Emb09_FoB_JMS/trace.jsonl';assert hashlib.sha256(tp.read_bytes()).hexdigest()=='c03b77e7392e0e3a57531292375413a90284252b63813723ab8b849eb6ef9357';trace=[json.loads(s)for s in tp.read_text().splitlines()];cp=LIB/'mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json';assert hashlib.sha256(cp.read_bytes()).hexdigest()=='a7caddd72232f0cb7193f3cb842ef8ffb6d638f13a04ea38d572094985a2d3aa';c=json.loads(cp.read_text());elements={int(e['id'][6:]):e for e in c['native']['elements']if e['id']in ['target17','target18']};rows=[];previous={};transitions=[]
 for snapshot in trace:
  states=[]
  for owner in snapshot['owners']:
   index=owner['source_index'];e=elements[index];s=owner['sprite'];assert s['row']in [0,1]
   if s['row']==0:f=e['initial_frame'];presentation=None
   else:presentation=s['frame']+(1 if index==18 else 0);f=e['frames'][presentation]
   state=dict(target=index,runtime_row=s['row'],runtime_frame=s['frame'],counter=s['count'],presentation_frame=presentation,image_sha256=f['sha256'],map_origin=(np.array(e['display_position'])+f['offset']).tolist());states.append(state);signature=(s['row'],s['frame'])
   if previous.get(index)!=signature:transitions.append(dict(tick=snapshot['tick'],**state));previous[index]=signature
  rows.append(dict(tick=snapshot['tick'],states=states))
 samples=[1,2,3,100,101,102,103,104,134,135];sheet=Image.new('RGB',(1140,2200),'#122337');lo=np.array([900,100])
 for i,tick in enumerate(samples):
  row=next(r for r in rows if r['tick']==tick);canvas=Image.new('RGBA',(570,420),'#122337')
  for state in row['states']:
   e=elements[state['target']];f=e['initial_frame']if state['presentation_frame']is None else e['frames'][state['presentation_frame']];p=LIB/f['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256'];canvas.alpha_composite(Image.open(p).convert('RGBA'),tuple(np.array(state['map_origin'])-lo))
  x=i%2*570;y=i//2*440;sheet.paste(canvas.convert('RGB'),(x,y+20));label='; '.join(f"{s['target']} r{s['runtime_row']} f{s['runtime_frame']}"for s in row['states']);ImageDraw.Draw(sheet).text((x+4,y+4),f'Captured engine tick{tick}: {label}',fill='white')
 sheet.save(dest/'captured-state-source-composition.png');(dest/'mapping.json').write_text(json.dumps(dict(status='Pinned captured engine-state to source-image mapping; not geometry motion',trace_sha256=hashlib.sha256(tp.read_bytes()).hexdigest(),mapping={'target17':'row0 -> initial; row1 frameN -> presentationN','target18':'row0 -> initial; row1 frameN -> presentationN+1'},mapping_evidence='Contract preparation prepends one delayed initial image for the separately started second track. It is not a native animation frame.',transitions=transitions,selected_snapshots=[r for r in rows if r['tick']in samples],limits=['Input is a staged engine test trace; this is not a new native executable capture or current live editor test.','Do not apply the presentation delay99 again after runtime target18 switches to row1.','Simulation tick, frame index and canonical timeline tick are different clocks.','No geometry, state contract, runtime binding or approval changed.']),indent=2)+'\n');print([(r['tick'],r['target'],r['runtime_row'],r['runtime_frame'],r['presentation_frame'])for r in transitions if r['tick']in samples])
if __name__=='__main__':main()

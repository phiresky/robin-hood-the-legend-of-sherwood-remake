"""Pin north-cart source ownership, timing hypotheses and retained model obligations."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 dest=OUT/'north-cart/transition-inventory-v2';dest.mkdir(exist_ok=False);cp=LIB/'mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json';assert sha(cp)=='a7caddd72232f0cb7193f3cb842ef8ffb6d638f13a04ea38d572094985a2d3aa';c=json.loads(cp.read_text());elements={e['id']:e for e in c['native']['elements']if e['id']in ['target17','target18']};records=[];images={}
 for name,e in elements.items():
  for index,f in enumerate(e['frames']):
   p=LIB/f['path'];assert sha(p)==f['sha256'];im=Image.open(p).convert('RGBA');assert im.size==(f['width'],f['height']);images[name,index]=im;alpha=np.array(im)[:,:,3];box=im.getbbox();origin=np.array(e['display_position'])+f['offset'];records.append(dict(element=name,index=index,sha256=f['sha256'],map_origin=origin.tolist(),delay=f['delay'],nonzero_alpha_pixels=int((alpha>0).sum()),map_alpha_bounds=(np.array(box)+np.tile(origin,2)).tolist()if box else None))
 family=c['families'][0];b=family['physical']['applied'][0];assert sha(LIB/b['model'])==b['model_sha256'];objects=load(b);parts=[dict(name=n,vertices=len(v),triangles=len(f))for n,v,f in objects]
 scenarios=[('Last combined image',98,0),('Body terminal; tail blank',99,0),('Terminal + first tail',99,1),('Terminal + tail8',99,8),('Terminal + tail16',99,16),('Terminal + tail24',99,24),('Terminal + tail32',99,32),('Terminal + tail blank33',99,33)];lo=np.array([900,100]);size=(570,420);sheet=Image.new('RGB',(1140,1760),'#122337')
 for k,(label,f17,f18)in enumerate(scenarios):
  canvas=Image.new('RGBA',size,'#122337')
  for name,index in [('target17',f17),('target18',f18)]:
   e=elements[name];pos=np.array(e['display_position'])+e['frames'][index]['offset']-lo;canvas.alpha_composite(images[name,index],tuple(pos))
  x=k%2*570;y=k//2*440;sheet.paste(canvas.convert('RGB'),(x,y+20));ImageDraw.Draw(sheet).text((x+4,y+4),f'{label}:17/{f17},18/{f18}',fill='white')
 sheet.save(dest/'native-handoff-scenarios.png');timeline={}
 for name,e in elements.items():
  by_counter={}
  for start in [0,65535]:
   frame=0;counter=start;changes=[dict(update=0,frame=0)]
   for tick in range(1,140):
    if frame<len(e['frames'])-1:
     counter=(counter+1)&65535
     if counter>e['frames'][frame]['delay']:counter=0;frame+=1;changes.append(dict(update=tick,frame=frame))
   by_counter[str(start)]=changes
  timeline[name]=by_counter
 report=dict(status='SOURCE INVENTORY AND TIMING HYPOTHESES; no motion qualification',contract_sha256=sha(cp),source_frames=records,retained_model=dict(binding=b,parts=parts),contract_initial=family['physical']['initial'],contract_body_terminal_tick=family['body_terminal_tick'],counter_hypotheses=timeline,observations=['target17 has100 frames and ends in nonblank wreck artwork.','target18 frame0 is transparent with delay99; frames1–32 carry the departing actor/harness track and frame33 is transparent.','The native handoff sheet shows source scenarios, not a validated runtime schedule.'],obligations=['Resolve retained GLB lineage to approved editable endpoint and current runtime binding.','Qualified approach motion and wheel spin with terrain contact; existing private prototype is only frames0–60 translation.','Impact/breakup body, canopy, wheel and carried-object ownership across61–98.','Handoff and departing horses/harness track through terminal blank target18; no deletion inferred for physical wreck.','Exact activation phase/counter initialization and render-before/update ordering must be captured from a native mission run before adopting one timing table.','Original-camera source ownership, physical contacts, interpolation collisions and saved-model motion review.'],limits=['Counter simulations use strict greater-than delay, unsigned16-bit increment and freeze-on-last behavior; initial counter and activation scheduling not established here.','Scenario placement uses exact source display position plus per-frame offset. No camera-depth or terrain path inferred.','Endpoint retention and initial contract absence are not proof of whole-cart completion or proof no initial geometry exists.','No canonical files or models changed.']);(dest/'inventory.json').write_text(json.dumps(report,indent=2)+'\n');print(dict(frames=len(records),retained_parts=len(parts),terminal_source_alpha=records[99]['nonzero_alpha_pixels'],tail_last_alpha=records[-1]['nonzero_alpha_pixels']))
if __name__=='__main__':main()

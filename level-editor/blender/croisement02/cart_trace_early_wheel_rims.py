"""Record exposed early wheel-rim samples from pinned native pixel grids."""
import hashlib,json
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT
POINTS={
75:dict(left=[],right=[[224,149],[232,152],[240,155],[248,156],[254,154],[256,151]],uncertainty_px=3),
76:dict(left=[[156,129],[160,127],[164,127],[168,127]],right=[[218,145],[224,144],[230,144],[236,145],[244,148],[248,151],[250,155],[248,160],[242,162],[236,163],[228,161],[220,158]],uncertainty_px=2),
77:dict(left=[[156,131],[158,129],[162,128],[166,127],[172,127]],right=[[218,147],[224,145],[230,144],[236,144],[242,146],[248,149],[252,153],[253,157],[250,162],[244,165],[236,166],[228,164],[220,161]],uncertainty_px=2)}

def main():
 root=OUT/'south-cart';dest=root/'early-wheel-source-arcs-v1';dest.mkdir(exist_ok=False);src=root/'independent-observation-input-oct20-v1';meta=json.loads((src/'source-metadata.json').read_text());rows=[];sheets=[]
 for frame,observations in POINTS.items():
  source=next(r for r in meta['frames'] if r['native_frame']==frame);path=src/source['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==source['sha256'];raw=Image.open(path).convert('RGBA');base=Image.new('RGBA',raw.size,'#112437');base.alpha_composite(raw);over=base.copy();draw=ImageDraw.Draw(over)
  for part in ['left','right']:
   for x,y in observations[part]:draw.point((x,y),fill='#ff55ff')
  crop=(140,110,265,180);a=base.crop(crop).resize((750,420),Image.Resampling.NEAREST);b=over.crop(crop).resize((750,420),Image.Resampling.NEAREST);sheet=Image.new('RGB',(1500,445),'#182430');sheet.paste(a,(0,25));sheet.paste(b,(750,25));ImageDraw.Draw(sheet).text((8,5),f'Frame {frame}: native / qualified exposed rim points',fill='white');sheet.save(dest/f'frame-{frame}-review.png');sheets.append(sheet)
  rows.append(dict(native_frame=frame,source_sha256=source['sha256'],full_map_origin=source['full_map_origin'],**observations))
 combined=Image.new('RGB',(1500,445*len(sheets)),'#182430')
 for i,sheet in enumerate(sheets):combined.paste(sheet,(0,445*i))
 combined.save(dest/'source-review.png');(dest/'observations.json').write_text(json.dumps(dict(frames=rows,limits=['Exposed outer rim appearance points, no persistent material vertices.','Existing lower-left arc constraints and hub uncertainties remain unchanged.','Frame75 upper-left rim is obstructed by shaft/hub and deliberately untraced.','These observations do not establish axle attachment or complete wheel silhouette.']),indent=2)+'\n')
if __name__=='__main__':main()

"""Prepare neutral source context for roof-fragment association, without fitted overlays."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT

def main():
 root=OUT/'south-cart';dest=root/'roof-fragment-source-review-v2';dest.mkdir(exist_ok=False);src=root/'independent-observation-input-oct20-v1';meta=json.loads((src/'source-metadata.json').read_text());curves=json.loads((root/'rim-source-curve-trace-oct20-v1/observations-corrected.json').read_text());rows=[];sheet=Image.new('RGB',(1080,1623),'#122337')
 for index,frame in enumerate([73,75,78,81,87,99]):
  m=next(r for r in meta['frames']if r['native_frame']==frame);path=src/m['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==m['sha256'];c=next(r for r in curves['frames']if r['native_frame']==frame);center=np.mean(c['centerline_map_xy'],axis=0)-m['full_map_origin'];box=np.r_[center+[-45,-55],center+[90,75]].astype(int);raw=Image.open(path).convert('RGBA');im=Image.new('RGBA',raw.size,'#122337');im.alpha_composite(raw);crop=im.crop(tuple(box)).resize((540,520),Image.Resampling.NEAREST);x=index%2*540;y=index//2*541;sheet.paste(crop.convert('RGB'),(x,y+21));ImageDraw.Draw(sheet).text((x+4,y+3),f'Native{frame}; neutral roof context',fill='white');im.crop(tuple(box)).resize((540,520),Image.Resampling.NEAREST).save(dest/f'frame-{frame}-context.png');rows.append(dict(frame=frame,source_sha256=m['sha256'],sprite_crop=box.tolist(),map_origin=m['full_map_origin']))
 sheet.save(dest/'source-context-sheet.png');(dest/'source-pins.json').write_text(json.dumps(dict(rows=rows,limits=['Source-only context. No model, fitted trajectory, inferred seam or correspondence overlaid.','Source curves used only to center crop; crop positions are not material observations.']),indent=2)+'\n')
if __name__=='__main__':main()

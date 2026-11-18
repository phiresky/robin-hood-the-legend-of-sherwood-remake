"""Compare the private approach against unmodified artwork on one fixed native canvas."""
import json
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import load,OUT,LIB,SIN,COS

def main():
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['initial'][0];objects=load(binding);proposal=json.loads((OUT/'south-cart/approach-pose-proposal.json').read_text());contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(e for e in contract['native']['elements']if e['id']=='target31');lo=np.array([950,720]);size=(420,280);sheet=Image.new('RGB',(size[0]*3,(size[1]+25)*3),(15,25,43));draw=ImageDraw.Draw(sheet)
 for row,tick in enumerate([0,30,60]):
  shift=proposal['samples'][tick]['translation_blender'];faces=[]
  for name,vertices,indices in objects:
   v=vertices+np.array([shift[0],0,-shift[1]]);p=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS]-lo;depth=v[:,2]*COS+v[:,1]*SIN
   for face in indices:faces.append((depth[face].mean(),[tuple(q)for q in p[face]]))
  solid=Image.new('RGB',size,(15,25,43));d=ImageDraw.Draw(solid)
  for _,p in sorted(faces,key=lambda f:f[0]):d.polygon(p,fill=(150,155,160))
  frame=owner['frames'][tick];native=Image.new('RGBA',size,(15,25,43,255));im=Image.open(LIB/frame['path']).convert('RGBA');native.alpha_composite(im,tuple((np.array(owner['display_position'])+frame['offset']-lo).tolist()))
  overlay=Image.blend(solid,native.convert('RGB'),.5)
  for col,(label,view)in enumerate([('Native source',native),('Frozen geometry translated',solid),('Half source/solid overlay',overlay)]):
   x=col*size[0];y=row*(size[1]+25);sheet.paste(view,(x,y+25));draw.text((x+5,y+5),f'Tick{tick}: {label}',fill='white')
 sheet.save(OUT/'south-cart/approach-glb-prototype-v1/native-source-solid-diagnostic.png')
if __name__=='__main__':main()

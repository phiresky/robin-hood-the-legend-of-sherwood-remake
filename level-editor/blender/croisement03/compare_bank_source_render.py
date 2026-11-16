"""Compare declared newly assigned bank pixels with saved native diagnostic renders."""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('assignment',type=Path);p.add_argument('source',type=Path);p.add_argument('render_folder',type=Path);a=p.parse_args();r=json.loads(a.assignment.read_text());src=np.asarray(Image.open(a.source).convert('RGBA'));im=np.asarray(Image.open(a.render_folder/'native.png').convert('RGBA'));errors=[]
for row in r['accepted']:
 x,y=row['xy'];errors.append((int(np.max(np.abs(src[y,x,:3].astype(int)-im[y,x,:3].astype(int)))),x,y))
report={'samples':len(errors),'max_rgb_error':max(e[0]for e in errors),'over_1_rgb':sum(e[0]>1 for e in errors),'over_10_rgb':sum(e[0]>10 for e in errors),'worst':sorted(errors,reverse=True)[:40],'limitations':['Native diagnostic only; no GPU filtering or whole-map foreground proof.','Raster agreement does not establish material ownership.']};(a.render_folder/'source-diagnostic.json').write_text(json.dumps(report,indent=2)+'\n');print(report)

"""Reproduce explicitly reviewed component selections without inferring ownership."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('config',type=Path);a=p.parse_args();d=json.loads(a.config.read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();result=None
for group in d['groups']:
 path=Path(group['labels']);assert sha(path)==group['sha256'];lab=np.load(path);yy,xx=np.indices(lab.shape);selection=np.isin(lab,group['whole'])
 for partial in group['partial']:
  selected=lab==partial['id'];bounds=partial.get('bounds',{})
  for key,axis in [('x',xx),('y',yy)]:
   if key+'Min'in bounds:selected&=axis>=bounds[key+'Min']
   if key+'Max'in bounds:selected&=axis<=bounds[key+'Max']
  selection|=selected
 result=selection if result is None else result|selection
reference=np.asarray(Image.open(d['reference_mask']))>0;assert np.array_equal(result,reference)
print(json.dumps({'status':'PASS_REPRODUCIBLE_EXACT_SELECTION','pixels':int(result.sum()),'mask_sha256':sha(Path(d['reference_mask']))}))

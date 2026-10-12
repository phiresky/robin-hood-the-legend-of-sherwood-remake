"""Read-only pixel attribution against fixed untouched comparator coverage."""
from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/temporal-v3-diagnostic-input'
OUT=ROOT/'level-editor/work/active/croisement02/temporal-coverage-diagnosis-v1'

def main():
 manifests={role:json.loads((BASE/role/'browser-v1/manifest.json').read_text()) for role in ['original','full','moving','static']}
 construction=json.loads((BASE/'input/report.json').read_text())
 hull=np.array(construction['cluster']['envelope_uv_pixels'])+np.array([140,0])
 windows=json.loads((BASE/'input/independent-native-windows/source-windows.json').read_text())
 rows=[]
 for i,window in enumerate(windows['frames']):
  arrays={role:np.array(Image.open(BASE/role/'browser-v1'/manifest['rows'][0]['frames'][i]['color']['path']).convert('RGBA')) for role,manifest in manifests.items()}
  native=np.array(Image.open(BASE/'input/independent-native-windows'/window['rgba']).convert('RGBA'))
  x0,y0,x1,y1=window['map_bbox'];cropx,cropy=104,0
  local={role:v[y0-cropy:y1-cropy,x0-cropx:x1-cropx] for role,v in arrays.items()}
  scope=local['original'][:,:,3]>0;owner=(native[:,:,3]>0)&scope;moving=local['moving'][:,:,3]>0;static=local['static'][:,:,3]>0;full=local['full'][:,:,3]>0
  yy,xx=np.indices(scope.shape);points=np.stack([xx+x0+.5,yy+y0+.5],axis=-1);edges=np.roll(hull,-1,axis=0)-hull
  inside=np.ones(scope.shape,bool)
  for p,e in zip(hull,edges):inside&=(e[0]*(points[:,:,1]-p[1])-e[1]*(points[:,:,0]-p[0]))>=-1e-6
  missing=owner&~moving;lost=scope&~full;receiver=scope&~owner;receiver_missing=receiver&~static
  row={'frame':i,'expected_owner':int(owner.sum()),'actual_owner':int((moving&scope).sum()),'missing_owner':int(missing.sum()),'missing_owner_inside_frame0_envelope':int((missing&inside).sum()),'missing_owner_outside_frame0_envelope':int((missing&~inside).sum()),'missing_owner_present_as_static':int((missing&static).sum()),'lost_original_scope':int(lost.sum()),'lost_original_scope_inside_frame0_envelope':int((lost&inside).sum()),'missing_receiver':int(receiver_missing.sum()),'missing_receiver_inside_frame0_envelope':int((receiver_missing&inside).sum())}
  if i==0:
   row['missing_owner_map_pixels']=points[missing].tolist();row['missing_receiver_map_pixels']=points[receiver_missing].tolist()
   visual=np.zeros((*scope.shape,3),np.uint8);visual[scope]=[80,80,80];visual[owner]=[40,180,40];visual[missing]=[255,60,60];visual[receiver_missing]=[50,90,255]
   Image.fromarray(visual).resize((720,620),Image.Resampling.NEAREST).save(OUT/'frame0-role-errors.png')
  rows.append(row)
 report={'status':'READ_ONLY_COVERAGE_DIAGNOSIS','scope':'Unchanged native-window and untouched comparator masks; no alpha/geometry edits. Frame0 envelope only used as diagnostic location reference, never acceptance scope.','rows':rows,'frame0_legend':{'gray':'untouched comparator scope','green':'expected native source owner','red':'missing owner','blue':'missing receiver'}}
 (OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(rows[0]))
if __name__=='__main__':main()

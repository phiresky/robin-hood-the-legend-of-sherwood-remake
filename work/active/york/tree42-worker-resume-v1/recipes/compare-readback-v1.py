"""Audit saved readback pixels without editing or loading the Blender scene."""
from pathlib import Path
import hashlib,json
import numpy as np
from PIL import Image
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'saved-readback-v1';B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1';D=L/'saved-readback-pixel-audit-v1';D.mkdir(exist_ok=False)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
result=json.loads((O/'result.json').read_text());assert result['status']=='SAVED_TWO_HOUSES_FROZEN_CAMERAS_PASS_PENDING_IMAGE_REVIEW'
rows=[]
for short in ['red-roof-house','rear-gable-house']:
 root=O/short;actual=json.loads((root/'views.json').read_text());oldroot=B/'two-houses-closed-v101'/short;old=json.loads((oldroot/'views.json').read_text());frozen=json.loads((B/'six-receiver-diagnostics-v95'/('york-west-market-frontage-'+short)/'views.json').read_text());views=[]
 for v in actual['views']:
  i=v['index'];knownpath=root/'views'/f'view-{i}-known.png';known=np.asarray(Image.open(knownpath));assert set(np.unique(known[:,:,:3])).issubset({0,255});mask=known[:,:,0]==255;assert int(mask.sum())==v['counts']['source'];assert sha(knownpath)==v['ownership_sha256']
  for key in ['index','azimuth_degrees','camera_matrix_world','camera_location','camera_rotation_euler','ortho_scale']:assert v[key]==frozen['views'][i][key]
  tex=np.asarray(Image.open(root/'views'/f'view-{i}-textured.png'));prior=np.asarray(Image.open(oldroot/'views'/f'view-{i}-textured.png'));oldknown=np.asarray(Image.open(oldroot/'views'/f'view-{i}-known.png'))[:,:,0]==255
  count=v['counts'];assert count['source']+count['unknown']+count['background']==mask.size
  views.append({'index':i,'counts':count,'known_fraction_of_model':count['source']/(count['source']+count['unknown']),'known_mask_pixels_changed_vs_construction':int(np.count_nonzero(mask!=oldknown)),'texture_pixels_changed_vs_construction':int(np.count_nonzero(np.any(tex!=prior,axis=2))),'interpretation':'Construction camera differed; change counts are diagnostic, not a parity assertion.'})
 rows.append({'asset':actual['asset_id'],'native_camera_first':actual['views'][0]['azimuth_degrees']==0,'all_frozen_cameras_exact':True,'views':views,'context_pixels_equal':bool(np.array_equal(np.asarray(Image.open(root/'context.png')),np.asarray(Image.open(oldroot/'context.png'))))})
report={'status':'PASS_PIXEL_COUNTS_AND_FROZEN_CAMERAS_PENDING_VISUAL_SOURCE_REVIEW','readback_result_sha256':sha(O/'result.json'),'rows':rows,'material_scope':'Fresh source projection with conservative receiver ownership; unknown gray surfaces are not texture fills or approved synthesis inputs.','source650_modified':False,'canonical_writes':False}
(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'status':report['status'],'assets':len(rows)}))

"""Check the wider panel appearance without optimizing away landmark pose errors."""
import json,hashlib,sys
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter,map_coordinates
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import visible_points,BASIS

def main():
 folder=OUT/'south-cart/window-panel-motion-v1';fit=json.loads((folder/'fit.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];parts=['Tipped barrel canopy shell','Tipped wagon bed','Side board 1','Side board -1']if '--receiver' in sys.argv else fit['parts'];points,screen,names=visible_points(load(binding),parts,(1000,840,1160,970)if '--receiver' in sys.argv else(1020,850,1100,925));pivot=np.array(fit['pivot']);local=(points-pivot)@BASIS.T;center=pivot@BASIS.T;contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31')
 def source(frame):
  f=owner['frames'][frame];raw=(LIB/f['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==f['sha256'];im=np.array(Image.open(LIB/f['path']).convert('RGBA'));return gaussian_filter(im[:,:,:3].mean(2),.6),im[:,:,3].astype(float)/255,np.array(owner['display_position'])+f['offset']
 gray,alpha,origin=source(99);xy=screen-origin;reference=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);reference_alpha=map_coordinates(alpha,[xy[:,1],xy[:,0]],order=1)>.98;rows=[]
 for pose in fit['samples']:
  if not pose['accepted']:continue
  frame=pose['native_frame'];gray,alpha,origin=source(frame);projected=(local@Rotation.from_rotvec(pose['view_rotation_vector']).as_matrix().T)[:,:2]+center[:2]+pose['screen_translation'];xy=projected-origin;values=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);coverage=map_coordinates(alpha,[xy[:,1],xy[:,0]],order=1)>.98;keep=reference_alpha&coverage
  rows.append(dict(native_frame=frame,samples=int(keep.sum()),coverage=float(keep.sum()/reference_alpha.sum()),whole_panel_ncc=float(np.corrcoef(values[keep],reference[keep])[0,1]),landmark_ncc=pose['ncc']))
 report=dict(status='Held-pose full-face check; no per-frame RGB bake or whole-panel approval',fit_sha256=hashlib.sha256((folder/'fit.json').read_bytes()).hexdigest(),sampled_mesh_parts=parts,rows=rows,limits=['Source occlusion and lighting changes can reduce appearance agreement.','Pose comes only from the independently fitted window region; this audit does not refit it.','Source point membership is exact first-hit mesh ownership, not semantic proof of one rigid original board.']);(folder/('held-pose-receiver-audit.json'if '--receiver' in sys.argv else'full-face-audit.json')).write_text(json.dumps(report,indent=2)+'\n');print(rows)
if __name__=='__main__':main()

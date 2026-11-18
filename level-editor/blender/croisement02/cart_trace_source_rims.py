"""Record explicit raw-art rim traces and audit earlier point observations."""
import hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT

# Appearance centerlines read from native pixel grids; no cross-frame material IDs.
TRACES={
73:[[175,130],[178,131],[181,133],[184,134],[186,136],[183,138],[180,139],[177,138],[174,136],[172,134],[172,132]],
74:[[169,137],[173,139],[177,141],[181,143],[178,145],[175,147],[172,148],[168,146],[165,144],[164,142],[164,139],[167,138]],
75:[[163,147],[166,148],[170,151],[174,153],[171,156],[168,158],[165,160],[161,158],[158,155],[156,152],[158,150],[160,148]],
76:[[159,157],[163,159],[167,161],[170,163],[168,166],[165,169],[161,171],[157,169],[154,167],[151,164],[153,161],[156,159]],
77:[[161,162],[165,164],[169,166],[172,168],[170,171],[167,174],[162,178],[158,176],[155,173],[152,170],[155,167],[158,164]],
78:[[156,168],[160,169],[164,171],[169,173],[167,176],[164,179],[157,184],[153,182],[150,179],[148,176],[150,173],[153,170]],
79:[[152,170],[156,171],[160,173],[164,176],[162,179],[159,182],[153,188],[149,185],[146,182],[143,178],[146,175],[149,172]],
80:[[152,172],[156,174],[160,175],[164,177],[162,180],[159,183],[153,189],[149,186],[146,183],[143,181],[146,177],[149,174]],
81:[[148,172],[152,174],[156,176],[160,178],[158,181],[155,184],[149,190],[145,187],[142,184],[139,181],[141,178],[145,174]],
82:[[150,176],[154,178],[158,180],[162,183],[160,186],[157,189],[151,195],[147,192],[144,189],[141,185],[144,181],[147,178]],
83:[[147,171],[151,172],[155,174],[159,176],[157,180],[154,183],[148,188],[144,185],[141,182],[138,179],[140,176],[144,173]],
84:[[147,172],[151,174],[155,176],[159,178],[157,181],[154,184],[148,190],[144,187],[140,183],[137,180],[140,177],[144,173]],
85:[[142,176],[146,177],[150,180],[154,182],[152,186],[149,189],[143,194],[139,191],[136,188],[133,184],[136,181],[139,178]],
86:[[142,175],[146,176],[150,179],[153,181],[151,185],[148,188],[142,193],[138,190],[135,187],[132,184],[135,180],[138,177]],
87:[[142,190],[146,191],[150,193],[155,196],[153,199],[150,203],[145,208],[141,205],[137,202],[133,199],[136,195],[139,192]],
99:[[94,30],[98,31],[102,33],[106,36],[104,39],[101,43],[95,47],[91,44],[87,41],[84,39],[86,35],[90,32]],
}

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def distances(points,ring):
 a=ring;b=np.roll(ring,-1,axis=0);d=b-a;delta=points[:,None,:]-a[None,:,:];t=np.clip(np.sum(delta*d[None,:,:],axis=2)/np.sum(d*d,axis=1)[None,:],0,1)
 return np.min(np.linalg.norm(delta-t[:,:,None]*d[None,:,:],axis=2),axis=1)

def main():
 root=OUT/'south-cart';dest=root/'rim-source-curve-trace-oct20-v1';dest.mkdir(exist_ok=True);source=root/'independent-observation-input-oct20-v1';metadata=json.loads((source/'source-metadata.json').read_text());old_path=root/'independent-observations-oct20-v1/observations.json';old=json.loads(old_path.read_text());rows=[]
 for n,trace in TRACES.items():
  row=next(r for r in metadata['frames']if r['native_frame']==n);path=source/row['path'];assert sha(path)==row['sha256'];ring=np.array(trace,float);origin=np.array(row['full_map_origin']);prior=next((r for r in old['frames']if r['native_frame']==n),None);unc=4 if n<76 else 3;checks=[]
  if prior:
   ds=distances(np.array([f['sprite_xy']for f in prior['features']]),ring)
   checks=[dict(id=f['id'],previous_sprite_xy=f['sprite_xy'],previous_uncertainty_px=f['uncertainty_px'],distance_to_current_centerline_px=float(d),outside_previous_radius=bool(d>f['uncertainty_px']),disjoint_with_current_trace_corridor=bool(d>f['uncertainty_px']+unc))for f,d in zip(prior['features'],ds)]
  box=np.r_[ring.min(0)-7,ring.max(0)+8].astype(int);size=(box[2:]-box[:2])*12;im=Image.open(path).convert('RGB').crop(tuple(box)).resize(tuple(size),Image.Resampling.NEAREST);overlay=im.copy();draw=ImageDraw.Draw(overlay);xy=(ring-box[:2]+.5)*12;draw.line([tuple(p)for p in np.vstack([xy,xy[0]])],fill=(40,255,170),width=2)
  for j,p in enumerate(xy):draw.ellipse((p[0]-2,p[1]-2,p[0]+2,p[1]+2),fill=(40,255,170))
  if prior:
   for f in prior['features']:
    x,y=(np.array(f['sprite_xy'])-box[:2]+.5)*12;draw.line((x-6,y-6,x+6,y+6),fill=(255,65,100),width=2);draw.line((x-6,y+6,x+6,y-6),fill=(255,65,100),width=2)
  sheet=Image.new('RGB',(size[0]*2,size[1]+25),(25,35,50));sheet.paste(im,(0,25));sheet.paste(overlay,(size[0],25));d=ImageDraw.Draw(sheet);d.text((4,4),f'{n}: pinned raw art',fill='white');d.text((size[0]+4,4),'Green: new curve. Red: prior observations.',fill='white');sheet.save(dest/f'trace-{n}.png')
  rows.append(dict(native_frame=n,source_path=str(path),source_sha256=sha(path),full_map_origin=origin.tolist(),centerline_sprite_xy=ring.tolist(),centerline_map_xy=(ring+origin).tolist(),uncertainty_px=unc,visibility='Full perimeter visible but bottom and top bevel blend into surrounding board shading; uncertainty retained throughout.',definition='Ordered appearance centerline anchors, not persistent material vertices. Straight interpolation is a raster-scale tracing approximation.',prior_point_audit=checks))
 report=dict(status='SOURCE OBSERVATION CORRECTION AND FULL RIM CURVE; self-review required before fit',superseded_packet_sha256=sha(old_path),source_metadata_sha256=sha(source/'source-metadata.json'),recipe=dict(path=str(Path(__file__).resolve()),sha256=sha(Path(__file__))),frames=rows,correction=['Earlier73–87 packet remains frozen. Several later right/bottom/left positions lie on board artwork rather than pale rim.','Use these explicitly retraced curves for appearance fitting, not the superseded point positions. Earlier acceptable points are retained as historical evidence.','No threshold widening: original4px73–75 and3px76–87 retained. Terminal99 uses3px.','Earlier rigid-point and inferred growth conclusions cannot be relied on where they depended on off-rim observations. Geometry must not be resized to satisfy erroneous points.'],limits=['Traced manually against pixel grids, with no candidate pose used to set positions.','No material-point correspondence across frames; no unique crossbar junction supplied.','Centerline interpolation is not a binary ownership mask and does not establish hidden rim topology or attachment.','No approved geometry, source pixels, native endpoints or prior packets altered.'])
 (dest/'observations-corrected.json').write_text(json.dumps(report,indent=2)+'\n');print('off-rim beyond old radius',sum(c['outside_previous_radius']for r in rows for c in r['prior_point_audit']));print('disjoint uncertainty corridors',sum(c['disjoint_with_current_trace_corridor']for r in rows for c in r['prior_point_audit']))
if __name__=='__main__':main()

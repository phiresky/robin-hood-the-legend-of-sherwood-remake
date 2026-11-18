"""Trace thick suspended-weight support backward through its prior sprite owners."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import binary_opening,label
from cart_motion_glb_survey import OUT,LIB

def main():
    row=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    cp=LIB/row['contract']['path'];assert hashlib.sha256(cp.read_bytes()).hexdigest()==row['contract']['sha256']
    c=json.loads(cp.read_text());owners={e['id']:e for e in c['native']['elements']}
    anchor=json.loads((OUT/'south-cart/cask-source-constraints-v1/constraints.json').read_text())['samples'][0]
    previous=np.array(anchor['screen_centroid']);reference_area=anchor['support_pixels'];records=[];stopped=None
    for owner_id,indices,shift in [('target32',range(32,0,-1),1),('target31',range(98,-1,-1),0)]:
        owner=owners[owner_id]
        for index in indices:
            f=owner['frames'][index];p=LIB/f['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256']
            im=np.asarray(Image.open(p).convert('RGBA'));components,count=label(binary_opening(im[:,:,3]>0,structure=np.ones((3,3),bool)));offset=np.array(owner['display_position'])+f['offset'];candidates=[]
            for component in range(1,count+1):
                yy,xx=np.nonzero(components==component)
                if not reference_area*.65<=len(xx)<=reference_area*1.35:continue
                points=np.c_[xx,yy]+offset;center=points.mean(0);distance=float(np.linalg.norm(center-previous))
                if distance>45:continue
                values,vectors=np.linalg.eigh(np.cov(points.T));axis=vectors[:,-1]
                if axis[0]<0:axis=-axis
                candidates.append(dict(owner_id=owner_id,presentation_frame=index,native_frame=index-shift,source_image_sha256=f['sha256'],support_pixels=len(xx),screen_centroid=center.tolist(),screen_bounds=[*points.min(0).tolist(),*points.max(0).tolist()],screen_major_axis=axis.tolist(),distance_from_next=distance,covariance_eigenvalues=values.tolist()))
            if len(candidates)!=1:
                stopped=dict(owner_id=owner_id,presentation_frame=index,qualifying_components=len(candidates));break
            record=candidates[0];previous=np.array(record['screen_centroid']);records.append(record)
        if stopped:break
    dest=OUT/'south-cart/cask-handoff-source-v1';dest.mkdir(exist_ok=True)
    (dest/'constraints.json').write_text(json.dumps(dict(status='Backward connected-support diagnostic, manual source review required',source_contract_sha256=row['contract']['sha256'],samples=list(reversed(records)),stopped=stopped,selection={'opening_width':3,'area_ratio':[.65,1.35],'maximum_centroid_step':45,'required_candidates':1},limitations=['Stops when weight joins another foreground surface or becomes ambiguous.','No actor/fence pixels are accepted solely because they share a source owner.','2D support and principal axis do not establish physical pose.']),indent=2)+'\n')
    selected=list(reversed(records))[::max(1,len(records)//12)][:12];sheet=Image.new('RGB',(1200,900),(15,25,43));draw=ImageDraw.Draw(sheet)
    for i,r in enumerate(selected):
        owner=owners[r['owner_id']];f=owner['frames'][r['presentation_frame']];im=Image.open(LIB/f['path']).convert('RGBA');offset=np.array(owner['display_position'])+f['offset'];lo=np.array(r['screen_bounds'][:2])-12;hi=np.array(r['screen_bounds'][2:])+12;crop=im.crop(tuple([*(lo-offset).astype(int),*(hi-offset).astype(int)]));crop=crop.resize((crop.width*2,crop.height*2));x=(i%4)*300;y=(i//4)*300;sheet.paste(crop,(x+10,y+30),crop);draw.text((x+5,y+5),f"{r['owner_id']} native{r['native_frame']}",fill='white')
    sheet.save(dest/'source-support-survey.png');print(json.dumps({'samples':len(records),'first':records[-1]if records else None,'stopped':stopped}))
if __name__=='__main__':main()

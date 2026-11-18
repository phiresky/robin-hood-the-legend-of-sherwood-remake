"""Constrain hidden suspension from extended observed rope lines across owners."""
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB

def main():
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];cp=LIB/scope['contract']['path'];assert hashlib.sha256(cp.read_bytes()).hexdigest()==scope['contract']['sha256'];c=json.loads(cp.read_text());owners={e['id']:e for e in c['native']['elements']}
    earlier=json.loads((OUT/'south-cart/cask-handoff-source-v1/constraints.json').read_text())['samples'];tail=json.loads((OUT/'south-cart/cask-source-constraints-v1/constraints.json').read_text())['samples'];samples=earlier+[dict(s,owner_id='target33')for s in tail]
    seed_path=OUT/'south-cart/cask-tree-ray-audit-v1/extended-line-intersection.json';seed=np.array(json.loads(seed_path.read_text())['anchor_screen']);rows=[];overlays=[]
    for sample in samples:
        owner=owners[sample['owner_id']];f=owner['frames'][sample['presentation_frame']];p=LIB/f['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256'];im=Image.open(p).convert('RGBA');alpha=np.array(im)[:,:,3]>0;offset=np.array(owner['display_position'])+f['offset'];center=np.array(sample['screen_centroid']);points=[]
        for y in range(max(0,int(seed[1]-offset[1])),min(alpha.shape[0],int(sample['screen_bounds'][1]-offset[1]))):
            yy=y+offset[1];xx=seed[0]+(center[0]-seed[0])*(yy-seed[1])/(center[1]-seed[1])-offset[0];lo=max(0,int(xx)-8);hi=min(alpha.shape[1],int(xx)+9);xs=np.nonzero(alpha[y,lo:hi])[0]+lo
            if 0<len(xs)<=4:points.append([float(xs.mean()+offset[0]),float(yy)])
        points=np.array(points);assert len(points)>25,(sample['owner_id'],sample['native_frame'])
        matrix=np.c_[points[:,1],np.ones(len(points))];fit=np.linalg.lstsq(matrix,points[:,0],rcond=None)[0];keep=np.ones(len(points),bool)
        for _ in range(4):
            keep=abs(matrix@fit-points[:,0])<=1.;assert keep.sum()>25;fit=np.linalg.lstsq(matrix[keep],points[keep,0],rcond=None)[0]
        error=matrix[keep]@fit-points[keep,0];rows.append(dict(owner_id=sample['owner_id'],native_frame=sample['native_frame'],source_image_sha256=f['sha256'],line_x_equals_a_y_plus_b=fit.tolist(),accepted_pixels=int(keep.sum()),maximum_line_residual=float(abs(error).max()),screen_y_span=[float(points[keep,1].min()),float(points[keep,1].max())]))
        if len(rows)%7==1:
            canvas=Image.new('RGBA',(190,250));canvas.alpha_composite(im,tuple((offset-[1080,585]).astype(int)));draw=ImageDraw.Draw(canvas)
            for x,y in points[keep]:draw.point((round(x-1080),round(y-585)),fill=(50,255,90,255))
            overlays.append((rows[-1],canvas))
    A=np.array([[1,-r['line_x_equals_a_y_plus_b'][0]]for r in rows]);B=np.array([r['line_x_equals_a_y_plus_b'][1]for r in rows]);anchor=np.linalg.lstsq(A,B,rcond=None)[0];residual=A@anchor-B
    dest=OUT/'south-cart/cask-tree-ray-audit-v1';result=dict(status='Observed rope-line intersection; no physical anchor or hidden routing approval',seed_sha256=hashlib.sha256(seed_path.read_bytes()).hexdigest(),anchor_screen=anchor.tolist(),condition_number=float(np.linalg.cond(A)),maximum_anchor_residual=float(abs(residual).max()),rms_anchor_residual=float(np.sqrt(np.mean(residual**2))),samples=rows,limits=['Line sampling corridor initialized by tail evidence; each accepted pixel comes from unchanged source alpha.','Straight-line extrapolation assumes an unobstructed hanging segment; hidden bending/contact is not proved.','No tree is assigned solely by nearest screen distance.'])
    (dest/'all-owner-line-intersection.json').write_text(json.dumps(result,indent=2)+'\n');sheet=Image.new('RGB',(1000,900),(15,25,43));draw=ImageDraw.Draw(sheet)
    for i,(r,im)in enumerate(overlays[:12]):
        x=(i%4)*250;y=(i//4)*300;sheet.paste(im,(x,y+25),im);draw.text((x+3,y+4),f"{r['owner_id']} native{r['native_frame']}",fill='white')
    sheet.save(dest/'all-owner-lines-source.png');print({k:v for k,v in result.items()if k not in ['samples','limits']})
if __name__=='__main__':main()

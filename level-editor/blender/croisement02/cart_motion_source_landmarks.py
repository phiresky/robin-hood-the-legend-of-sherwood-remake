"""Measure cart-only source landmarks before deriving any physical pose."""
from pathlib import Path
import hashlib
import json
import numpy as np
from PIL import Image, ImageDraw
from scipy.signal import correlate
from scipy.ndimage import gaussian_filter

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'
LIB = ROOT / 'level-editor/library'
LANDMARKS = {
    'south-cart': [('roof_front', 183, 32), ('roof_mid', 219, 43), ('roof_back', 255, 52), ('roof_lower', 190, 48)],
    'north-cart': [('roof_front', 121, 38), ('roof_mid', 151, 23), ('roof_back', 184, 19), ('roof_right', 174, 42), ('front_wall', 123, 67), ('side_drape', 175, 66)],
}

def main():
    rows = json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows']
    result = []
    for row in (rows[0], rows[2]):
        contract_file = LIB/row['contract']['path']
        assert hashlib.sha256(contract_file.read_bytes()).hexdigest() == row['contract']['sha256']
        c = json.loads(contract_file.read_text())
        e = next(e for e in c['native']['elements'] if e['id'] == row['family']['element_ids'][0])
        frames = e['frames']; family = row['family']['id']; origin = np.array(e['display_position'])
        images = []
        for f in frames:
            p = LIB/f['path']; assert hashlib.sha256(p.read_bytes()).hexdigest() == f['sha256']
            images.append(np.asarray(Image.open(p).convert('RGBA')))
        first = images[0]; reference = []
        for name,x,y in LANDMARKS[family]:
            patch = first[y-6:y+7,x-6:x+7]
            assert patch.shape == (13,13,4)
            mask = (patch[:,:,3]>0).astype(float)
            gray = gaussian_filter(first[:,:,:3].mean(2), 0.8)[y-6:y+7,x-6:x+7]
            n = mask.sum(); centered=(gray-(gray*mask).sum()/n)*mask
            reference.append((name,np.array([x,y])+frames[0]['offset']+origin,mask,centered,float((centered**2).sum())))
        samples=[]; previous={name:point for name,point,*_ in reference}
        for i,(im,f) in enumerate(zip(images,frames)):
            gray=gaussian_filter(im[:,:,:3].mean(2), 0.8); offset=origin+f['offset']; points=[]
            for name,initial,mask,template,energy in reference:
                predicted=previous[name]-offset-6; x0=max(0,int(predicted[0])-12); y0=max(0,int(predicted[1])-12); x1=min(gray.shape[1],int(predicted[0])+26); y1=min(gray.shape[0],int(predicted[1])+26)
                region=gray[y0:y1,x0:x1]
                if min(region.shape)<13:
                    points.append(dict(name=name,source_pixel=previous[name].tolist(),ncc=-1,accepted=False,initial_pixel=initial.tolist()));continue
                n=mask.sum(); sums=correlate(region,mask,mode='valid',method='fft'); sq=correlate(region**2,mask,mode='valid',method='fft')
                score=correlate(region,template,mode='valid',method='fft')/np.sqrt(np.maximum(sq-sums*sums/n,1e-8)*energy)
                opaque=correlate((im[y0:y1,x0:x1,3]>0).astype(float),mask,mode='valid',method='fft'); score[opaque<n*.95]=-1
                yy,xx=np.indices(score.shape); xx=xx+x0; yy=yy+y0
                score[(np.abs(xx-predicted[0])>12)|(np.abs(yy-predicted[1])>12)]=-1
                y,x=np.unravel_index(score.argmax(),score.shape); quality=float(score[y,x]); location=np.array([x+x0+6,y+y0+6])+offset
                accepted=quality>=.90
                if accepted:previous[name]=location
                points.append(dict(name=name,source_pixel=location.tolist(),ncc=quality,accepted=accepted,initial_pixel=initial.tolist()))
            accepted=[p for p in points if p['accepted']]; affine=None; rms=None
            if len(accepted)>=3:
                src=np.array([p['initial_pixel']+[1] for p in accepted]); dst=np.array([p['source_pixel'] for p in accepted]); affine=np.linalg.lstsq(src,dst,rcond=None)[0];rms=float(np.sqrt(np.mean((src@affine-dst)**2)))
            deltas=np.array([np.array(p['source_pixel'])-p['initial_pixel'] for p in accepted])
            rigid=None
            if len(deltas)>=3:
                med=np.median(deltas,axis=0); keep=np.linalg.norm(deltas-med,axis=1)<=2
                if keep.sum()>=3:
                    fit=deltas[keep].mean(axis=0)
                    rigid=dict(delta=fit.tolist(),inlier_count=int(keep.sum()),inlier_names=[p['name'] for p,k in zip(accepted,keep) if k],maximum_residual=float(np.linalg.norm(deltas[keep]-fit,axis=1).max()))
            samples.append(dict(frame=i,delay=f['delay'],image_sha256=f['sha256'],points=points,affine=affine.tolist() if affine is not None else None,rms=rms,rigid_screen_translation=rigid))
        dest=OUT/family; dest.mkdir(exist_ok=True)
        sheet=Image.new('RGB',(1200,900),(15,25,43)); draw=ImageDraw.Draw(sheet)
        for k,i in enumerate([0,16,32,48,56,64,68,72,80,88,96,99]):
            im=Image.fromarray(images[i]); marks=ImageDraw.Draw(im)
            for point in samples[i]['points']:
                px,py=(np.array(point['source_pixel'])-origin-frames[i]['offset']).tolist()
                marks.ellipse((px-2,py-2,px+2,py+2),outline=(40,255,90) if point['accepted'] else (255,40,40))
            im.thumbnail((295,260)); x=(k%4)*300;y=(k//4)*300;sheet.paste(im,(x,y+25),im);draw.text((x+5,y+5),f'{family} frame{i} matches{sum(p["accepted"] for p in samples[i]["points"])}',fill='white')
        sheet.save(dest/'landmark-source-overview.jpg')
        report=dict(family=family,source_contract_sha256=row['contract']['sha256'],parameters={'gaussian_sigma':0.8,'template_width':13,'minimum_ncc':0.90,'search_radius':12,'translation_inlier_radius':2},samples=samples,limitations=['Local source-color correspondence diagnostic, not approved physical motion.','Repeated roof patterns can produce ambiguous matches; manual landmarks and independent geometric checks remain required.','No horse, harness, shadow or falling trap weight is assigned to the cart.','2D affine fit does not establish world depth, wheel rotation, contact or rigid body preservation.'])
        (dest/'source-landmarks-v2.json').write_text(json.dumps(report,indent=2)+'\n')
        result.append(dict(family=family,accepted_counts=[sum(p['accepted'] for p in s['points']) for s in samples]))
    print(json.dumps(result))

if __name__=='__main__':main()

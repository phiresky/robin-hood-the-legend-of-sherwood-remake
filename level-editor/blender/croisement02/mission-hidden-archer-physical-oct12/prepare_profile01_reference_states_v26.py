"""Prepare four source-envelope hypotheses with unchanged state-specific artwork."""
from pathlib import Path
import copy, hashlib, json
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1'
OUT=BASE/'four-reference-state-inputs-v26'
OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
record=json.loads((BASE/'qualification.json').read_text())['rows'][0]
frames=[record['art']['states']['initial']['frames'][0],*record['art']['states']['transition']['frames']]
rows=[]
for phase,frame in zip(['initial','transition-0','transition-1','applied'],frames):
    source=BASE/'downstream'/frame['image']['path']
    assert sha(source)==frame['image']['sha256']
    raw=np.asarray(Image.open(source).convert('RGBA'))
    rgb=raw[:,:,:3].astype(np.uint16)
    key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3)
    opaque=(raw[:,:,3]>0)&(key!=0x7c0)&(key!=31)
    assert int(opaque.sum())==frame['body_pixels']
    yy,xx=np.where(opaque)
    points=np.c_[xx+frame['top_left'][0]+.5,yy+frame['top_left'][1]+.5]
    padded=Image.new('RGBA',(raw.shape[1]+2,raw.shape[0]+2),(0,0,0,0));owned=raw.copy();owned[:,:,3]=np.where(opaque,255,0);padded.paste(Image.fromarray(owned),(1,1));padded.save(OUT/f'{phase}-known-source.png')
    spec=json.loads((BASE/f'support-wood-attachment-specs-v1/{phase}.json').read_text())
    axis=np.array([c['start']for c in spec['controls'][1:]]+[spec['controls'][-1]['end']])
    axis=axis[np.argsort(axis[:,0])]
    edges=np.linspace(points[:,0].min()-.01,points[:,0].max()+.01,5)
    evidence=[]
    for i in range(8):
        band=points[(points[:,0]>=edges[i//2])&(points[:,0]<edges[i//2+1])]
        midpoint=(band[:,1].min()+band[:,1].max())/2
        band=band[band[:,1]<=midpoint] if i%2==0 else band[band[:,1]>midpoint]
        assert len(band)
        center=(band.min(0)+band.max(0))/2
        radius=(band.max(0)-band.min(0))/2+3
        scale=max(1,float(np.linalg.norm((band-center)/radius,axis=1).max()))*1.12
        radius*=scale
        depth=float(np.interp(center[0],axis[:,0],axis[:,2]))-10
        thickness=max(float(radius[0]),float(radius[1]))
        spec['controls'].append(dict(name=f'source envelope lobe {i}',kind='ellipsoid',start=[float(center[0]),float(center[1]-radius[1]),depth],end=[float(center[0]),float(center[1]+radius[1]),depth],half_width=float(radius[0]),half_depth=thickness))
        evidence.append(dict(source_pixels=len(band),center=center.tolist(),radii=[*radius.tolist(),thickness],depth=depth))
    extrema=np.array([point for control in spec['controls'] for point in [control['start'],control['end']]])
    margin=max(max(c['half_width'],c['half_depth']) for c in spec['controls'])+5
    spec['grid_bounds']=np.c_[extrema.min(0)-margin,extrema.max(0)+margin].tolist()
    spec['grid_step']=.9
    spec['output']=str((OUT/phase).relative_to(ROOT))
    spec['source_interpretation']='Eight smaller, connected, source-envelope foliage lobes around the state-specific inferred woody support. Lobe count and hidden depth are inference. Exact observed alpha defines detailed leaf silhouette; no source-pixel geometry.'
    spec['source_envelope_evidence']=evidence
    spec['limits']=['Private unapproved full-state volume hypothesis.','No texture generation or GPU qualification.','State-specific source coverage and tree contact require separate checks.','Four source poses do not prove interpolation or native runtime integration.']
    path=OUT/f'{phase}-spec.json';path.write_text(json.dumps(spec,indent=2)+'\n')
    rows.append(dict(phase=phase,spec=str(path.relative_to(ROOT)),spec_sha256=sha(path),source=str(source.relative_to(ROOT)),source_sha256=sha(source),frame=frame))
(OUT/'inputs.json').write_text(json.dumps(dict(status='PRIVATE_INPUTS',rows=rows,interpretation='Complete four-state body hypothesis; does not alter pending scoped Tree00 clusters.'),indent=2)+'\n')
print(OUT)

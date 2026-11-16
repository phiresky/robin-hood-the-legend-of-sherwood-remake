"""Focused saved-model native coverage and two oblique crown diagnostics."""
from pathlib import Path
import json
import sys
import numpy as np
from PIL import Image

WT=Path(__file__).resolve().parents[4]
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
O=B/'border-crowns50-53-63-oct26-v1'
sys.path.insert(0,str(WT/'level-editor/refinement'))
from render_slots import acquire,release


def main():
    candidate=O/(sys.argv[1] if len(sys.argv)>1 else 'shell-candidate-v1')
    acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
    try:
        sys.path.insert(0,str(B/'rocks-completion-oct24-v1/tools'))
        import scene_render as sr
        items=[(f'border-mask{mid}',candidate/f'border-mask{mid}.glb',np.zeros(3)) for mid in (50,53,63)]
        sr.scene_items=lambda:items
        image,_,_,_=sr.render_scene([120,760,450,200])
        Image.fromarray(image).save(candidate/'native.png')
        expected=np.array(Image.open(O/'source-proposal-v1/union-source.png'))
        wanted=expected[...,3]>0;actual=image[...,3]>0
        report={'missing_native_pixels':int((wanted&~actual).sum()),'extra_native_pixels':int((actual&~wanted).sum()),
                'changed_known_rgb_pixels':int((wanted&actual&np.any(image[...,:3]!=expected[...,:3],axis=2)).sum()),
                'scope':'Three saved crown GLBs alone, native pixel centers, source union independent of their generated atlas.'}
        (candidate/'native-check.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
        if any(report[k] for k in ['missing_native_pixels','extra_native_pixels','changed_known_rgb_pixels']):return
        job={'out':str(candidate/'focused-alpha-v2'),'models':[{'path':str(p)} for _,p,_ in items],
             'rect':[80,740,520,460],'resolution':512}
        (candidate/'job.json').write_text(json.dumps(job,indent=2)+'\n')
        script=B/'rocks-completion-oct24-v1/tools/orbit_render.py'
        full='--full' in sys.argv
        targeted='--targeted' in sys.argv
        code=script.read_text()
        if targeted:code=code.replace('for i in range(8):','for i in [1,2,6,7]:')
        elif not full:code=code.replace('for i in range(8):','for i in [0,2,5]:')
        # The older rock-only orbit helper treats every triangle as opaque.
        # Apply saved material opacity before the z test for foliage diagnostics.
        marker='            z = ww @ dz[t]'
        assert code.count(marker)==1
        code=code.replace(marker,'''            if p['aim'] is not None:
                au = ww @ p['uva'][t]; ah, aw = p['aim'].shape[:2]
                ax = np.clip(np.floor(au[:,0]*aw).astype(int),0,aw-1)
                ay = np.clip(np.floor(au[:,1]*ah).astype(int),0,ah-1)
                alpha = p['aim'][ay,ax,3]/255.
                keep = alpha >= p['cutoff'] if p['mode']=='MASK' else alpha > 0
                px, py, ww = px[keep], py[keep], ww[keep]
                if not len(px):continue
            z = ww @ dz[t]''')
        ns={'__file__':str(script),'__name__':'focused'}
        exec(compile(code,str(script),'exec'),ns)
        if full or targeted:
            rects={50:[180,790,330,340],53:[280,820,300,340],63:[120,880,200,240]}
            for mid in (50,53,63):
                prefix='targeted' if targeted else 'full'
                fulljob={'out':str(candidate/f'{prefix}-mask{mid}-v1'),'models':[{'path':str(candidate/f'border-mask{mid}.glb')}],
                         'rect':rects[mid],'resolution':512}
                jobpath=candidate/f'{prefix}-mask{mid}-job.json';jobpath.write_text(json.dumps(fulljob,indent=2)+'\n')
                ns['main'](str(jobpath))
        else:ns['main'](str(candidate/'job.json'))
    finally:release()


if __name__=='__main__':main()
